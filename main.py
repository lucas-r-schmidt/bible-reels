"""
main.py
-------
Pipeline CLI principal para automação de vídeos/posts bíblicos e motivacionais.

Modos de uso:
    python main.py --all                   # Executa fluxo completo (coleta -> IA -> imagem -> fila)
    python main.py --collect --source bible # Apenas coleta versículos bíblicos
    python main.py --collect --source quotes# Apenas coleta frases do JSON local
    python main.py --process               # Processa versículos pendentes com Gemini Flash
    python main.py --media                 # Gera imagens verticais (9:16)
    python main.py --dispatch              # Dispara posts para webhooks/fila
    python main.py --daemon                # Executa em loop agendado
"""
import argparse
import hashlib
import os
import random
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone, time as dtime
from pathlib import Path

from config.settings import DB_PATH, POSTS_PER_RUN, DEFAULT_PUBLISHER, OUTPUT_IMAGES, OUTPUT_VIDEOS, STORY_STYLE
from config.posting_schedule import (
    LIVE_SYNC_MORNING, CATHOLIC_CONTEMPLATIVE_MORNING, MORNING, MORNING_PART2,
    LIVE_SYNC_MIDDAY, MIDDAY, MERCY_HOUR, NOVENA_TIME, EVENING, ANALYTICS, STORY_TIME,
    GOSPEL_MORNING, GOSPEL_CONTEMPLATIVE_MORNING, GOSPEL_MIDDAY, GOSPEL_EVENING, GOSPEL_DAILY_JOBS,
    CATHOLIC_YOUTUBE_EVENING, DAILY_JOBS, is_mercy_hour_day, prerender_time_for, resolve_weekly_story_mode,
)
from config.channels import NICHE_CATHOLIC, NICHE_GOSPEL, get_channel_profile
from src.collector.bible_api import collect_verses
from src.collector.local_quotes import (
    collect_quotes,
    collect_classic_prayers,
    collect_ai_evening_prayer,
    collect_saint_wisdom_or_motivation,
    collect_devotional_evening_prayer,
    collect_mercy_hour_prayer,
    collect_gospel_devotional,
)
from src.collector.liturgy import collect_gospel_of_day, collect_psalm_of_day
from src.collector.saints import collect_saint_of_day, get_saint_for_date, get_saint_image, check_active_novena, collect_novena_of_day
from src.media_gen.image_builder import generate_post_image
from src.media_gen.video_builder import generate_video_from_image
from src.processor.ai_formatter import (
    append_source_attribution,
    format_verse,
    format_saint_post,
    format_gospel_post,
    format_community_prayer_post,
    format_novena_post,
    format_prayer_post,
    format_gospel_devotional_post,
    format_classic_devotional_post,
)
from src.processor.db_manager import DBManager
from src.publisher.postproxy import PostproxyPublisher, publish_via_postproxy
from src.publisher.webhook import publish_via_webhook
from src.publisher.instagram_direct import publish_via_instagram_direct
from src.publisher.tiktok_direct import publish_via_tiktok_direct, is_tiktok_authenticated
from src.utils.logger import get_logger

log = get_logger("main")

def step_collect(db: DBManager, source: str = "both", count: int = 5, theme: str = "general") -> list[dict]:
    log.info(f"=== [1/4] Coleta de Conteúdo (Fonte: {source}, Meta: {count}, Tema: {theme}) ===")
    collected_items: list[dict] = []
    if source == "both":
        if count == 1:
            # Alterna dinamicamente entre versículo e mensagem motivacional/reflexão
            chosen = random.choice(["bible", "quotes"])
            log.info(f"Fonte selecionada para este post: {chosen.upper()}")
            if chosen == "bible":
                collected_items = collect_verses(db, count=1, theme=theme)
            else:
                collected_items = collect_quotes(db, count=1, theme=theme)
        else:
            c_bible = count // 2
            c_quotes = count - c_bible
            collected_items = collect_verses(db, count=c_bible, theme=theme) + collect_quotes(db, count=c_quotes, theme=theme)
    elif source == "bible":
        collected_items = collect_verses(db, count=count, theme=theme)
    elif source == "quotes":
        collected_items = collect_quotes(db, count=count, theme=theme)
    elif source in ("saint", "saints", "santo"):
        from datetime import date, timedelta
        # Publicação às 20:30 da véspera: busca o santo do dia seguinte!
        tomorrow = date.today() + timedelta(days=1)
        res = collect_saint_of_day(db, target_date=tomorrow)
        if res and res.get("verse_id"):
            collected_items = [{"id": res["verse_id"], "reference": res.get("name"), "source": "saint"}]
    elif source in ("gospel", "evangelho", "liturgia"):
        from datetime import date
        res = collect_gospel_of_day(db, target_date=date.today())
        if res and res.get("verse_id"):
            collected_items = [{"id": res["verse_id"], "reference": res.get("reference"), "source": "gospel"}]
    elif source in ("prayer", "prayers", "oracao", "oracoes"):
        collected_items = collect_classic_prayers(db, count=count)
    elif source in ("psalm", "salmo", "salmos"):
        res = collect_psalm_of_day(db, target_date=date.today())
        if res and res.get("verse_id"):
            collected_items = [{"id": res["verse_id"], "reference": res.get("reference"), "source": "psalm"}]
    elif source in ("novena", "novenas"):
        res = collect_novena_of_day(db, target_date=date.today())
        if res and res.get("verse_id"):
            collected_items = [{"id": res["verse_id"], "reference": res.get("saint_name"), "source": "novena"}]
    elif source in ("community", "intercessao", "pedidos"):
        # Coleta pedidos de oração de seguidores
        recent = db.get_recent_prayer_requests(limit=10)
        c_hash = f"community_prayer_{date.today().isoformat()}"
        if not db.verse_exists(c_hash):
            authors = [c.get("author_name") for c in recent if c.get("author_name")]
            names_preview = ", ".join(authors[:5]) if authors else "nossa comunidade"
            v_id = db.insert_verse(
                source="community",
                reference="Oração pelos Inscritos",
                text=f"Momento de intercessão e bênção pelas famílias de {names_preview} e de todos os inscritos.",
                content_hash=c_hash,
                translation="Comunidade de Fé"
            )
            collected_items = [{"id": v_id, "reference": "Oração pelos Inscritos", "source": "community"}]
        else:
            row = db.conn.execute("SELECT id, reference, source FROM verses WHERE hash = ?", (c_hash,)).fetchone()
            if row:
                collected_items = [dict(row)]
    return collected_items

def _gospel_part_caption(base_caption: str, part_no: int, total: int) -> str:
    """Prefixa a legenda do Evangelho com a indicação da parte (Parte 1/2, 2/2)."""
    base = base_caption or ""
    if base.startswith("📖 Parte "):
        base = base.split("\n\n", 1)[1] if "\n\n" in base else ""
    if part_no < total:
        prefix = f"📖 Parte {part_no}/{total} — a Parte {part_no + 1} sai hoje às {MORNING_PART2.lstrip('0').replace(':', 'h')}!"
    else:
        prefix = f"📖 Parte {part_no}/{total} — continuação do Evangelho de hoje."
    return f"{prefix}\n\n{base}".strip()


def _mark_gospel_parts(db: DBManager, item: dict, ai_data: dict, post_id: int) -> int:
    """
    Evangelho integral: se o texto não cabe em 1 vídeo (<= 170s), marca o post como Parte 1/N.
    A Parte 2 é criada e publicada mais tarde (MORNING_PART2) para não competir com a Parte 1.
    """
    from src.media_gen.tts import split_gospel_text

    total = len(split_gospel_text(item["text"]))
    if total <= 1:
        return 1
    db.set_post_part(post_id, 1, total)
    db.update_post_content(
        post_id,
        ai_data["formatted_text"],
        ai_data["hashtags"],
        ai_data["visual_prompt"],
        caption=_gospel_part_caption(ai_data.get("caption", ""), 1, total),
        hook_title=ai_data.get("hook_title", ""),
    )
    log.info(f"Evangelho dividido em {total} partes (Parte 2 às {MORNING_PART2}).")
    return total


def step_process(
    db: DBManager,
    limit: int = 5,
    publisher: str = DEFAULT_PUBLISHER,
    theme: str = "general",
    source: str | None = None,
    verse_id: int | None = None,
) -> list[int]:
    log.info(f"=== [2/4] Processamento com Gemini Flash (Limite: {limit}, Tema: {theme}) ===")
    if verse_id is not None:
        row = db.conn.execute("SELECT * FROM verses WHERE id = ?", (verse_id,)).fetchone()
        unused = [dict(row)] if row else []
    else:
        unused = db.get_unused_verses(limit=limit, source=source)
    if not unused:
        log.info("Nenhum versículo pendente de formatação.")
        return []

    created_post_ids: list[int] = []
    for item in unused:
        log.info(f"Processando verso ID={item['id']}: {item['reference']} (Origem: {item.get('source')}, Tema: {theme})")
        if item.get("source") == "saint":
            target_d = None
            date_match = re.search(r"\((\d{1,2})/(\d{1,2})\)", item["reference"])
            if date_match:
                target_d = date(date.today().year, int(date_match.group(2)), int(date_match.group(1)))
            saint_meta = get_saint_for_date(target_d)
            ai_data = format_saint_post(item["reference"], item["text"], saint_metadata=saint_meta, is_eve=True)
        elif item.get("source") == "gospel":
            trans_val = item.get("translation", "") or ""
            cel_val = "" if ("bíblia livre" in trans_val.lower() or "domínio público" in trans_val.lower()) else trans_val
            ai_data = format_gospel_post(item["reference"], item["text"], celebration=cel_val)
        elif item.get("source") == "novena":
            nov_info = check_active_novena(date.today()) or {
                "saint_name": item["reference"].split("(")[0].replace("Novena de", "").strip(),
                "novena_day": 1,
                "total_days": 9,
                "feast_date": "",
                "saint_data": {"prayer": item["text"]}
            }
            ai_data = format_novena_post(nov_info)
        elif item.get("source") in ("prayer", "psalm"):
            ai_data = format_prayer_post(item["reference"], item["text"])
        elif item.get("source") == "community":
            recent = db.get_recent_prayer_requests(limit=10)
            ai_data = format_community_prayer_post(recent)
        else:
            try:
                ai_data = format_verse(item["reference"], item["text"], theme=theme)
            except Exception as exc:
                log.warning(f"Falha na chamada Gemini ({exc}). Usando fallback local.")
                ai_data = None

            if not ai_data:
                if theme == "morning":
                    ai_data = {
                        "formatted_text": f"{item['text']}\n\n— {item['reference']}",
                        "hashtags": ["bomdia", "forca", "animo", "devocionalmatinal", "fe", "palavradodia", "reelsbrasil"],
                        "visual_prompt": "Cinematic sunrise over golden mountains, hopeful morning dawn, warm sunlight"
                    }
                elif theme == "midday":
                    ai_data = {
                        "formatted_text": f"{item['text']}\n\n— {item['reference']}",
                        "hashtags": ["meiodia", "fe", "sabedoria", "perseveranca", "palavradedeus", "reelsbrasil", "motivacaocrista"],
                        "visual_prompt": "Radiant midday sunbeams over lush green hills and clear blue skies, cinematic and bright"
                    }
                elif theme == "evening":
                    ai_data = {
                        "formatted_text": f"{item['text']}\n\n— {item['reference']}",
                        "hashtags": ["boanoite", "gratidao", "paz", "descanso", "fe", "alivio", "oracaodanoite"],
                        "visual_prompt": "Serene twilight lake with calm water at sunset, tranquil stars and gentle evening peace"
                    }
                else:
                    ai_data = {
                        "formatted_text": f"{item['text']}\n\n— {item['reference']}",
                        "hashtags": ["fe", "gratidao", "motivacao", "palavradedeus", "reelsbrasil", "tiktokcristao"],
                        "visual_prompt": "Serene cinematic landscape at sunrise, golden sunlight filtering through mountains"
                    }

        final_caption = append_source_attribution(
            ai_data.get("caption", ""),
            source=item.get("source", ""),
            translation=item.get("translation", ""),
            formatted_text=ai_data["formatted_text"],
            hashtags=ai_data.get("hashtags"),
        )
        post_id = db.insert_post(
            verse_id=item["id"],
            formatted_text=ai_data["formatted_text"],
            hashtags=ai_data["hashtags"],
            visual_prompt=ai_data["visual_prompt"],
            caption=final_caption,
            hook_title=ai_data.get("hook_title", "")
        )
        if item.get("source") == "gospel":
            try:
                _mark_gospel_parts(db, item, ai_data, post_id)
            except Exception as exc:
                log.warning(f"Falha ao avaliar divisão do Evangelho em partes ({exc}). Seguindo com vídeo único.")
        created_post_ids.append(post_id)
        # Enfileira para publicador configurado
        target_platform = publisher or DEFAULT_PUBLISHER
        db.enqueue(post_id, target_platform)

    return created_post_ids

def step_media(
    db: DBManager,
    limit: int = 5,
    make_video: bool = True,
    post_id: int | None = None,
    narrator_style: str | None = None,
) -> list[int]:
    log.info(f"=== [3/4] Geração de Mídia Dinâmica (Vídeo Multi-Cena & Carrossel, Limite: {limit}, Post ID: {post_id or 'pendentes'}) ===")
    if post_id:
        cur_single = db.conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,))
        row_s = cur_single.fetchone()
        pending_posts = [dict(row_s)] if row_s else []
    else:
        pending_posts = db.get_pending_posts(limit=limit)

    if not pending_posts:
        log.info("Nenhum post pendente de mídia.")
        return []

    from src.media_gen.avatar_builder import resolve_narrator_style

    rendered_post_ids: list[int] = []
    for post in pending_posts:
        if post["image_path"] and not make_video and not post_id:
            continue

        niche_val = (post.get("channel_niche") or "catholic").lower().strip()

        # Busca dados do verso original para referência
        cur = db.conn.execute("SELECT reference, source FROM verses WHERE id = ?", (post["verse_id"],))
        v_row = cur.fetchone()
        ref = v_row["reference"] if v_row else "Reflexão"
        source = v_row["source"] if v_row else ""
        content_type = source or "verse"
        eff_style = resolve_narrator_style(narrator_style, post_id=post["id"], reference=ref)
        log.info(f"🎭 Estilo de narrador para Post #{post['id']} ({niche_val.upper()}): {eff_style}")
        raw_scenes_for_video: list[Path] = []
        hud_badge_for_video: str = ""
        hud_hook_for_video: str = post.get("hook_title") or ""

        if source in ("contemplative_prayer", "morning_prayer"):
            from src.collector.backgrounds import get_thematic_background
            from src.media_gen.tts import build_contemplative_prayer_narration
            bg_img = get_thematic_background(
                post.get("visual_prompt", ""),
                reference=ref,
                narrator_style="classic",
                channel_niche=niche_val,
            )
            img_path = Path(bg_img)
            vid_target = img_path
            slides_for_video = [img_path]
            raw_scenes_for_video = [img_path]
            hud_badge_for_video = ""
            hud_hook_for_video = ""
            hook_title = post.get("hook_title") or ""
            narration_text = build_contemplative_prayer_narration(
                post["formatted_text"],
                channel_niche=niche_val,
                hook_title=hook_title,
            )
        elif source == "saint" or (source not in ("novena", "prayer", "psalm") and any(k in ref.lower() for k in ("santo", "santa", "são", "sao", "senhora"))):
            content_type = "saint"
            from src.media_gen.carousel_builder import generate_saint_carousel, build_saint_narration_text
            target_date = None
            date_match = re.search(r"\((\d{1,2})/(\d{1,2})\)", ref)
            if date_match:
                d_day, d_month = int(date_match.group(1)), int(date_match.group(2))
                target_date = date(date.today().year, d_month, d_day)

            clean_saint_name = ref.split("(")[0].strip()
            saint_meta = get_saint_for_date(target_date) or {}
            hook_title = post.get("hook_title") or ""
            title_hook = saint_meta.get("quote", "") or post["formatted_text"].split("\n\n—")[0]
            story_text = saint_meta.get("history", "") or post["formatted_text"]
            prayer_text = saint_meta.get("prayer", "")

            slides = generate_saint_carousel(
                post_id=post["id"],
                saint_name=clean_saint_name,
                title_hook=title_hook,
                story_text=story_text,
                prayer_text=prayer_text,
                hook_title=hook_title,
                narrator_style=eff_style,
                channel_niche=niche_val,
            )
            scenes_dir = slides[0].parent / "scenes" if slides else None
            v_scenes = [scenes_dir / f"scene_{i+1:02d}.png" for i in range(len(slides))] if (scenes_dir and scenes_dir.is_dir()) else slides
            img_path = (scenes_dir / "scene_01.png") if (scenes_dir and (scenes_dir / "scene_01.png").is_file()) else (
                slides[0] if slides else generate_post_image(
                    post_id=post["id"],
                    text=post["formatted_text"],
                    reference=clean_saint_name,
                    badge_text="MENSAGEM DO SANTO DO DIA",
                    bg_image_path=get_saint_image(clean_saint_name, target_date=target_date)
                )
            )
            from src.collector.saints import get_saint_images
            from src.media_gen.image_builder import generate_saint_video_scenes
            saint_imgs = get_saint_images(clean_saint_name, narrator_style=eff_style)
            saint_vscenes = generate_saint_video_scenes(
                post_id=post["id"],
                saint_name=clean_saint_name,
                title_hook=hook_title or title_hook,
                saint_images=saint_imgs,
                reference=clean_saint_name,
                channel_niche=niche_val,
            )
            vid_target = saint_vscenes[0]
            slides_for_video = saint_vscenes
            raw_scenes_for_video = [Path(p) for p in saint_imgs if p and Path(p).is_file()]
            hud_badge_for_video = "SANTO DO DIA"
            hud_hook_for_video = hook_title or title_hook
            narration_text = build_saint_narration_text(
                clean_saint_name, title_hook, story_text, prayer_text,
                hook_title=hook_title, narrator_style=eff_style,
            )
        elif source == "gospel" or "evangelho" in ref.lower():
            content_type = "gospel"
            from src.media_gen.carousel_builder import generate_gospel_carousel
            from src.media_gen.tts import build_gospel_narration_text

            hook_title = post.get("hook_title") or ""
            caption = post.get("caption") or ""

            # Extrai reflexão pastoral da legenda se disponível
            homily = ""
            if "Reflexão:" in caption:
                m_reflec = re.search(r"Reflexão:\s*([^\n\r]+)", caption)
                if m_reflec:
                    homily = m_reflec.group(1).strip()
            part_total = int(post.get("part_total") or 1)
            part_no = int(post.get("part_no") or 1)
            if not homily and hook_title and part_total <= 1:
                homily = hook_title

            slides = generate_gospel_carousel(
                post_id=post["id"],
                reference=ref,
                full_text=post["formatted_text"],
                homily_reflection=homily,
                hook_title=hook_title,
                visual_prompt=post.get("visual_prompt", ""),
                narrator_style=eff_style,
            )
            scenes_dir = slides[0].parent / "scenes" if slides else None
            v_scenes = [scenes_dir / f"scene_{i+1:02d}.png" for i in range(len(slides))] if (scenes_dir and scenes_dir.is_dir()) else slides
            img_path = (scenes_dir / "scene_01.png") if (scenes_dir and (scenes_dir / "scene_01.png").is_file()) else (slides[0] if slides else OUTPUT_IMAGES / f"post_{post['id']:04d}.png")
            gospel_badge = "PALAVRA DO DIA" if niche_val == "gospel" else "EVANGELHO DO DIA"
            from src.media_gen.image_builder import generate_video_frame
            video_frame = generate_video_frame(
                post_id=post["id"],
                reference=ref,
                badge_text=gospel_badge,
                hook_title=hook_title or homily,
                bg_image_path=scenes_dir / "scene_01.png" if (scenes_dir and (scenes_dir / "scene_01.png").is_file()) else None,
                channel_niche=niche_val,
            )
            from src.media_gen.image_builder import generate_multi_scene_video_frames
            valid_bg_scenes = [p for p in v_scenes if p and Path(p).is_file()]
            multi_video_frames = generate_multi_scene_video_frames(
                post_id=post["id"],
                reference=ref,
                badge_text=gospel_badge,
                hook_title=hook_title or homily,
                bg_images=valid_bg_scenes or ([video_frame] if video_frame else []),
                output_dir=(scenes_dir.parent / "video_scenes") if scenes_dir else None,
                channel_niche=niche_val,
            )
            vid_target = multi_video_frames[0] if multi_video_frames else video_frame
            slides_for_video = multi_video_frames or [video_frame]
            post_c_dir = (slides[0].parent.parent if slides[0].parent.name == "scenes" else slides[0].parent) if slides else None
            raw_dir = (post_c_dir / "raw_scenes") if post_c_dir else None
            raw_scenes_for_video = sorted([p for p in raw_dir.iterdir() if p.is_file()]) if (raw_dir and raw_dir.is_dir()) else []
            hud_badge_for_video = gospel_badge
            hud_hook_for_video = hook_title or homily
            from src.media_gen.tts import split_gospel_text
            part_slice = None
            if part_total > 1:
                slices = split_gospel_text(post["formatted_text"])
                if len(slices) >= part_no:
                    part_slice = slices[part_no - 1]
            # Evangelho do Dia: leitura integral (dividida em partes quando excede 170s)
            narration_text = build_gospel_narration_text(
                reference=ref,
                text=post["formatted_text"],
                homily_reflection=homily,
                concise=False,
                part=part_no if part_total > 1 else None,
                total_parts=part_total if part_total > 1 else None,
                part_text=part_slice,
                hook_title=hook_title,
                narrator_style=eff_style,
                channel_niche=niche_val,
            )
        elif source == "novena" or "novena" in ref.lower():
            content_type = "novena"
            from src.media_gen.carousel_builder import generate_prayer_carousel
            from src.media_gen.tts import build_novena_narration_text

            hook_title = post.get("hook_title") or ""
            slides = generate_prayer_carousel(
                post_id=post["id"],
                reference=ref,
                full_text=post["formatted_text"],
                hook_title=hook_title,
                visual_prompt=post.get("visual_prompt", ""),
                source="novena",
                narrator_style=eff_style,
            )
            scenes_dir = slides[0].parent / "scenes" if slides else None
            v_scenes = [scenes_dir / f"scene_{i+1:02d}.png" for i in range(len(slides))] if (scenes_dir and scenes_dir.is_dir()) else slides
            img_path = (scenes_dir / "scene_01.png") if (scenes_dir and (scenes_dir / "scene_01.png").is_file()) else (slides[0] if slides else OUTPUT_IMAGES / f"post_{post['id']:04d}.png")
            from src.media_gen.image_builder import generate_video_frame
            video_frame = generate_video_frame(
                post_id=post["id"],
                reference=ref,
                badge_text="NOVENA",
                hook_title=hook_title,
                bg_image_path=scenes_dir / "scene_01.png" if (scenes_dir and (scenes_dir / "scene_01.png").is_file()) else None,
                channel_niche=niche_val,
            )
            from src.media_gen.image_builder import generate_multi_scene_video_frames
            valid_bg_scenes = [p for p in v_scenes if p and Path(p).is_file()]
            multi_video_frames = generate_multi_scene_video_frames(
                post_id=post["id"],
                reference=ref,
                badge_text="NOVENA",
                hook_title=hook_title,
                bg_images=valid_bg_scenes or ([video_frame] if video_frame else []),
                output_dir=(scenes_dir.parent / "video_scenes") if scenes_dir else None,
                channel_niche=niche_val,
            )
            vid_target = multi_video_frames[0] if multi_video_frames else video_frame
            slides_for_video = multi_video_frames or [video_frame]
            post_c_dir = (slides[0].parent.parent if slides[0].parent.name == "scenes" else slides[0].parent) if slides else None
            raw_dir = (post_c_dir / "raw_scenes") if post_c_dir else None
            raw_scenes_for_video = sorted([p for p in raw_dir.iterdir() if p.is_file()]) if (raw_dir and raw_dir.is_dir()) else []
            hud_badge_for_video = "NOVENA"
            hud_hook_for_video = hook_title
            narration_text = build_novena_narration_text(
                reference=ref,
                text=post["formatted_text"],
                hook_title=hook_title,
                concise=False,
                caption=post.get("caption", ""),
            )
        elif source in ("prayer", "psalm") or any(k in ref.lower() for k in ("salmo", "oração", "oracao")):
            from src.media_gen.carousel_builder import generate_prayer_carousel
            from src.media_gen.tts import build_prayer_narration_text

            hook_title = post.get("hook_title") or ""
            slides = generate_prayer_carousel(
                post_id=post["id"],
                reference=ref,
                full_text=post["formatted_text"],
                hook_title=hook_title,
                visual_prompt=post.get("visual_prompt", ""),
                source=source or "prayer",
                narrator_style=eff_style,
            )
            scenes_dir = slides[0].parent / "scenes" if slides else None
            v_scenes = [scenes_dir / f"scene_{i+1:02d}.png" for i in range(len(slides))] if (scenes_dir and scenes_dir.is_dir()) else slides
            img_path = (scenes_dir / "scene_01.png") if (scenes_dir and (scenes_dir / "scene_01.png").is_file()) else (slides[0] if slides else OUTPUT_IMAGES / f"post_{post['id']:04d}.png")
            prayer_badge = "ORAÇÃO & FÉ" if niche_val == "gospel" else "ORAÇÃO & SALMO"
            from src.media_gen.image_builder import generate_video_frame
            video_frame = generate_video_frame(
                post_id=post["id"],
                reference=ref,
                badge_text=prayer_badge,
                hook_title=hook_title,
                bg_image_path=scenes_dir / "scene_01.png" if (scenes_dir and (scenes_dir / "scene_01.png").is_file()) else None,
                channel_niche=niche_val,
            )
            from src.media_gen.image_builder import generate_multi_scene_video_frames
            valid_bg_scenes = [p for p in v_scenes if p and Path(p).is_file()]
            multi_video_frames = generate_multi_scene_video_frames(
                post_id=post["id"],
                reference=ref,
                badge_text=prayer_badge,
                hook_title=hook_title,
                bg_images=valid_bg_scenes or ([video_frame] if video_frame else []),
                output_dir=(scenes_dir.parent / "video_scenes") if scenes_dir else None,
                channel_niche=niche_val,
            )
            vid_target = multi_video_frames[0] if multi_video_frames else video_frame
            slides_for_video = multi_video_frames or [video_frame]
            post_c_dir = (slides[0].parent.parent if slides[0].parent.name == "scenes" else slides[0].parent) if slides else None
            raw_dir = (post_c_dir / "raw_scenes") if post_c_dir else None
            raw_scenes_for_video = sorted([p for p in raw_dir.iterdir() if p.is_file()]) if (raw_dir and raw_dir.is_dir()) else []
            hud_badge_for_video = prayer_badge
            hud_hook_for_video = hook_title
            narration_text = build_prayer_narration_text(
                reference=ref,
                text=post["formatted_text"],
                hook_title=hook_title,
                concise=True,
                narrator_style=eff_style,
            )
        else:
            from src.collector.backgrounds import get_thematic_background
            bg_img = get_thematic_background(
                post.get("visual_prompt", ""),
                reference=ref,
                narrator_style=eff_style,
                channel_niche=niche_val,
            )
            img_path = generate_post_image(
                post_id=post["id"],
                text=post["formatted_text"],
                reference=ref,
                badge_text="ORAÇÃO DA COMUNIDADE" if source == "community" else None,
                bg_image_path=bg_img,
                channel_niche=niche_val,
            )
            hook_title = post.get("hook_title") or ""
            from src.media_gen.image_builder import generate_verse_scenes
            verse_scenes = generate_verse_scenes(
                post["id"],
                ref,
                post["formatted_text"],
                post.get("visual_prompt", ""),
                hook_title=hook_title,
                channel_niche=niche_val,
            )
            verse_badge = "CASTELO FORTE" if "castelo forte" in ref.lower() else (
                "CLÁSSICO DA FÉ" if source == "classic" else (
                    "ORAÇÃO DA COMUNIDADE" if source == "community" else (
                        "MENSAGEM DE FÉ" if niche_val == "gospel" else "VERSÍCULO DO DIA"
                    )
                )
            )
            from src.media_gen.image_builder import generate_video_frame
            video_frame = generate_video_frame(
                post_id=post["id"],
                reference=ref,
                badge_text=verse_badge,
                hook_title=hook_title,
                bg_image_path=bg_img,
                channel_niche=niche_val,
            )
            from src.media_gen.image_builder import generate_multi_scene_video_frames
            valid_verse_scenes = [p for p in (verse_scenes or []) if p and Path(p).is_file()]
            multi_video_frames = generate_multi_scene_video_frames(
                post_id=post["id"],
                reference=ref,
                badge_text=verse_badge,
                hook_title=hook_title,
                bg_images=valid_verse_scenes or ([video_frame] if video_frame else []),
                channel_niche=niche_val,
            )
            vid_target = multi_video_frames[0] if multi_video_frames else video_frame
            slides_for_video = multi_video_frames or [video_frame]
            raw_scenes_for_video = [Path(bg_img)] if (bg_img and Path(bg_img).is_file()) else []
            hud_badge_for_video = verse_badge
            hud_hook_for_video = hook_title
            from src.media_gen.tts import build_verse_narration_text
            narration_text = build_verse_narration_text(
                post["formatted_text"],
                reference=ref,
                hook_title=hook_title,
                narrator_style=eff_style,
                channel_niche=niche_val,
            )

        vid_path_str = ""
        if make_video:
            is_clean = source in ("contemplative_prayer", "morning_prayer")
            vid_path = generate_video_from_image(
                vid_target,
                slides=slides_for_video,
                narration_text=narration_text,
                content_type=content_type,
                narrator_style=eff_style,
                reference=ref,
                raw_scenes=raw_scenes_for_video,
                hud_badge=hud_badge_for_video,
                hud_hook=hud_hook_for_video,
                channel_niche=niche_val,
                clean_canvas=is_clean,
                subtitle_style="compact_prayer" if is_clean else "default",
            )
            if vid_path:
                vid_path_str = str(vid_path)

        db.update_post_media(post["id"], str(img_path), vid_path_str, narrator_style=eff_style)
        rendered_post_ids.append(post["id"])

    return rendered_post_ids

def step_dispatch(
    db: DBManager,
    platform: str | None = None,
    limit: int = 10,
    make_video: bool = True,
    post_id: int | None = None,
    target_service: str | None = None,
    due_at: str | None = None,
) -> int:
    log.info(f"=== [4/4] Distribuição e Fila (Limite de envio: {limit}, Post ID: {post_id or 'todos'}) ===")
    filter_plat = None if platform == "all" else platform
    if post_id:
        items = db.conn.execute(
            "SELECT * FROM queue WHERE post_id = ? AND status = 'pending' ORDER BY id ASC LIMIT 1",
            (post_id,)
        ).fetchall()
        items = [dict(r) for r in items]
        if not items:
            p_row = db.conn.execute("SELECT id FROM posts WHERE id = ? AND status = 'created'", (post_id,)).fetchone()
            if p_row:
                db.enqueue(post_id, platform or DEFAULT_PUBLISHER)
                items = [dict(r) for r in db.conn.execute(
                    "SELECT * FROM queue WHERE post_id = ? AND status = 'pending' LIMIT 1", (post_id,)
                ).fetchall()]
    else:
        items = db.get_pending_queue(platform=filter_plat, limit=limit)
        if not items:
            # Fallback de segurança: se a fila estiver vazia, verifica se há posts recentes com status 'created'
            pending_posts = db.conn.execute(
                "SELECT id FROM posts WHERE status = 'created' AND created_at >= datetime('now', '-1 day') ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            for p_row in pending_posts:
                db.enqueue(p_row[0], platform or DEFAULT_PUBLISHER)
            if pending_posts:
                items = db.get_pending_queue(platform=filter_plat, limit=limit)

    if not items:
        log.info("Fila vazia ou nenhum item pendente.")
        return 0

    dispatched = 0
    for q in items:
        cur = db.conn.execute("SELECT * FROM posts WHERE id = ?", (q["post_id"],))
        row = cur.fetchone()
        if not row:
            continue
        post = dict(row)

        # Ignora se já tiver sido postado anteriormente
        if post.get("status") == "published":
            log.info(f"Post #{post['id']} já publicado anteriormente. Ignorando reenvio.")
            db.mark_queue_sent(q["id"])
            continue

        # Verifica se o arquivo de mídia existe fisicamente no disco
        def _has_file(p: str | None, folder: Path) -> bool:
            if not p:
                return False
            if os.path.isfile(p):
                return True
            return (folder / Path(p).name).is_file()

        has_media = _has_file(post.get("video_path"), OUTPUT_VIDEOS) or _has_file(post.get("image_path"), OUTPUT_IMAGES)

        if not has_media:
            log.error(
                "Post #%s não possui mídia disponível. Envio cancelado até gerar a mídia.",
                post.get("id")
            )
            db.mark_queue_failed(q["id"])
            continue

        q_plat = (q.get("platform") or DEFAULT_PUBLISHER).lower()

        if q_plat in ("all", "multi", "todos"):
            log.info(f"Disparando Post #{post['id']} em modo Multi-Canal (Instagram + YouTube/Webhook + TikTok)...")
            ok_ig = publish_via_instagram_direct(post)
            ok_yt = publish_via_webhook(post)
            ok_tk = publish_via_tiktok_direct(post) if is_tiktok_authenticated() else False
            success = ok_ig or ok_yt or ok_tk
        elif q_plat in ("instagram", "instagram_direct", "instagrapi"):
            success = publish_via_instagram_direct(post)
        elif q_plat in ("tiktok", "tiktok_official"):
            from src.publisher.tiktok import publish_via_tiktok
            success = publish_via_tiktok(post)
        elif q_plat == "tiktok_direct":
            success = publish_via_tiktok_direct(post)
        elif q_plat == "webhook":
            success = publish_via_webhook(post)
        elif q_plat == "postproxy":
            success = publish_via_postproxy(post)
        elif q_plat in ("buffer", "buffer_api"):
            from src.publisher.buffer_api import publish_via_buffer
            success = publish_via_buffer(post, target_service=target_service, due_at=due_at)
        else:
            log.warning(f"Plataforma '{q_plat}' não reconhecida. Usando Webhook.")
            success = publish_via_webhook(post)

        if success:
            db.mark_queue_sent(q["id"])
            db.mark_post_published(post["id"])
            dispatched += 1
            log.info(f"Post #{post['id']} publicado e marcado como enviado.")
        else:
            db.mark_queue_failed(q["id"])

    return dispatched

def list_postproxy_profiles() -> None:
    publisher = PostproxyPublisher()
    try:
        profiles = publisher.listar_perfis()
        log.info(f"=== Perfis Conectados no Postproxy ({len(profiles)}) ===")
        for p in profiles:
            pid = p.get("id") or p.get("accountId")
            name = p.get("name") or p.get("username") or "Sem nome"
            plat = p.get("platform") or p.get("type") or "desconhecida"
            print(f"- [{str(plat).upper()}] ID: {pid} | Nome: {name}")
    except Exception as exc:
        log.error(f"Erro ao listar perfis do Postproxy: {exc}")

def run_saint_pipeline(
    target_date: date | None = None,
    publisher: str = DEFAULT_PUBLISHER,
    make_video: bool = True,
    dispatch: bool = False,
    narrator_style: str | None = None,
    target_service: str | None = None,
    due_at: str | None = None,
) -> None:
    """Executa o pipeline completo para geração do Santo do Dia em 1 comando."""
    log.info("=== [PIPELINE ESPECIAL] Santo do Dia ===")
    db = DBManager(DB_PATH)
    try:
        t_date = target_date or (date.today() + timedelta(days=1) if datetime.now().hour >= 18 else date.today())

        # 1. Identifica o Santo canônico correto para a data
        from src.collector.saints import get_saint_for_date
        saint_info = get_saint_for_date(t_date)
        saint_name = saint_info.get("name") if saint_info else None

        # 2. Idempotência estrita: verifica se o santo correto já foi gerado ou enviado
        has_saint, s_post = db.has_saint_post_for_date(t_date, saint_name=saint_name)
        if has_saint and s_post:
            is_already_sent = (
                s_post.get("status") == "published"
                or s_post.get("is_sent")
                or s_post.get("queue_status") == "sent"
            )
            if is_already_sent:
                log.info(
                    f"Post do Santo correto ({saint_name or t_date.strftime('%d/%m')}) já foi publicado/enviado "
                    f"(Post #{s_post['id']}). Ignorando execução para evitar post duplicado."
                )
                return
            elif s_post.get("status") == "created":
                # Verifica se a fila já enviou
                q_sent = db.conn.execute(
                    "SELECT id FROM queue WHERE post_id = ? AND status = 'sent'",
                    (s_post['id'],)
                ).fetchone()
                if q_sent:
                    db.mark_post_published(s_post['id'])
                    log.info(
                        f"Post do Santo correto ({saint_name or t_date.strftime('%d/%m')}) já consta como enviado na fila "
                        f"(Post #{s_post['id']}). Ignorando execução."
                    )
                    return

                log.info(
                    f"Post do Santo correto ({saint_name or t_date.strftime('%d/%m')}) já estava gerado "
                    f"(Post #{s_post['id']}). Despachando agora para publicação..."
                )
                q_item = db.conn.execute("SELECT id FROM queue WHERE post_id = ? AND status = 'pending'", (s_post['id'],)).fetchone()
                if not q_item:
                    db.enqueue(s_post['id'], publisher)
                if dispatch:
                    step_dispatch(db, platform=publisher, limit=1, make_video=make_video, post_id=s_post['id'], target_service=target_service, due_at=due_at)
                return

        saint = collect_saint_of_day(db, target_date=t_date, force=True)
        if not saint or not saint.get("verse_id"):
            log.error(f"Falha ao identificar Santo do Dia para {t_date.strftime('%d/%m')}. Pipeline abortado sem gerar conteúdo substituto.")
            return

        verse_id = saint.get("verse_id")
        ref_label = f"{saint['name']} ({saint.get('date_str', '')})"
        log.info(f"Formatando post do Santo do Dia com IA: {ref_label}...")

        is_eve = (t_date > date.today())
        ai_data = format_saint_post(
            reference=ref_label,
            text=saint.get("quote", ""),
            saint_metadata=saint,
            is_eve=is_eve
        )

        saint_hook = ai_data.get("hook_title", "")
        post_id = db.insert_post(
            verse_id=verse_id,
            formatted_text=ai_data["formatted_text"],
            hashtags=ai_data["hashtags"],
            visual_prompt=ai_data["visual_prompt"],
            caption=ai_data.get("caption", ""),
            hook_title=saint_hook,
        )

        from src.media_gen.avatar_builder import resolve_narrator_style
        eff_style = resolve_narrator_style(narrator_style, post_id=post_id, reference=ref_label)
        log.info(f"🎭 Estilo de narrador para Post #{post_id}: {eff_style}")

        log.info(f"Gerando carrossel narrativo de 5 lâminas e cenas dinâmicas para {saint['name']}...")
        from src.media_gen.carousel_builder import generate_saint_carousel, build_saint_narration_text
        slides = generate_saint_carousel(
            post_id=post_id,
            saint_name=saint["name"],
            title_hook=saint.get("quote", ""),
            story_text=saint.get("history", ""),
            prayer_text=saint.get("prayer", ""),
            hook_title=saint_hook,
            narrator_style=eff_style,
        )
        scenes_dir = slides[0].parent / "scenes" if slides else None
        v_scenes = [scenes_dir / f"scene_{i+1:02d}.png" for i in range(len(slides))] if (scenes_dir and scenes_dir.is_dir()) else slides
        img_path = (scenes_dir / "scene_01.png") if (scenes_dir and (scenes_dir / "scene_01.png").is_file()) else (
            slides[0] if slides else generate_post_image(
                post_id=post_id,
                text=ai_data["formatted_text"],
                reference=saint["name"],
                badge_text="MENSAGEM DO SANTO DO DIA",
                bg_image_path=get_saint_image(saint["name"], target_date=t_date)
            )
        )

        vid_path_str = ""
        # Santo do Dia gera vídeo sequencial com múltiplas pinturas sacras alternadas
        from src.collector.saints import get_saint_images
        from src.media_gen.image_builder import generate_saint_video_scenes
        saint_imgs = get_saint_images(saint["name"], narrator_style=eff_style)
        saint_vscenes = generate_saint_video_scenes(
            post_id=post_id,
            saint_name=saint["name"],
            title_hook=saint_hook or saint.get("quote", ""),
            saint_images=saint_imgs,
            reference=ref_label
        )
        saint_narration = build_saint_narration_text(
            saint_name=saint["name"],
            title_hook=saint.get("quote", ""),
            story_text=saint.get("history", ""),
            prayer_text=saint.get("prayer", ""),
            hook_title=saint_hook,
            narrator_style=eff_style,
        )
        if make_video:
            try:
                vid_path = generate_video_from_image(
                    saint_vscenes[0],
                    slides=saint_vscenes,
                    narration_text=saint_narration,
                    theme="saint",
                    content_type="saint",
                    narrator_style=eff_style,
                    reference=ref_label,
                    channel_niche="catholic",
                )
                if vid_path:
                    vid_path_str = str(vid_path)
            except Exception as e_vid:
                log.warning(f"Vídeo de apoio do Santo do Dia não pôde ser gerado: {e_vid}")

        db.update_post_media(post_id, str(img_path), vid_path_str, narrator_style=eff_style)
        target_platform = publisher or DEFAULT_PUBLISHER
        db.enqueue(post_id, target_platform)
        log.info(f"Post do Santo do Dia pronto na fila! (Post #{post_id} | Vídeo MP4 multi-cena 9:16 para Reels, TikTok e YouTube)")

        if dispatch:
            step_dispatch(db, platform=target_platform, limit=1, make_video=make_video, post_id=post_id, target_service=target_service, due_at=due_at)
    finally:
        db.close()


def _validate_post_matches_expected(
    db: DBManager,
    post_id: int,
    expected_source: str,
    expected_tokens: list[str] | None = None,
) -> bool:
    """Garante que o post gerado/selecionado pertence exatamente à fonte e tema esperados antes de gerar/enviar."""
    row = db.conn.execute(
        """SELECT p.id, v.source, v.reference, p.caption
           FROM posts p
           JOIN verses v ON v.id = p.verse_id
           WHERE p.id = ?""",
        (post_id,),
    ).fetchone()
    if not row:
        log.error(f"Validação falhou: Post #{post_id} não encontrado no banco.")
        return False

    actual_source = (row["source"] or "").strip().lower()
    if actual_source != expected_source.strip().lower():
        log.error(
            f"Validação de tema abortada para Post #{post_id}: fonte '{actual_source}' != esperado '{expected_source}'."
        )
        return False

    if expected_tokens:
        haystack = f"{row['reference'] or ''} {row['caption'] or ''}".lower()
        missing = [t for t in expected_tokens if t and t.lower() not in haystack]
        if missing:
            log.error(
                f"Validação de tema abortada para Post #{post_id}: tokens esperados ausentes {missing} "
                f"(ref='{row['reference']}'). Nada será gerado ou enviado."
            )
            return False

    return True


def run_novena_pipeline(
    target_date: date | None = None,
    publisher: str = DEFAULT_PUBLISHER,
    make_video: bool = True,
    dispatch: bool = False,
    narrator_style: str | None = None,
    target_service: str | None = None,
    due_at: str | None = None,
) -> int | None:
    """Executa o pipeline completo para a Novena Litúrgica ativa da data alvo (com validação estrita de tema)."""
    log.info("=== [PIPELINE ESPECIAL] Novena Litúrgica ===")
    db = DBManager(DB_PATH)
    try:
        t_date = target_date or date.today()
        nov = collect_novena_of_day(db, target_date=t_date)
        if not nov:
            log.info(f"Nenhuma novena litúrgica ativa para {t_date.strftime('%d/%m')}.")
            return None

        target_verse_id = nov.get("verse_id")
        if not target_verse_id:
            log.error("Novena ativa sem verse_id; abortando para evitar geração incorreta.")
            return None

        expected_tokens = [
            nov.get("saint_name", ""),
            f"{nov.get('novena_day', '')}º dia",
            t_date.strftime("%d/%m"),
        ]

        existing_post = db.conn.execute(
            "SELECT id, status, video_path FROM posts WHERE verse_id = ? ORDER BY id DESC LIMIT 1",
            (target_verse_id,),
        ).fetchone()

        if existing_post:
            pid = int(existing_post["id"])
            if not _validate_post_matches_expected(db, pid, "novena", expected_tokens):
                return None
            if existing_post["status"] == "published":
                log.info(f"Novena de hoje ({nov['saint_name']} - Dia {nov['novena_day']}) já publicada no Post #{pid}.")
                return pid
            log.info(f"Reaproveitando Post #{pid} já gerado para a novena de hoje ({t_date.strftime('%d/%m')})...")
            if make_video and not existing_post["video_path"]:
                step_media(db, limit=1, make_video=True, post_id=pid, narrator_style=narrator_style)
        else:
            post_ids = step_process(db, limit=1, publisher=publisher, source="novena", verse_id=target_verse_id)
            if not post_ids:
                return None
            pid = post_ids[0]
            if not _validate_post_matches_expected(db, pid, "novena", expected_tokens):
                return None
            step_media(db, limit=1, make_video=make_video, post_id=pid, narrator_style=narrator_style)

        if dispatch:
            if not _validate_post_matches_expected(db, pid, "novena", expected_tokens):
                return None
            step_dispatch(db, platform=publisher, limit=1, make_video=make_video, post_id=pid, target_service=target_service, due_at=due_at)
        log.info(f"Novena ({nov['saint_name']} - Dia {nov['novena_day']}) processada com sucesso! Post #{pid}")
        return pid
    finally:
        db.close()


def _resolve_evening_source(target_date: date | None = None) -> str:
    """
    Grade semanal devocional de alta conversão para o horário noturno (19:30):
    Prioriza a devoção popular designada para o dia da semana:
    - Seg: São Miguel Arcanjo | Ter: Santo Antônio | Qua: Santo Expedito
    - Qui: São Bento | Sex: Santa Rita | Sáb: Nossa Senhora Aparecida | Dom: Salmo 91 / Paz
    """
    return "devotional"


def run_prayer_pipeline(
    source: str = "devotional",
    publisher: str = DEFAULT_PUBLISHER,
    make_video: bool = True,
    dispatch: bool = False,
    narrator_style: str | None = None,
    target_date: date | None = None,
    target_service: str | None = None,
    due_at: str | None = None,
) -> int | None:
    """Executa o pipeline completo noturno (Devoção Semanal, Salmo, Oração Clássica ou IA) com fallback em cadeia."""
    eff_date = target_date or date.today()
    log.info(f"=== [PIPELINE ESPECIAL] Conteúdo Noturno ({source}) para {eff_date} ===")
    db = DBManager(DB_PATH)
    try:
        src_norm = (source or "devotional").strip().lower()
        if src_norm in ("mercy", "misericordia", "divina_misericordia", "15h"):
            chain = ["mercy", "devotional", "prayer", "psalm"]
        elif src_norm in ("devotional", "devocional", "devocao", "devotion"):
            chain = ["devotional", "psalm", "prayer", "ai_prayer", "evening_wisdom"]
        elif src_norm in ("psalm", "salmo", "salmos"):
            chain = ["psalm", "devotional", "prayer", "ai_prayer", "evening_wisdom"]
        elif src_norm == "ai_prayer":
            chain = ["ai_prayer", "devotional", "prayer", "evening_wisdom", "psalm"]
        elif src_norm == "evening_wisdom":
            chain = ["evening_wisdom", "devotional", "prayer", "ai_prayer", "psalm"]
        else:
            chain = ["prayer", "devotional", "ai_prayer", "evening_wisdom", "psalm"]

        item = None
        used_source = "prayer"
        for cand in chain:
            try:
                if cand == "mercy":
                    collected_m = collect_mercy_hour_prayer(db)
                    item = collected_m[0] if collected_m else None
                elif cand == "devotional":
                    collected_dev = collect_devotional_evening_prayer(db, target_date=eff_date)
                    item = collected_dev[0] if collected_dev else None
                elif cand == "psalm":
                    item = collect_psalm_of_day(db)
                elif cand == "ai_prayer":
                    item = collect_ai_evening_prayer(db)
                elif cand == "evening_wisdom":
                    item = collect_saint_wisdom_or_motivation(db, count=1)
                else:
                    item = collect_classic_prayers(db, count=1)
            except Exception as exc_col:
                log.warning(f"Falha na coleta noturna '{cand}': {exc_col}")
                item = None
            if item:
                used_source = cand
                break

        if not item:
            log.warning("Nenhuma oração, salmo ou reflexão disponível para coleta após fallback completo.")
            return None

        db_source = "psalm" if used_source == "psalm" else "prayer"
        post_ids = step_process(db, limit=1, publisher=publisher, source=db_source)
        if not post_ids:
            return None
        pid = post_ids[0]
        step_media(db, limit=1, make_video=make_video, post_id=pid, narrator_style=narrator_style)
        if dispatch:
            step_dispatch(db, platform=publisher, limit=1, make_video=make_video, post_id=pid, target_service=target_service, due_at=due_at)
        log.info(f"Conteúdo noturno ({used_source}) processado com sucesso! Post #{pid}")
        return pid
    finally:
        db.close()


def run_story_pipeline(
    mode: str = "story",
    passage: str | None = None,
    place_id: str | None = None,
    style: str | None = None,
    publisher: str = DEFAULT_PUBLISHER,
    make_video: bool = True,
    dispatch: bool = False,
    allow_network: bool = True,
    db_path: Path | None = None,
    output_root: Path | None = None,
    channel_niche: str | None = None,
    kids_format: str = "pov_animal",
) -> int | None:
    """
    Gera rascunho de História Bíblica Animada (padrão 3D) ou Reconstrução Histórica ('Como era...'),
    salvando no banco para revisão humana no painel antes de publicar (dispatch=False por padrão).
    """
    from src.story import (
        build_story_video,
        generate_story_script,
        get_curated_kids_poc_script,
        get_curated_poc_script,
        get_place,
        pick_next_kids_story_entry,
        pick_next_place_entry,
        pick_next_story_entry,
    )

    niche_norm = (channel_niche or "catholic").strip().lower()
    is_kids = niche_norm == "kids"
    eff_kids_fmt = (kids_format or "pov_animal").strip().lower()
    eff_mode = "place" if (mode or "").strip().lower() in ("place", "como_era", "local") else "story"
    log.info(f"=== [PIPELINE HISTÓRIA] Modo: {eff_mode} | Nicho: {niche_norm} ===")

    db = DBManager(db_path or DB_PATH)
    try:
        if is_kids:
            used_rows = db.conn.execute(
                "SELECT reference FROM verses WHERE source = ?",
                (f"kids_{eff_kids_fmt}",),
            ).fetchall()
        else:
            used_rows = db.conn.execute(
                "SELECT reference FROM verses WHERE source IN ('story', 'place')"
            ).fetchall()
        used_refs = [str(r[0]) for r in used_rows if r and r[0]]

        if is_kids:
            eff_style = style or ("3d_kids_calm" if eff_kids_fmt == "calm_sleep" else "3d_kids")
            if passage:
                script = generate_story_script(
                    reference=passage,
                    mode="story",
                    place_id=place_id,
                    allow_network=allow_network,
                    audience="kids",
                    kids_format=eff_kids_fmt,
                )
            else:
                entry = pick_next_kids_story_entry(used_refs, kids_format=eff_kids_fmt)
                if not allow_network:
                    script = get_curated_kids_poc_script(kids_format=eff_kids_fmt)
                else:
                    script = generate_story_script(
                        reference=entry["reference"],
                        mode="story",
                        place_id=entry.get("place_id"),
                        allow_network=allow_network,
                        audience="kids",
                        kids_format=eff_kids_fmt,
                    )
            script.style = eff_style
            hashtags = ["bichinhosdaarca", "historiabiblicainfantil", "desenhocristao", "bibliaforkids", "ebd"]
        elif eff_mode == "place":
            place = get_place(place_id) if place_id else pick_next_place_entry(used_refs)
            if not place:
                place = pick_next_place_entry(used_refs)
            if place["id"] == "mar_galileia_barco_pesca" and (not allow_network or not passage):
                script = get_curated_poc_script("mc_4_35_41", mode="place")
            else:
                facts = "; ".join(place.get("archaeological_facts", []))
                ref_label = passage or f"Como era {place['name']}"
                script = generate_story_script(
                    reference=ref_label,
                    passage_text=facts,
                    mode="place",
                    place_id=place["id"],
                    num_scenes=5,
                    allow_network=allow_network,
                )
            script.style = style or "historical_realistic"
            hashtags = ["comoeranabiblia", "arqueologiabiblica", "biblia", "fe", "historia"]
        else:
            if passage:
                norm_p = passage.strip().lower().replace(",", "_").replace(" ", "_")
                if norm_p in ("mc_4_35_41", "mc_4.35-41", "tempestade"):
                    script = get_curated_poc_script("mc_4_35_41", mode="story")
                else:
                    script = generate_story_script(
                        reference=passage,
                        mode="story",
                        place_id=place_id,
                        allow_network=allow_network,
                    )
            else:
                entry = pick_next_story_entry(used_refs)
                if entry["key"] == "mc_4_35_41":
                    script = get_curated_poc_script("mc_4_35_41", mode="story")
                else:
                    script = generate_story_script(
                        reference=entry["reference"],
                        mode="story",
                        place_id=entry["place_id"],
                        allow_network=allow_network,
                    )
            script.style = style or STORY_STYLE
            hashtags = ["historiabiblica", "desenho3d", "biblia", "fe", "evangelho"]

        raw_hash_key = f"{niche_norm}|{eff_mode}|{eff_kids_fmt if is_kids else ''}|{script.reference}|{script.style}|{date.today().isoformat()}"
        content_hash = hashlib.sha256(raw_hash_key.encode("utf-8")).hexdigest()
        if db.verse_exists(content_hash):
            content_hash = hashlib.sha256(f"{raw_hash_key}|{time.time_ns()}".encode("utf-8")).hexdigest()

        full_narration = " ".join(s.narration for s in script.scenes)
        verse_source = f"kids_{eff_kids_fmt}" if is_kids else eff_mode
        verse_id = db.insert_verse(
            source=verse_source,
            reference=f"{script.title} ({script.reference})",
            text=full_narration,
            content_hash=content_hash,
            translation=f"Story {script.style}",
        )
        post_id = db.insert_post(
            verse_id=verse_id,
            formatted_text=full_narration,
            hashtags=hashtags,
            visual_prompt=script.scenes[0].visual_en if script.scenes else "",
            hook_title=script.hook_title,
            channel_niche="kids" if is_kids else "catholic",
        )

        stories_root = Path(output_root) if output_root else (Path(OUTPUT_VIDEOS).parent / "stories")
        try:
            res = build_story_video(
                script=script,
                output_dir=stories_root / f"post_{post_id:04d}",
                slug=f"post_{post_id:04d}",
                allow_network_images=allow_network,
                allow_placeholder_fallback=not allow_network,
                enable_particles=make_video,
                channel_niche="kids" if is_kids else None,
                kids_format=eff_kids_fmt if is_kids else None,
            )
        except Exception:
            db.delete_post_draft(post_id)
            raise

        db.update_post_media(
            post_id=post_id,
            image_path=str(res["contact_sheet_path"]),
            video_path=str(res["video_path"]),
        )
        db.conn.execute(
            "UPDATE posts SET formatted_text = ?, caption = ? WHERE id = ?",
            (res["caption"], res["caption"], post_id),
        )
        db.conn.commit()

        if dispatch:
            db.enqueue(post_id, publisher)
            step_dispatch(db, platform=publisher, limit=1, make_video=True, post_id=post_id)

        log.info(f"História ({eff_mode}, {script.style}) gerada para revisão: Post #{post_id}")
        return post_id
    finally:
        db.close()

def run_gospel_part2_pipeline(
    publisher: str = DEFAULT_PUBLISHER,
    make_video: bool = True,
    target_service: str | None = None,
    due_at: str | None = None,
) -> int | None:
    """Cria, renderiza e publica a Parte 2 do Evangelho do Dia (somente se a Parte 1 foi dividida)."""
    import json as _json

    log.info("=== [PIPELINE] Evangelho do Dia - Parte 2 ===")
    db = DBManager(DB_PATH)
    try:
        p1 = db.get_recent_multipart_gospel_post()
        if not p1:
            log.info("Evangelho de hoje cabe em 1 vídeo (ou não foi gerado). Sem Parte 2.")
            return None
        if p1.get("status") != "published":
            log.info(f"Parte 1 (Post #{p1['id']}) ainda não foi publicada. Parte 2 aguardando.")
            return None

        total = int(p1.get("part_total") or 2)
        existing = db.get_gospel_part_post(p1["verse_id"], 2)
        if existing and existing.get("status") == "published":
            log.info(f"Parte 2 já publicada (Post #{existing['id']}).")
            return existing["id"]

        if existing:
            pid = existing["id"]
        else:
            try:
                hashtags = _json.loads(p1.get("hashtags") or "[]")
            except Exception:
                hashtags = []
            pid = db.insert_post(
                verse_id=p1["verse_id"],
                formatted_text=p1["formatted_text"],
                hashtags=hashtags,
                visual_prompt=p1.get("visual_prompt", ""),
                caption=_gospel_part_caption(p1.get("caption", ""), 2, total),
                hook_title="A CONTINUAÇÃO DO EVANGELHO DE HOJE",
            )
            db.set_post_part(pid, 2, total)

        step_media(db, limit=1, make_video=make_video, post_id=pid)
        step_dispatch(db, platform=publisher, limit=1, make_video=make_video, post_id=pid, target_service=target_service, due_at=due_at)
        log.info(f"Evangelho Parte 2 processado! Post #{pid}")
        return pid
    finally:
        db.close()


def run_carousel_pipeline(
    source: str = "gospel",
    target_date: date | None = None,
    publisher: str = DEFAULT_PUBLISHER
) -> bool:
    """Publica especificamente o Carrossel 4:5 das lâminas para o feed do Instagram."""
    log.info(f"=== [PIPELINE CARROSSEL 4:5] Origem: {source} ===")
    db = DBManager(DB_PATH)
    t_date = target_date or date.today()

    try:
        target_post = None
        if source == "gospel":
            cur = db.conn.execute(
                """SELECT p.*, v.reference, v.source as verse_source
                   FROM posts p
                   JOIN verses v ON p.verse_id = v.id
                   WHERE v.source = 'gospel' AND date(p.created_at) >= date('now', '-1 day')
                   ORDER BY p.id DESC LIMIT 1"""
            )
            r = cur.fetchone()
            if r:
                target_post = dict(r)
            else:
                run_pipeline(source="gospel", count=1, make_video=True, publisher=publisher, dispatch_limit=0)
                cur2 = db.conn.execute(
                    """SELECT p.*, v.reference, v.source as verse_source
                       FROM posts p
                       JOIN verses v ON p.verse_id = v.id
                       WHERE v.source = 'gospel'
                       ORDER BY p.id DESC LIMIT 1"""
                )
                r2 = cur2.fetchone()
                if r2:
                    target_post = dict(r2)

        elif source in ("saint", "santo"):
            # Busca o post do Santo do Dia (gerado na véspera ou hoje)
            cur = db.conn.execute(
                """SELECT p.*, v.reference, v.source as verse_source
                   FROM posts p
                   JOIN verses v ON p.verse_id = v.id
                   WHERE v.source = 'saint' AND date(p.created_at) >= date('now', '-2 days')
                   ORDER BY p.id DESC LIMIT 1"""
            )
            r = cur.fetchone()
            if r:
                target_post = dict(r)
            else:
                run_saint_pipeline(target_date=t_date, publisher=publisher, make_video=False, dispatch=False)
                cur2 = db.conn.execute(
                    """SELECT p.*, v.reference, v.source as verse_source
                       FROM posts p
                       JOIN verses v ON p.verse_id = v.id
                       WHERE v.source = 'saint'
                       ORDER BY p.id DESC LIMIT 1"""
                )
                r2 = cur2.fetchone()
                if r2:
                    target_post = dict(r2)

        elif source in ("prayer", "oracao", "oracoes"):
            cur = db.conn.execute(
                """SELECT p.*, v.reference, v.source as verse_source
                   FROM posts p JOIN verses v ON p.verse_id = v.id
                   WHERE v.source = 'prayer' AND date(p.created_at) >= date('now', '-1 day')
                   ORDER BY p.id DESC LIMIT 1"""
            )
            r = cur.fetchone()
            if r:
                target_post = dict(r)
            else:
                run_prayer_pipeline(source="prayer", publisher=publisher, make_video=False, dispatch=False)
                cur2 = db.conn.execute(
                    """SELECT p.*, v.reference, v.source as verse_source
                       FROM posts p JOIN verses v ON p.verse_id = v.id
                       WHERE v.source = 'prayer'
                       ORDER BY p.id DESC LIMIT 1"""
                )
                r2 = cur2.fetchone()
                if r2:
                    target_post = dict(r2)

        elif source in ("psalm", "salmo", "salmos"):
            cur = db.conn.execute(
                """SELECT p.*, v.reference, v.source as verse_source
                   FROM posts p JOIN verses v ON p.verse_id = v.id
                   WHERE v.source = 'psalm' AND date(p.created_at) >= date('now', '-1 day')
                   ORDER BY p.id DESC LIMIT 1"""
            )
            r = cur.fetchone()
            if r:
                target_post = dict(r)
            else:
                run_prayer_pipeline(source="psalm", publisher=publisher, make_video=False, dispatch=False)
                cur2 = db.conn.execute(
                    """SELECT p.*, v.reference, v.source as verse_source
                       FROM posts p JOIN verses v ON p.verse_id = v.id
                       WHERE v.source = 'psalm'
                       ORDER BY p.id DESC LIMIT 1"""
                )
                r2 = cur2.fetchone()
                if r2:
                    target_post = dict(r2)

        elif source in ("novena", "novenas"):
            cur = db.conn.execute(
                """SELECT p.*, v.reference, v.source as verse_source
                   FROM posts p JOIN verses v ON p.verse_id = v.id
                   WHERE v.source = 'novena' AND date(p.created_at) >= date('now', '-1 day')
                   ORDER BY p.id DESC LIMIT 1"""
            )
            r = cur.fetchone()
            if r:
                target_post = dict(r)
            else:
                run_novena_pipeline(publisher=publisher, make_video=False, dispatch=False)
                cur2 = db.conn.execute(
                    """SELECT p.*, v.reference, v.source as verse_source
                       FROM posts p JOIN verses v ON p.verse_id = v.id
                       WHERE v.source = 'novena'
                       ORDER BY p.id DESC LIMIT 1"""
                )
                r2 = cur2.fetchone()
                if r2:
                    target_post = dict(r2)

        if not target_post:
            log.warning(f"Nenhum post disponível para gerar carrossel da origem '{source}'.")
            return False

        # Verifica se as lâminas 4:5 do carrossel existem no disco
        img_p = target_post.get("image_path") or ""
        has_slides = False
        if img_p:
            p_img = Path(img_p)
            c_dir = p_img.parent if "carousel_" in p_img.parent.name.lower() else (p_img.parent.parent if "carousel_" in p_img.parent.parent.name.lower() else None)
            if c_dir:
                slides = [s for s in c_dir.iterdir() if s.is_file() and s.name.startswith("slide_")]
                if slides:
                    has_slides = True

        if not has_slides:
            log.info(f"Lâminas do carrossel não encontradas para o Post #{target_post['id']}. Gerando agora...")
            step_media(db, limit=1, make_video=False, post_id=target_post["id"])
            target_post = dict(db.conn.execute("SELECT * FROM posts WHERE id = ?", (target_post["id"],)).fetchone())

        from src.publisher.buffer_api import publish_via_buffer
        ok = publish_via_buffer(target_post, target_service="instagram,tiktok", prefer_carousel=True)
        if ok:
            log.info(f"✅ Carrossel do Post #{target_post['id']} publicado com sucesso (Instagram Feed + TikTok Photo Mode)!")
            return True
        else:
            log.error(f"❌ Falha ao publicar Carrossel do Post #{target_post['id']}.")
            return False
    except Exception as exc:
        log.error(f"Erro no run_carousel_pipeline: {exc}")
        return False
    finally:
        db.close()



def run_gospel_pipeline(
    slot: str = "morning",
    theme: str | None = None,
    publisher: str = DEFAULT_PUBLISHER,
    make_video: bool = True,
    dispatch: bool = False,
    narrator_style: str | None = None,
    target_date: date | None = None,
    target_service: str | None = None,
    due_at: str | None = None,
) -> int | None:
    """Executa o pipeline completo do canal Evangélico / Gospel:
    - slot == 'morning': Café com Deus / Palavra Matinal (06:00)
    - slot == 'midday': Pílula de Fé (Ansiedade, Cura, Família) (12:00)
    - slot == 'evening': Oração da Noite & Salmo de Paz (21:00)
    """
    log.info(f"=== [PIPELINE GOSPEL] Slot: {slot.upper()} (Data: {target_date or date.today()}) ===")
    db = DBManager(DB_PATH)
    try:
        item = collect_gospel_devotional(db, slot=slot, theme=theme)
        if not item:
            log.warning(f"Não foi possível coletar devocional Gospel para slot {slot}")
            return None

        if item.get("source") == "classic":
            ai_data = format_classic_devotional_post(item, slot=slot)
            final_caption = append_source_attribution(
                ai_data.get("caption", ""),
                source="classic",
                translation=item.get("bible_ref", "Domínio Público"),
                formatted_text=ai_data["formatted_text"],
                hashtags=ai_data.get("hashtags"),
            )
        else:
            ai_data = format_gospel_devotional_post(item["reference"], item["text"], slot=slot)
            final_caption = append_source_attribution(
                ai_data.get("caption", ""),
                source="bible",
                translation=item.get("translation", "Almeida Atualizada 1900"),
                formatted_text=ai_data["formatted_text"],
                hashtags=ai_data.get("hashtags"),
            )
        post_id = db.insert_post(
            verse_id=item["verse_id"],
            formatted_text=ai_data["formatted_text"],
            hashtags=ai_data.get("hashtags", []),
            visual_prompt=ai_data.get("visual_prompt", ""),
            caption=final_caption,
            hook_title=ai_data.get("hook_title", ""),
            channel_niche="gospel",
        )
        target_platform = publisher or DEFAULT_PUBLISHER
        db.enqueue(post_id, target_platform)

        if make_video:
            step_media(db, make_video=True, post_id=post_id, narrator_style=narrator_style)

        if dispatch:
            log.info(f"Disparando post Gospel #{post_id} via {target_platform}...")
            step_dispatch(db, platform=target_platform, limit=1, make_video=make_video, post_id=post_id, target_service=target_service, due_at=due_at)

        log.info(f"✅ Pipeline Gospel concluído com sucesso: Post ID={post_id} ({item['reference']})")
        return post_id
    except Exception as exc:
        log.error(f"Erro no pipeline Gospel ({slot}): {exc}")
        return None
    finally:
        db.close()


def run_contemplative_prayer_pipeline(
    channel_niche: str = "gospel",
    theme: str = "gratitude",
    publisher: str = DEFAULT_PUBLISHER,
    make_video: bool = True,
    dispatch: bool = False,
    target_date: date | None = None,
    target_service: str | None = None,
    due_at: str | None = None,
) -> int | None:
    """Executa o pipeline de Oração Contemplativa da Manhã (~2m30s, canvas limpo, @PortalAlmaeLuz style)."""
    niche_clean = (channel_niche or "gospel").lower().strip()
    log.info(f"=== [PIPELINE ORAÇÃO CONTEMPLATIVA] Nicho: {niche_clean.upper()} (Data: {target_date or date.today()}) ===")
    from src.processor.ai_formatter import format_contemplative_morning_prayer
    db = DBManager(DB_PATH)
    try:
        ref_title = "Oração da Manhã com Deus" if niche_clean == "gospel" else "Oração da Manhã ao Senhor"
        ai_data = format_contemplative_morning_prayer(channel_niche=niche_clean, theme=theme, reference=ref_title)

        import hashlib
        v_hash = hashlib.sha256(ai_data["prayer_body"].encode("utf-8")).hexdigest()
        verse_id = db.insert_verse(
            source="contemplative_prayer",
            reference=ref_title,
            text=ai_data["prayer_body"],
            content_hash=v_hash,
            translation="Devocional Matinal",
        )

        post_id = db.insert_post(
            verse_id=verse_id,
            formatted_text=ai_data["formatted_text"],
            hashtags=ai_data.get("hashtags", []),
            visual_prompt=ai_data.get("visual_prompt", ""),
            caption=ai_data.get("caption", ""),
            hook_title=ai_data.get("hook_title", ""),
            channel_niche=niche_clean,
        )
        target_platform = publisher or DEFAULT_PUBLISHER
        db.enqueue(post_id, target_platform)

        if make_video:
            step_media(db, make_video=True, post_id=post_id, narrator_style="classic")

        if dispatch:
            log.info(f"Disparando Oração Contemplativa #{post_id} via {target_platform}...")
            step_dispatch(db, platform=target_platform, limit=1, make_video=make_video, post_id=post_id, target_service=target_service, due_at=due_at)

        log.info(f"✅ Pipeline Oração Contemplativa concluído: Post ID={post_id} ({ref_title})")
        return post_id
    except Exception as exc:
        log.error(f"Erro no pipeline Oração Contemplativa ({niche_clean}): {exc}")
        return None
    finally:
        db.close()


def run_pipeline(
    source: str = "both",
    count: int = POSTS_PER_RUN,
    make_video: bool = True,
    publisher: str = DEFAULT_PUBLISHER,
    dispatch_limit: int | None = None,
    theme: str = "general",
    narrator_style: str | None = None,
    target_service: str | None = None,
    due_at: str | None = None,
) -> None:
    # Delegação para pipelines especializados
    if source in ("saint", "saints", "santo"):
        from datetime import timedelta
        target_saint_date = date.today() + timedelta(days=1)
        run_saint_pipeline(
            target_date=target_saint_date,
            publisher=publisher,
            make_video=make_video,
            dispatch=True,
            narrator_style=narrator_style,
        )
        return
    elif source in ("novena", "novenas"):
        run_novena_pipeline(
            publisher=publisher, make_video=make_video, dispatch=True, narrator_style=narrator_style
        )
        return
    elif source in ("prayer", "prayers", "oracao", "oracoes", "psalm", "salmo"):
        run_prayer_pipeline(
            source=source, publisher=publisher, make_video=make_video, dispatch=True, narrator_style=narrator_style
        )
        return
    elif source in ("morning_prayer", "contemplative_prayer"):
        target_niche = "gospel" if theme == "gospel" else "catholic"
        run_contemplative_prayer_pipeline(
            channel_niche=target_niche, publisher=publisher, make_video=make_video, dispatch=True, theme=theme
        )
        return

    db = DBManager(DB_PATH)
    try:

        step_collect(db, source=source, count=count, theme=theme)
        step_process(db, limit=count, publisher=publisher, theme=theme, source=source if source != "both" else None)
        step_media(db, limit=count, make_video=make_video, narrator_style=narrator_style)
        limit_to_send = dispatch_limit if dispatch_limit is not None else count
        step_dispatch(db, platform=publisher, limit=limit_to_send, make_video=make_video, target_service=target_service, due_at=due_at)
        log.info(f"Pipeline concluído com sucesso! (Tema: {theme})")
    finally:
        db.close()

def check_and_catchup_missed_post(
    db: DBManager,
    source: str = "both",
    make_video: bool = True,
    publisher: str = "buffer",
    daily_count: int = 1,
) -> None:
    """
    Auto-recuperação pós-reinicialização / queda do daemon:
    Verifica as janelas oficiais do dia (06:30, 12:00, 15:00 seg/qua/sex e 21:30).
    Se o horário já passou e o post da janela ainda não foi enviado hoje, executa o catch-up.
    """
    now = datetime.now().astimezone()
    today = now.date()

    morning_start = datetime.combine(today, dtime.fromisoformat(MORNING)).astimezone()
    morning_end = datetime.combine(today, dtime(11, 59, 59)).astimezone()

    midday_start = datetime.combine(today, dtime.fromisoformat(MIDDAY)).astimezone()
    mercy_start = datetime.combine(today, dtime.fromisoformat(MERCY_HOUR)).astimezone()
    evening_start = datetime.combine(today, dtime.fromisoformat(EVENING)).astimezone()
    midday_end = evening_start - timedelta(seconds=1)
    evening_end = datetime.combine(today, dtime(23, 59, 59)).astimezone()

    log.info(f"[SELF-HEALING] Verificando se posts do dia foram entregues ({now.strftime('%d/%m/%Y %H:%M:%S')})...")

    # Garante que os blocos da Live 24/7 estejam sincronizados para a data de hoje
    try:
        from scripts.daily_live_sync import sync_today_gospel, sync_today_saint, sync_today_gospel_live
        if now.hour >= 6:
            sync_today_gospel(today, force=False)
            sync_today_gospel_live(today, force=False)
        if now.hour >= 12:
            sync_today_saint(today, force=False)
    except Exception as e_ls:
        log.warning(f"Aviso ao checar sincronização da Live 24/7: {e_ls}")

    if now < morning_start:
        log.info(f"⏳ Madrugada / início da manhã. Aguardando agendamento matinal ({MORNING} - Evangelho do Dia).")
        return

    # Janela 1: Evangelho do Dia (08:00)
    if morning_start <= now <= morning_end:
        has_morning, post_info = db.has_post_published_between(morning_start, morning_end)
        if has_morning and post_info:
            pub_time = post_info.get("published_at", "")
            log.info(f"✅ [OK] Post matinal do Evangelho ({MORNING}) já foi publicado (Post #{post_info.get('id')} às {pub_time[:19]}).")
        else:
            log.warning(f"⚠️ [CATCH-UP] Horário do Evangelho ({MORNING}) já passou e não foi enviado!")
            log.info("🚀 Executando post de recuperação matinal (Evangelho do Dia) agora...")
            try:
                run_pipeline(
                    source="gospel",
                    count=daily_count,
                    make_video=make_video,
                    publisher=publisher,
                    dispatch_limit=daily_count,
                    theme="morning",
                )
                log.info("✅ Post de recuperação do Evangelho concluído com sucesso!")
            except Exception as exc:
                log.error(f"❌ Falha ao executar post de recuperação matinal: {exc}")

        # Parte 2 do Evangelho (09:30): recupera se já passou do horário e ainda não saiu
        part2_start = datetime.combine(today, dtime.fromisoformat(MORNING_PART2)).astimezone()
        if now >= part2_start:
            try:
                run_gospel_part2_pipeline(publisher=publisher, make_video=make_video, target_service="tiktok,instagram")
            except Exception as exc:
                log.error(f"❌ Falha ao recuperar Parte 2 do Evangelho: {exc}")
        return

    # Janela 2: 12:00 - Santo do Dia Oficial (+ 15:00 Hora da Misericórdia seg/qua/sex)
    if midday_start <= now <= midday_end:
        has_saint, post_info = db.has_post_published_between(midday_start, midday_end, source="saint")
        if not (has_saint and post_info):
            from src.collector.saints import get_saint_for_date
            s_info = get_saint_for_date(today)
            has_saint, post_info = db.has_saint_post_for_date(today, saint_name=s_info.get("name") if s_info else None)

        if has_saint and post_info:
            pub_time = post_info.get("published_at", "") or "enviado"
            log.info(f"✅ [OK] Post do Santo do Dia (12:00) de hoje já foi publicado (Post #{post_info.get('id')} às {pub_time[:19]}).")
        else:
            log.warning("⚠️ [CATCH-UP] Horário do Santo do Dia (12:00) já passou e não foi enviado!")
            log.info("🚀 Executando post de Santo do Dia (12:00) agora...")
            try:
                run_saint_pipeline(
                    target_date=today,
                    publisher=publisher,
                    make_video=make_video,
                    dispatch=True,
                    target_service="tiktok,instagram",
                )
                log.info("✅ Post do Santo do Dia concluído com sucesso!")
            except Exception as exc:
                log.error(f"❌ Falha ao executar post do Santo do Dia: {exc}")

        if now >= mercy_start:
            has_mercy, mercy_info = db.has_post_published_between(mercy_start, midday_end, source="prayer")
            if has_mercy and mercy_info:
                pub_m = mercy_info.get("published_at", "")
                log.info(f"✅ [OK] Hora da Misericórdia ({MERCY_HOUR}) já foi publicada (Post #{mercy_info.get('id')} às {pub_m[:19]}).")
            else:
                pending_mercy = db.conn.execute(
                    """SELECT p.id FROM posts p
                       JOIN verses v ON v.id = p.verse_id
                       WHERE p.status = 'created' AND v.source = 'prayer'
                         AND lower(v.reference) LIKE '%miseric%'
                         AND date(p.created_at) >= date('now', '-1 day')
                       ORDER BY p.id DESC LIMIT 1"""
                ).fetchone()
                if pending_mercy:
                    log.info(f"⏳ [AGUARDANDO APROVAÇÃO] Hora da Misericórdia #{pending_mercy['id']} já está na fila de aprovação.")
                else:
                    log.warning(f"⚠️ [CATCH-UP] Hora da Misericórdia ({MERCY_HOUR}) já passou e não foi enviada!")
                    log.info("🚀 Executando catch-up da Hora da Misericórdia agora...")
                    try:
                        run_prayer_pipeline(source="mercy", publisher=publisher, make_video=make_video, dispatch=True, target_date=today, target_service="tiktok,instagram")
                        log.info("✅ Hora da Misericórdia concluída com sucesso!")
                    except Exception as exc:
                        log.error(f"❌ Falha ao executar catch-up da Hora da Misericórdia: {exc}")

        # Catch-up de Novena Litúrgica (17:30) quando ativa no catálogo
        novena_start = datetime.combine(today, dtime.fromisoformat(NOVENA_TIME)).astimezone()
        if now >= novena_start:
            active_novena = check_active_novena(today)
            if active_novena:
                has_novena, novena_info = db.has_post_published_between(novena_start, midday_end, source="novena")
                if has_novena and novena_info:
                    pub_n = novena_info.get("published_at", "")
                    log.info(f"✅ [OK] Novena ({NOVENA_TIME}) já foi publicada (Post #{novena_info.get('id')} às {pub_n[:19]}).")
                else:
                    pending_novena = db.conn.execute(
                        """SELECT p.id FROM posts p
                           JOIN verses v ON v.id = p.verse_id
                           WHERE p.status = 'created' AND v.source = 'novena'
                             AND date(p.created_at) >= date('now', '-1 day')
                           ORDER BY p.id DESC LIMIT 1"""
                    ).fetchone()
                    if pending_novena:
                        log.info(f"⏳ [AGUARDANDO APROVAÇÃO] Novena #{pending_novena['id']} já está na fila de aprovação.")
                    else:
                        log.warning(f"⚠️ [CATCH-UP] Novena ({NOVENA_TIME} - {active_novena['saint_name']} Dia {active_novena['novena_day']}) já passou e não foi enviada!")
                        try:
                            run_novena_pipeline(target_date=today, publisher=publisher, make_video=make_video, dispatch=True, target_service="tiktok,instagram")
                            log.info("✅ Catch-up de Novena concluído com sucesso!")
                        except Exception as exc:
                            log.error(f"❌ Falha ao executar catch-up de Novena: {exc}")
        return

    # Janela 3: Devoção Noturna / Completas
    if now >= evening_start:
        has_evening, post_info = db.has_post_published_between(evening_start, evening_end)
        if not (has_evening and post_info):
            # Evita duplicar ou publicar automaticamente se já existe post noturno aguardando aprovação na fila
            pending_ev = db.conn.execute(
                """SELECT p.id, p.created_at FROM posts p
                   JOIN verses v ON v.id = p.verse_id
                   WHERE p.status = 'created' AND v.source IN ('prayer', 'psalm')
                     AND date(p.created_at) >= date('now', '-1 day')
                   ORDER BY p.id DESC LIMIT 1"""
            ).fetchone()
            if pending_ev:
                log.info(f"⏳ [AGUARDANDO APROVAÇÃO] Post noturno #{pending_ev['id']} já está na fila de aprovação.")
                return

        if has_evening and post_info:
            pub_time = post_info.get("published_at", "")
            log.info(f"✅ [OK] Post noturno das {EVENING} de hoje já foi publicado (Post #{post_info.get('id')} às {pub_time[:19]}).")
        else:
            log.warning(f"⚠️ [CATCH-UP] Horário noturno ({EVENING}) já passou e NENHUM post foi enviado nesta janela!")
            log.info(f"🚀 Executando post noturno (Grade Devocional {EVENING}) agora...")
            try:
                run_prayer_pipeline(source="devotional", publisher=publisher, make_video=make_video, dispatch=True, target_date=today, target_service="tiktok,instagram")
                log.info("✅ Post noturno concluído com sucesso!")
            except Exception as exc:
                log.error(f"❌ Falha ao executar post noturno: {exc}")
        return


def run_videoflow_cut(
    url: str,
    preset: str = "biblico",
    wait: bool = False,
    count: int = 3,
    publisher: str = DEFAULT_PUBLISHER,
    db: DBManager = None
) -> None:
    """Solicita corte inteligente de vídeo ao VideoFlow e opcionalmente importa para o banco."""
    from src.integrations.videoflow_client import VideoFlowClient
    client = VideoFlowClient()
    if not client.is_online():
        log.warning("⚠️ Serviço VideoFlow não respondeu em http://localhost:8000. Verifique se o backend do VideoFlow está ativo.")

    log.info(f"🎬 Solicitando cortes inteligentes para: {url} | Preset: {preset}")
    try:
        job = client.request_cuts(
            source_url=url,
            cut_mode="highlights",
            niche_preset=preset,
            max_clips=count,
            publish_mode="draft",
        )
        job_id = job.get("job_id")
        log.info(f"✅ Job registrado no VideoFlow! ID: {job_id}")

        if wait and db:
            log.info("⏳ Aguardando renderização do VideoFlow para importar clipes...")
            job_data = client.wait_for_job(job_id)
            post_ids = client.import_to_bible_reels(job_data, db)
            log.info(f"✨ Importação concluída! {len(post_ids)} vídeo(s) importados para o Bible-Reels: {post_ids}")
    except Exception as exc:
        log.error(f"❌ Falha ao solicitar cortes no VideoFlow: {exc}")

def main() -> None:
    parser = argparse.ArgumentParser(description="Bible Reels Content Automation Engine")
    parser.add_argument("--all", action="store_true", help="Executa todo o pipeline")
    parser.add_argument("--collect", action="store_true", help="Executa apenas etapa de coleta")
    parser.add_argument("--process", action="store_true", help="Executa apenas etapa de processamento IA")
    parser.add_argument("--media", action="store_true", help="Executa apenas renderização de mídia")
    parser.add_argument("--dispatch", action="store_true", help="Dispara itens da fila de publicação")
    parser.add_argument("--source", choices=["bible", "quotes", "both", "saint", "gospel", "prayer", "psalm", "novena", "community", "morning_prayer", "contemplative_prayer"], default="both", help="Origem dos dados")
    parser.add_argument("--morning-prayer", "--contemplative-prayer", action="store_true", help="Gera post de Oração Contemplativa da Manhã (~2m30s, canvas limpo, @PortalAlmaeLuz style)")
    parser.add_argument("--saint", action="store_true", help="Gera post completo do Santo do Dia (coleta, IA, arte e fila)")
    parser.add_argument("--novena", action="store_true", help="Gera post da Novena Litúrgica ativa (Dia 1 a 9)")
    parser.add_argument("--gospel", action="store_true", help="Gera post do Evangelho do Dia (liturgia diária oficial)")
    parser.add_argument("--gospel-part2", action="store_true", help="Gera e publica a Parte 2 do Evangelho do Dia (quando dividido)")
    parser.add_argument("--prayer", action="store_true", help="Gera post de Grandes Orações e Salmos clássicos")
    parser.add_argument("--mercy", action="store_true", help="Gera post da Hora da Misericórdia (15h)")
    parser.add_argument("--psalm", action="store_true", help="Gera post do Salmo Responsorial do Dia")
    parser.add_argument("--community", action="store_true", help="Gera post de Oração Comunitária com nomes de inscritos")
    parser.add_argument("--story", action="store_true", help="Gera História Bíblica animada (padrão 3D) para revisão")
    parser.add_argument("--story-place", action="store_true", help="Gera vídeo 'Como era na Bíblia' para revisão")
    parser.add_argument("--story-passage", type=str, default=None, help="Passagem bíblica ou place_id opcional para história")
    parser.add_argument("--story-style", type=str, default=None, help="Estilo visual da história (3d_animated, 2d_storybook, historical_realistic)")
    parser.add_argument("--carousel", action="store_true", help="Dispara a versão Carrossel 4:5 para o feed do Instagram")
    parser.add_argument("--count", type=int, default=POSTS_PER_RUN, help="Quantidade de itens")
    parser.add_argument("--no-video", action="store_true", help="Desativa renderização de vídeo MP4 (gera apenas imagem estática)")
    parser.add_argument("--video", action="store_true", default=True, help="Gera vídeo MP4 dinâmico com narração (ativo por padrão)")
    parser.add_argument("--publisher", choices=["all", "tiktok", "instagram_direct", "tiktok_direct", "webhook", "postproxy", "buffer"], default=DEFAULT_PUBLISHER, help="Canal de publicação")
    parser.add_argument("--theme", choices=["morning", "midday", "evening", "general", "ansiedade", "cansaco", "medo", "familia", "esperanca", "cura", "sunday_blessing", "castelo_forte", "classic"], default="general", help="Tema ou dor emocional do post")
    parser.add_argument("--list-profiles", action="store_true", help="Lista perfis conectados no Postproxy")
    parser.add_argument("--analytics", action="store_true", help="Sincroniza métricas do Buffer e exibe painel de inteligência")
    parser.add_argument("--daemon", action="store_true", help="Executa em segundo plano com agendamento diário")
    parser.add_argument("--niche", choices=["catholic", "gospel", "kids", "all"], default="catholic", help="Nicho de canal (catholic | gospel | kids | all)")
    parser.add_argument("--kids-format", choices=["pov_animal", "calm_sleep", "quiz_mystery"], default="pov_animal", help="Formato editorial do canal infantil Bichinhos da Arca")
    parser.add_argument("--no-publish", action="store_true", help="Força geração apenas em rascunho local sem publicar")
    parser.add_argument("--gospel-slot", choices=["morning", "midday", "evening"], default="morning", help="Slot do devocional Gospel")
    parser.add_argument("--gospel-devotional", action="store_true", help="Gera devocional do canal Gospel (Café com Deus / Palavra Matinal)")
    parser.add_argument("--cut-url", type=str, default="", help="URL do YouTube ou vídeo para corte inteligente no VideoFlow")
    parser.add_argument("--cut-preset", type=str, default="biblico", help="Preset do VideoFlow (padrão: biblico)")
    parser.add_argument("--cut-wait", action="store_true", help="Aguarda conclusão do job no VideoFlow e importa vídeos gerados")
    parser.add_argument(
        "--narrator-style",
        choices=["classic", "mascot", "first_person", "auto"],
        default=None,
        help="Estilo do narrador 3D ('classic', 'mascot', 'first_person', 'auto')",
    )
    parser.add_argument("--kids-musical", action="store_true", help="Estúdio Musical Infantil (Ideia, Passagem Bíblica ou Música)")
    parser.add_argument("--input-mode", choices=["idea", "passage", "music"], default="idea", help="Base de entrada do Estúdio Kids")
    parser.add_argument("--input-text", type=str, default="", help="Ideia livre ou tema do clipe musical infantil")
    parser.add_argument("--input-ref", type=str, default="", help="Referência bíblica opcional (ex: Lc 15,1-7)")
    parser.add_argument("--audio-file", type=str, default="", help="Caminho para MP3/WAV pronto (modo music)")
    parser.add_argument("--lyrics-file", type=str, default="", help="Arquivo TXT com letra opcional")
    parser.add_argument("--preset", choices=["hybrid_standard", "hybrid_eco", "free_upload"], default="hybrid_standard", help="Preset de custo do Estúdio Kids")
    parser.add_argument("--aspect", choices=["both", "16:9", "9:16"], default="both", help="Formato de saída (both = 16:9 TV + 9:16 Celular + Short)")
    parser.add_argument("--duration", type=int, default=30, help="Duração alvo em segundos (30, 60, 95, 120)")
    parser.add_argument("--characters", type=str, default="ovelhinha", help="Personagens separados por vírgula (ex: ovelhinha,leaozinho)")
    parser.add_argument("--resume-project", type=str, default="", help="Slug do projeto em data/kids_projects para retomar")
    parser.add_argument("--confirm-paid", action="store_true", help="Autoriza chamadas pagas (Lyria 3 / Gemini Image) após revisar custo")
    parser.add_argument("--on-quota-exhausted", choices=["pause", "ken_burns"], default="pause", help="Comportamento se acabar cota HF ZeroGPU")

    args = parser.parse_args()
    make_video_eff = not args.no_video

    if args.list_profiles:
        list_postproxy_profiles()
        return

    db = DBManager(DB_PATH)

    if args.analytics:
        from src.analytics.metrics_collector import collect_buffer_metrics, print_analytics_report
        summary = collect_buffer_metrics(db)
        print_analytics_report(summary)
        db.close()
        return

    if args.daemon:
        import schedule
        daily_count = 1 if args.count == POSTS_PER_RUN else args.count
        log.info("Iniciando modo Daemon com grade litúrgica e de alta conversão:")
        log.info(f"  🔔 {LIVE_SYNC_MORNING} -> Live 24/7: Pré-render Evangelho Católico + Palavra Gospel (16:9 e 9:16)")
        log.info(f"  🙏 {CATHOLIC_CONTEMPLATIVE_MORNING} -> Vídeo 9:16: Oração Contemplativa da Manhã (Católico - diário)")
        log.info(f"  🌅 {MORNING} -> Vídeo 9:16: Evangelho do Dia - Liturgia CNBB (Católico - diário)")
        log.info(f"  🌅 {MORNING_PART2} -> Vídeo 9:16: Evangelho do Dia - Parte 2 (somente se o texto integral exceder 170s)")
        log.info(f"  🔔 {LIVE_SYNC_MIDDAY} -> Live 24/7: Pré-render Santo de Hoje (16:9 e 9:16)")
        log.info(f"  🕊️ {MIDDAY} -> Vídeo 9:16: Santo do Dia Oficial (Católico - diário)")
        log.info(f"  ❤️ {MERCY_HOUR} -> Vídeo 9:16: Hora da Misericórdia (Católico - diário)")
        log.info(f"  🎬 {STORY_TIME} -> Rascunho 9:16: História Bíblica 3D / Como Era na Bíblia (ter/qui/sáb/dom)")
        log.info(f"  🕊️ {NOVENA_TIME} -> Vídeo 9:16: Novena Litúrgica (quando ativa no catálogo)")
        log.info(f"  🌙 {EVENING} -> Vídeo 9:16: Devoção Noturna & Meditações Clássicas (Católico - rotação livre)")
        log.info(f"  ☀️ {GOSPEL_MORNING} -> Vídeo 9:16: Café com Deus / Palavra Matinal (Gospel - diário)")
        log.info(f"  🙏 {GOSPEL_CONTEMPLATIVE_MORNING} -> Vídeo 9:16: Oração Contemplativa da Manhã (Gospel - diário)")
        log.info(f"  🌿 {GOSPEL_MIDDAY} -> Vídeo 9:16: Pílula de Fé (Gospel - diário)")
        log.info(f"  🌙 {GOSPEL_EVENING} -> Vídeo 9:16: Oração da Noite & Salmo de Paz (Gospel - diário)")
        log.info(f"  📊 {ANALYTICS} -> Sincronização de Métricas & Analytics")

        def _today_iso_at(hhmm: str) -> str:
            tz_br = timezone(timedelta(hours=-3))
            return datetime.combine(date.today(), dtime.fromisoformat(hhmm), tzinfo=tz_br).isoformat()

        def _already_dispatched_today(sources: tuple[str, ...], niche: str, after_hhmm: str = "00:00") -> bool:
            tz_br = timezone(timedelta(hours=-3))
            today_d = date.today()
            start_dt = datetime.combine(today_d, dtime.fromisoformat(after_hhmm), tzinfo=tz_br)
            end_dt = datetime.combine(today_d, dtime(23, 59, 59), tzinfo=tz_br)
            for src in sources:
                ok, info = db.has_post_published_between(start_dt, end_dt, source=src)
                if ok and info and (info.get("channel_niche") or "catholic").lower() == niche.lower():
                    return True
            return False

        # 0a. Pré-render da Live 24/7 às 05:30 (Evangelho Católico + Palavra Gospel)
        def _live_sync_gospel_job():
            try:
                log.info(f"🔔 [{LIVE_SYNC_MORNING}] Sincronizando Evangelho Católico e Palavra Gospel para as Lives 24/7...")
                from scripts.daily_live_sync import sync_today_gospel, sync_today_gospel_live
                today_d = date.today()
                sync_today_gospel(today_d)
                sync_today_gospel_live(today_d)
            except Exception as e_ls:
                log.warning(f"Falha na sincronização matinal das Lives: {e_ls}")

        schedule.every().day.at(LIVE_SYNC_MORNING).do(_live_sync_gospel_job)

        # 1a. Agendamento Católico das 06:00 (Oração Contemplativa da Manhã - sem YouTube)
        def _catholic_contemplative_job():
            log.info(f"🙏 [{CATHOLIC_CONTEMPLATIVE_MORNING}] Publicando Oração Contemplativa da Manhã (Canal Católico)...")
            run_contemplative_prayer_pipeline(
                channel_niche="catholic", publisher=args.publisher, make_video=make_video_eff,
                dispatch=True, target_service="tiktok,instagram",
            )

        schedule.every().day.at(CATHOLIC_CONTEMPLATIVE_MORNING).do(_catholic_contemplative_job)

        # 1b0. Pré-render 15m antes das 08:00 para agendar no Buffer (inclui YouTube com due_at exato)
        catholic_morning_pre = prerender_time_for(MORNING)
        def _morning_prerender_job():
            log.info(f"⏳ [{catholic_morning_pre}] Pré-gerando Evangelho do Dia (Católico) agendado para {MORNING}...")
            run_pipeline(
                source="gospel", count=daily_count, make_video=make_video_eff,
                publisher=args.publisher, dispatch_limit=daily_count, theme="morning",
                due_at=_today_iso_at(MORNING),
            )

        schedule.every().day.at(catholic_morning_pre).do(_morning_prerender_job)

        # 1b. Agendamento Católico das 08:00 (fallback se pré-render das 07:45 não rodou)
        def _morning_job():
            if _already_dispatched_today(("gospel",), "catholic", "00:00"):
                log.info(f"✅ [{MORNING}] Evangelho do Dia já pré-gerado e agendado hoje. Pulando duplicata.")
                return
            log.info(f"🌅 [{MORNING}] Matinal Oficial: Evangelho do Dia (Liturgia Diária CNBB)")
            run_pipeline(source="gospel", count=daily_count, make_video=make_video_eff, publisher=args.publisher, dispatch_limit=daily_count, theme="morning")

        schedule.every().day.at(MORNING).do(_morning_job)

        # 1c. Agendamento das 10:00 (Evangelho do Dia - Parte 2, apenas TikTok/Instagram)
        def _morning_part2_job():
            log.info(f"🌅 [{MORNING_PART2}] Evangelho do Dia - Parte 2 (se houver)")
            run_gospel_part2_pipeline(publisher=args.publisher, make_video=make_video_eff, target_service="tiktok,instagram")

        schedule.every().day.at(MORNING_PART2).do(_morning_part2_job)

        # 1c. Pré-render da Live 24/7 às 11:30 (Santo do Dia)
        def _live_sync_saint_job():
            try:
                log.info(f"🔔 [{LIVE_SYNC_MIDDAY}] Sincronizando Santo de Hoje para a Live 24/7...")
                from scripts.daily_live_sync import sync_today_saint
                sync_today_saint(date.today())
            except Exception as e_ls:
                log.warning(f"Falha na sincronização do Santo da Live: {e_ls}")

        schedule.every().day.at(LIVE_SYNC_MIDDAY).do(_live_sync_saint_job)

        # 2. Agendamento das 12:00 (Meio-dia: Santo do Dia Oficial - TikTok/Instagram)
        def _midday_saint_job():
            log.info("🕊️ [12:00] Publicando Santo do Dia oficial (Vídeo 9:16)...")
            run_saint_pipeline(
                target_date=date.today(),
                publisher=args.publisher,
                make_video=make_video_eff,
                dispatch=True,
                target_service="tiktok,instagram",
            )

        schedule.every().day.at(MIDDAY).do(_midday_saint_job)

        # 2b. Agendamento das 15:00 (Hora da Misericórdia - diário, TikTok/Instagram)
        def _mercy_hour_job():
            today = date.today()
            log.info(f"🕊️ [{MERCY_HOUR}] Publicando Hora da Misericórdia (Vídeo 9:16 - diário)...")
            run_prayer_pipeline(
                source="mercy",
                publisher=args.publisher,
                make_video=make_video_eff,
                dispatch=True,
                target_date=today,
                target_service="tiktok,instagram",
            )

        schedule.every().day.at(MERCY_HOUR).do(_mercy_hour_job)

        # 2c. Agendamento de Novena Litúrgica (17:30 - TikTok/Instagram)
        def _novena_job():
            today = date.today()
            active = check_active_novena(today)
            if not active:
                log.info(f"🕊️ [{NOVENA_TIME}] Nenhuma novena litúrgica ativa hoje ({today.strftime('%d/%m')}). Slot dispensado.")
                return
            log.info(f"🕊️ [{NOVENA_TIME}] Publicando Novena Litúrgica ativa: {active['saint_name']} (Dia {active['novena_day']}/{active['total_days']})...")
            run_novena_pipeline(
                target_date=today, publisher=args.publisher, make_video=make_video_eff,
                dispatch=True, target_service="tiktok,instagram",
            )

        schedule.every().day.at(NOVENA_TIME).do(_novena_job)

        # 3a. Pré-render 15m antes das 20:00 para agendar Noturno Católico (inclui YouTube com due_at exato)
        catholic_evening_pre = prerender_time_for(CATHOLIC_YOUTUBE_EVENING)
        def _evening_prerender_job():
            today = date.today()
            from config.posting_schedule import resolve_evening_devotion
            dev_info = resolve_evening_devotion(today)
            log.info(f"⏳ [{catholic_evening_pre}] Pré-gerando Noturno ({dev_info.get('name')}) agendado para {CATHOLIC_YOUTUBE_EVENING}...")
            run_prayer_pipeline(
                source="devotional", publisher=args.publisher, make_video=make_video_eff,
                dispatch=True, target_date=today, due_at=_today_iso_at(CATHOLIC_YOUTUBE_EVENING),
            )

        schedule.every().day.at(catholic_evening_pre).do(_evening_prerender_job)

        # 3. Agendamento Noturno / Completas (21:30 - fallback sem YouTube se não pré-gerado às 19:45)
        def _evening_prayer_job():
            if _already_dispatched_today(("prayer", "psalm"), "catholic", "18:00"):
                log.info(f"✅ [{EVENING}] Noturno Católico já pré-gerado e agendado hoje. Pulando duplicata.")
                return
            today = date.today()
            from config.posting_schedule import resolve_evening_devotion
            dev_info = resolve_evening_devotion(today)
            log.info(f"🌙 Noturno Oficial ({EVENING}): Devoção de {dev_info.get('name')} — {dev_info.get('focus')}")
            run_prayer_pipeline(
                source="devotional", publisher=args.publisher, make_video=make_video_eff,
                dispatch=True, target_date=today, target_service="tiktok,instagram",
            )

        schedule.every().day.at(EVENING).do(_evening_prayer_job)

        # 3b. Agendamento semanal (15:30 ter/qui/sáb histórias 3D + dom 'Como era...') sem envio automático
        def _weekly_story_job():
            mode = resolve_weekly_story_mode(date.today())
            if not mode:
                return
            log.info(f"🎬 [{STORY_TIME}] Gerando rascunho semanal ({mode}) para revisão humana no painel...")
            run_story_pipeline(mode=mode, publisher=args.publisher, make_video=make_video_eff, dispatch=False)

        schedule.every().day.at(STORY_TIME).do(_weekly_story_job)

        # 4a0. Pré-render Gospel 15m antes das 06:00 (inclui YouTube com due_at exato)
        gospel_morning_pre = prerender_time_for(GOSPEL_MORNING)
        def _gospel_morning_prerender_job():
            log.info(f"⏳ [{gospel_morning_pre}] Pré-gerando Café com Deus (Gospel) agendado para {GOSPEL_MORNING}...")
            run_gospel_pipeline(
                slot="morning", publisher=args.publisher, make_video=make_video_eff,
                dispatch=True, due_at=_today_iso_at(GOSPEL_MORNING),
            )

        schedule.every().day.at(gospel_morning_pre).do(_gospel_morning_prerender_job)

        # 4a. Agendamento Gospel das 06:00 (fallback se pré-render das 05:45 não rodou)
        def _gospel_morning_job():
            if _already_dispatched_today(("bible", "classic", "gospel"), "gospel", "00:00"):
                log.info(f"✅ [{GOSPEL_MORNING}] Café com Deus (Gospel) já pré-gerado hoje. Pulando duplicata.")
                return
            log.info(f"☀️ [{GOSPEL_MORNING}] Publicando Café com Deus (Canal Gospel - diário)...")
            run_gospel_pipeline(slot="morning", publisher=args.publisher, make_video=make_video_eff, dispatch=True)

        schedule.every().day.at(GOSPEL_MORNING).do(_gospel_morning_job)

        # 4a2. Agendamento Gospel das 09:00 (Oração Contemplativa da Manhã - TikTok/Instagram)
        def _gospel_contemplative_job():
            log.info(f"🙏 [{GOSPEL_CONTEMPLATIVE_MORNING}] Publicando Oração Contemplativa da Manhã (Canal Gospel - diário)...")
            run_contemplative_prayer_pipeline(
                channel_niche="gospel", publisher=args.publisher, make_video=make_video_eff,
                dispatch=True, target_service="tiktok,instagram",
            )

        schedule.every().day.at(GOSPEL_CONTEMPLATIVE_MORNING).do(_gospel_contemplative_job)

        # 4b. Agendamento Gospel das 12:00 (Pílula de Fé - TikTok/Instagram)
        def _gospel_midday_job():
            log.info(f"🌿 [{GOSPEL_MIDDAY}] Publicando Pílula de Fé (Canal Gospel)...")
            run_gospel_pipeline(
                slot="midday", publisher=args.publisher, make_video=make_video_eff,
                dispatch=True, target_service="tiktok,instagram",
            )

        schedule.every().day.at(GOSPEL_MIDDAY).do(_gospel_midday_job)

        # 4c0. Pré-render Gospel 15m antes das 21:00 (inclui YouTube com due_at exato)
        gospel_evening_pre = prerender_time_for(GOSPEL_EVENING)
        def _gospel_evening_prerender_job():
            log.info(f"⏳ [{gospel_evening_pre}] Pré-gerando Oração da Noite (Gospel) agendado para {GOSPEL_EVENING}...")
            run_gospel_pipeline(
                slot="evening", publisher=args.publisher, make_video=make_video_eff,
                dispatch=True, due_at=_today_iso_at(GOSPEL_EVENING),
            )

        schedule.every().day.at(gospel_evening_pre).do(_gospel_evening_prerender_job)

        # 4c. Agendamento Gospel das 21:00 (fallback se pré-render das 20:45 não rodou)
        def _gospel_evening_job():
            if _already_dispatched_today(("bible", "classic", "gospel"), "gospel", "18:00"):
                log.info(f"✅ [{GOSPEL_EVENING}] Oração da Noite (Gospel) já pré-gerada hoje. Pulando duplicata.")
                return
            log.info(f"🌙 [{GOSPEL_EVENING}] Publicando Oração da Noite & Salmo de Paz (Canal Gospel)...")
            run_gospel_pipeline(slot="evening", publisher=args.publisher, make_video=make_video_eff, dispatch=True)

        schedule.every().day.at(GOSPEL_EVENING).do(_gospel_evening_job)

        # Agendamento das 23:15 (Loop de Métricas & Analytics Noturno)
        def _analytics_job():
            try:
                log.info("📊 Sincronizando métricas de engajamento do Buffer...")
                from src.analytics.metrics_collector import collect_buffer_metrics, print_analytics_report
                summary = collect_buffer_metrics(db)
                print_analytics_report(summary)
            except Exception as e_an:
                log.warning(f"Falha na sincronização periódica de analytics: {e_an}")
            try:
                from src.community.agent import run_interaction_cycle
                run_interaction_cycle(limit_per_run=10)
            except Exception as e_comm:
                log.warning(f"Ciclo de comentários ignorado: {e_comm}")

        schedule.every().day.at(ANALYTICS).do(_analytics_job)

        # Executa verificação inicial de auto-recuperação (Catch-up)
        check_and_catchup_missed_post(
            db=db,
            source=args.source,
            make_video=make_video_eff,
            publisher=args.publisher,
            daily_count=daily_count,
        )

        while True:
            schedule.run_pending()
            time.sleep(30)

    if args.kids_musical or args.resume_project:
        from src.story.musical_builder import create_musical_draft, render_musical_episode
        if args.resume_project:
            res = render_musical_episode(
                args.resume_project,
                confirm_paid=args.confirm_paid,
                on_quota_exhausted=args.on_quota_exhausted,
            )
            log.info(f"Projeto '{res['slug']}' status={res['status']} outputs={res.get('outputs')}")
            db.close()
            return

        lyrics_txt = ""
        if args.lyrics_file and Path(args.lyrics_file).is_file():
            lyrics_txt = Path(args.lyrics_file).read_text(encoding="utf-8")
        chars = [c.strip() for c in (args.characters or "ovelhinha").split(",") if c.strip()]
        draft = create_musical_draft(
            input_mode=args.input_mode,
            content=args.input_text,
            reference=args.input_ref,
            custom_audio_path=args.audio_file or None,
            custom_lyrics=lyrics_txt,
            preset_id=args.preset,
            duration_target=args.duration,
            aspect_ratio=args.aspect,
            characters=chars,
        )
        cost = draft["cost_estimate"]
        log.info(
            f"Rascunho criado: {draft['slug']} | Cenas únicas: {cost['num_unique_scenes']} | "
            f"Custo estimado: ${cost['total_usd']:.4f} (~R$ {cost['total_brl']:.2f})"
        )
        if args.confirm_paid or cost["total_usd"] == 0.0:
            res = render_musical_episode(
                draft["slug"],
                confirm_paid=args.confirm_paid,
                on_quota_exhausted=args.on_quota_exhausted,
            )
            log.info(f"Estúdio Kids finalizado: status={res['status']} outputs={res.get('outputs')}")
        else:
            log.info(
                f"Modo revisão ativo (nenhuma API paga chamada). Revise {draft['project_dir']}/project_state.json "
                f"e rode com: python main.py --resume-project {draft['slug']} --confirm-paid"
            )
        db.close()
        return

    if args.morning_prayer or args.source in ("morning_prayer", "contemplative_prayer"):
        target_niche = args.niche if args.niche in ("catholic", "gospel") else "gospel"
        run_contemplative_prayer_pipeline(
            channel_niche=target_niche,
            publisher=args.publisher,
            make_video=make_video_eff,
            dispatch=args.dispatch,
            theme=args.theme if args.theme != "general" else "gratitude",
        )
        return

    if args.gospel_devotional or (args.niche == "gospel" and not args.daemon):
        slot = args.gospel_slot
        if args.theme in ("morning", "evening", "midday"):
            slot = args.theme
        run_gospel_pipeline(
            slot=slot,
            theme=args.theme,
            publisher=args.publisher,
            make_video=make_video_eff,
            dispatch=args.dispatch,
            narrator_style=args.narrator_style,
        )
        return

    if args.carousel:
        src = args.source if args.source in ("gospel", "prayer", "psalm", "saint", "novena") else "gospel"
        run_carousel_pipeline(source=src, publisher=args.publisher)
        return

    if args.gospel_part2:
        run_gospel_part2_pipeline(publisher=args.publisher, make_video=make_video_eff)
        return

    if args.saint:
        run_saint_pipeline(
            publisher=args.publisher, make_video=make_video_eff, dispatch=args.dispatch,
            narrator_style=args.narrator_style,
        )
        return

    if args.novena:
        run_novena_pipeline(
            publisher=args.publisher, make_video=make_video_eff, dispatch=args.dispatch,
            narrator_style=args.narrator_style,
        )
        return

    if args.psalm:
        run_prayer_pipeline(
            source="psalm", publisher=args.publisher, make_video=make_video_eff, dispatch=args.dispatch,
            narrator_style=args.narrator_style,
        )
        return

    if args.prayer:
        run_prayer_pipeline(
            source="prayer", publisher=args.publisher, make_video=make_video_eff, dispatch=args.dispatch,
            narrator_style=args.narrator_style,
        )
        return

    if args.mercy:
        run_prayer_pipeline(
            source="mercy", publisher=args.publisher, make_video=make_video_eff, dispatch=args.dispatch,
            narrator_style=args.narrator_style,
        )
        return

    if args.community:
        run_pipeline(
            source="community", count=1, make_video=make_video_eff, publisher=args.publisher,
            theme="evening", narrator_style=args.narrator_style,
        )
        return

    if args.story or args.story_place:
        s_mode = "place" if args.story_place else "story"
        run_story_pipeline(
            mode=s_mode,
            passage=None if args.story_place else args.story_passage,
            place_id=args.story_passage if args.story_place else None,
            style=args.story_style,
            publisher=args.publisher,
            make_video=make_video_eff,
            dispatch=bool(args.dispatch and not args.no_publish),
            channel_niche=args.niche if args.niche != "all" else "catholic",
            kids_format=args.kids_format,
        )
        return
    if args.cut_url:
        run_videoflow_cut(url=args.cut_url, preset=args.cut_preset, wait=args.cut_wait, count=args.count, publisher=args.publisher, db=db)
        db.close()
        return


    if args.all or len(sys.argv) == 1:
        run_pipeline(
            source=args.source, count=args.count, make_video=make_video_eff,
            publisher=args.publisher, theme=args.theme, narrator_style=args.narrator_style,
        )
        return

    try:
        if args.collect:
            step_collect(db, source=args.source, count=args.count, theme=args.theme)
        if args.process:
            step_process(db, limit=args.count, publisher=args.publisher, theme=args.theme)
        if args.media:
            step_media(db, limit=args.count, make_video=make_video_eff, narrator_style=args.narrator_style)
        if args.dispatch:
            step_dispatch(db, platform=args.publisher, make_video=make_video_eff)
    finally:
        db.close()

if __name__ == "__main__":
    main()
