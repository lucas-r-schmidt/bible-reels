"""
src/publisher/buffer_api.py
---------------------------
Publicação direta no Buffer via nova API GraphQL (https://api.buffer.com).
Elimina o Make.com/n8n do meio: Python -> Buffer -> TikTok (parceiro oficial, sem risco de ban).

.env necessário:
    BUFFER_API_KEY=...                 # https://publish.buffer.com/settings/api
    BUFFER_CHANNEL_IDS=id1,id2         # opcional; se vazio, descobre canais automaticamente
    BUFFER_SERVICES=tiktok             # serviços usados na descoberta automática (ex: tiktok,instagram,youtube)
    BUFFER_MODE=addToQueue             # addToQueue | shareNow
    BUFFER_AI_DISCLOSURE=true          # marca vídeo TikTok como conteúdo gerado por IA
    BUFFER_DRAFT=false                 # true = salva como rascunho (teste sem publicar)

Uso CLI:
    .venv\\Scripts\\python.exe -m src.publisher.buffer_api --channels
    .venv\\Scripts\\python.exe -m src.publisher.buffer_api --post-id 12
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

import requests

from config.settings import ROOT_DIR, OUTPUT_VIDEOS, OUTPUT_IMAGES
from src.processor.ai_formatter import append_ai_disclosure
from src.utils.logger import get_logger

log = get_logger(__name__)

BUFFER_API_URL = "https://api.buffer.com"


def _load_env() -> None:
    from dotenv import load_dotenv
    load_dotenv(ROOT_DIR / ".env", override=True)


def _gql(query: str) -> dict[str, Any]:
    """Executa query/mutation GraphQL no Buffer e retorna `data`. Levanta RuntimeError em erro."""
    api_key = os.getenv("BUFFER_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("BUFFER_API_KEY ausente no .env (gere em https://publish.buffer.com/settings/api).")

    resp = requests.post(
        BUFFER_API_URL,
        json={"query": query},
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        timeout=60,
    )
    try:
        payload = resp.json()
    except ValueError:
        raise RuntimeError(f"Buffer HTTP {resp.status_code}: {resp.text[:300]}")

    if payload.get("errors"):
        raise RuntimeError(f"Buffer GraphQL errors: {payload['errors']}")
    if resp.status_code >= 400:
        raise RuntimeError(f"Buffer HTTP {resp.status_code}: {payload}")
    return payload.get("data") or {}


def list_channels() -> list[dict[str, Any]]:
    """Lista todos os canais de todas as organizações da conta."""
    data = _gql("query { account { organizations { id name } } }")
    orgs = (data.get("account") or {}).get("organizations") or []
    channels: list[dict[str, Any]] = []
    for org in orgs:
        q = (
            "query { channels(input: { organizationId: %s }) "
            "{ id name displayName service isQueuePaused } }" % json.dumps(org["id"])
        )
        for ch in _gql(q).get("channels") or []:
            ch["organizationId"] = org["id"]
            channels.append(ch)
    return channels


def _resolve_channel_ids(niche: str = "catholic") -> list[str]:
    env_var = "BUFFER_GOSPEL_CHANNEL_IDS" if (niche or "").lower() == "gospel" else "BUFFER_CHANNEL_IDS"
    explicit = [c.strip() for c in os.getenv(env_var, "").split(",") if c.strip()]
    if explicit:
        return explicit
    if (niche or "").lower() == "gospel":
        log.warning("Nenhum canal configurado em BUFFER_GOSPEL_CHANNEL_IDS no .env.")
        return []
    services = {s.strip().lower() for s in os.getenv("BUFFER_SERVICES", "tiktok").split(",") if s.strip()}
    found = [c["id"] for c in list_channels() if str(c.get("service", "")).lower() in services]
    if not found:
        log.error(f"Nenhum canal Buffer encontrado para serviços {services}. Conecte o TikTok em buffer.com.")
    return found


def _find_media(post_data: dict[str, Any]) -> Path | None:
    for candidate in (post_data.get("video_path"), post_data.get("image_path")):
        if not candidate:
            continue
        p = Path(candidate)
        for option in (p, OUTPUT_VIDEOS / p.name, OUTPUT_IMAGES / p.name):
            if option.is_file():
                return option
    return None


_EMOJI_STRIP_RE = re.compile(r"[\U00010000-\U0010FFFF\u2600-\u27BF\uFE0F\u200D]")
_PROPER_NOUNS = (
    "Jesus", "Deus", "Cristo", "Senhor", "Maria", "Nossa Senhora",
    "Espírito Santo", "São", "Santo", "Santa", "Salmo", "Salmos",
    "Evangelho", "Lucas", "Marcos", "Mateus", "João", "Pedro", "Paulo",
    "Judas", "Tadeu", "Francisco", "Galvão", "Frei", "Davi", "Bíblia",
    "Novena", "Galileia", "Belém", "Nazaré", "Jerusalém", "Israel", "Igreja",
)


def _strip_emojis(text: str) -> str:
    cleaned = _EMOJI_STRIP_RE.sub("", text or "")
    return re.sub(r"\s+", " ", cleaned).strip()


def _normalize_caps(text: str) -> str:
    words = re.findall(r"[A-Za-zÀ-Úà-ú]{2,}", text)
    caps_count = sum(1 for w in words if w.isupper())
    if caps_count <= 2:
        return text
    norm = text.lower()
    norm = re.sub(r"(^|[.!?:\-—]\s+)([a-zà-ú])", lambda m: m.group(1) + m.group(2).upper(), norm)
    for noun in _PROPER_NOUNS:
        norm = re.sub(rf"\b{re.escape(noun.lower())}\b", noun, norm)
    return norm


def _truncate_words(text: str, max_len: int) -> str:
    if len(text) <= max_len:
        return text
    cut = text[:max_len].rsplit(" ", 1)[0].rstrip(".,;:-—– ")
    return cut if len(cut) >= 12 else text[:max_len].rstrip(".,;:-—– ")


def _extract_ref_anchor(reference: str) -> str:
    ref = _strip_emojis(reference or "").strip()
    if not ref:
        return ""
    m_inner = re.search(r"\(([^)]+)\)", ref)
    inner = m_inner.group(1).strip() if m_inner else ""
    m_day = re.search(r"(\d{1,2}[ºoªa]?\s*Dia)", ref, re.IGNORECASE)
    if "novena" in ref.lower() and m_day:
        return m_day.group(1).title()
    m_psalm = re.search(r"\bSalmos?\s+(\d+)\b", ref, re.IGNORECASE)
    if m_psalm:
        return f"Salmo {m_psalm.group(1)}"
    m_verse = re.search(
        r"\b(Mt|Mc|Lc|Jo|Sl|At|Rm|1Co|2Co|Gl|Ef|Fp|Cl|Hb|Tg|1Pe|2Pe|1Jo|Ap|Gn|Ex|Is|Jr|Dn|Pv|1Sm|2Sm)\s+\d+(?:[,:]\d+(?:-\d+)?)?",
        inner or ref,
        re.IGNORECASE,
    )
    if m_verse:
        return m_verse.group(0)
    clean_name = re.sub(r"\s*\(\d{1,2}/\d{1,2}\)\s*", "", ref).strip()
    clean_name = re.sub(r"\s*-\s*\d{1,2}/\d{1,2}$", "", clean_name).strip()
    if len(clean_name) <= 24:
        return clean_name
    tokens = clean_name.split()
    return f"{tokens[0]} {tokens[-1]}" if len(tokens) >= 2 else clean_name[:24]


def _youtube_title(text: str, hook_title: str = "", reference: str = "") -> str:
    """Formata título conciso para YouTube Shorts (<= 60 chars) priorizando hook_title e âncora concreta."""
    hook_clean = _strip_emojis((hook_title or "").replace("#", "")).strip(' "\'“”«»')
    if hook_clean:
        base = _normalize_caps(hook_clean)
        anchor = _extract_ref_anchor(reference)
        has_digit = bool(re.search(r"\d", base))
        has_anchor = bool(anchor and anchor.lower() in base.lower())
        if anchor and not has_digit and not has_anchor and len(base) + len(anchor) + 3 <= 52:
            base = f"{base} ({anchor})"
        base = _truncate_words(base, 52)
    else:
        raw_lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
        first_line = _strip_emojis((raw_lines[0] if raw_lines else "Palavra de Fé").replace("#", "")).strip(' "\'“”«»')
        first_line = re.sub(r"\s*#shorts\b", "", first_line, flags=re.IGNORECASE).strip()
        if len(first_line) > 52:
            first_line = re.sub(r"^(?:Santo do Dia|Evangelho do Dia|Novena)\s*[:—–-]\s*", "", first_line, flags=re.IGNORECASE)
            first_line = re.sub(r"\s*\(\d{1,2}/\d{1,2}\)", "", first_line).strip()
        base = _truncate_words(_normalize_caps(first_line), 52)

    if not base:
        base = "Palavra de Fé"
    if "#shorts" not in base.lower():
        base = f"{base} #Shorts"
    return base[:100]


def _format_youtube_description(text: str, hook_title: str = "", reference: str = "") -> str:
    """Garante referência/tema completo nas 2 primeiras linhas da descrição (snippet de busca YouTube)."""
    raw = (text or "").strip()
    ref_clean = re.sub(r"\s*-\s*\d{1,2}/\d{1,2}$", "", (reference or "").strip()).strip()
    if not ref_clean:
        return raw
    first_two = "\n".join(raw.splitlines()[:2]).lower()
    anchor = _extract_ref_anchor(ref_clean).lower()
    if ref_clean.lower() in first_two or (anchor and anchor in first_two):
        return raw
    return f"{ref_clean}\n\n{raw}".strip()


def _build_create_post(channel_id: str, service: str, text: str, media_urls: list[str], is_video: bool,
                       mode: str | None = None, draft: bool | None = None, due_at: str | None = None,
                       title: str | None = None) -> str:
    mode = mode or os.getenv("BUFFER_MODE", "addToQueue").strip() or "addToQueue"
    if draft is None:
        draft = os.getenv("BUFFER_DRAFT", "false").strip().lower() in ("1", "true", "yes")

    if is_video:
        asset_str = '{ video: { url: %s } }' % json.dumps(media_urls[0])
    else:
        # Suporta múltiplos assets de imagem (Carrossel no Instagram)
        asset_str = ', '.join(['{ image: { url: %s } }' % json.dumps(u) for u in media_urls])

    ai = "true" if os.getenv("BUFFER_AI_DISCLOSURE", "true").strip().lower() in ("1", "true", "yes") else "false"
    metadata = ""
    if service == "tiktok" and is_video:
        metadata = "metadata: { tiktok: { isAiGenerated: %s } }" % ai
    elif service == "instagram":
        ig_type = "reel" if is_video else "post"
        metadata = "metadata: { instagram: { type: %s, shouldShareToFeed: true, isAiGenerated: %s } }" % (ig_type, ai)
    elif service == "youtube":
        category = os.getenv("BUFFER_YT_CATEGORY", "22").strip() or "22"  # 22 = People & Blogs
        yt_title = title or _youtube_title(text)
        metadata = (
            "metadata: { youtube: { title: %s, categoryId: %s, isAiGenerated: %s, madeForKids: false } }"
            % (json.dumps(yt_title), json.dumps(category), ai)
        )

    if due_at:
        scheduling_part = f"schedulingType: automatic\n        mode: customScheduled\n        dueAt: {json.dumps(due_at)}"
    else:
        scheduling_part = f"schedulingType: automatic\n        mode: {mode}"

    return """
    mutation {
      createPost(input: {
        text: %s
        channelId: %s
        %s
        saveToDraft: %s
        assets: [%s]
        %s
      }) {
        ... on PostActionSuccess { post { id dueAt } }
        ... on MutationError { message }
      }
    }""" % (json.dumps(text), json.dumps(channel_id), scheduling_part, "true" if draft else "false", asset_str, metadata)


def get_post_status(post_id: str) -> dict[str, Any]:
    """Consulta status de publicação (scheduled/sent/error) e link externo."""
    q = ("query { post(input: { id: %s }) { id status channelService dueAt sentAt externalLink "
         "error { message } } }" % json.dumps(post_id))
    return _gql(q).get("post") or {}


def delete_post(post_id: str) -> bool:
    """Remove post da fila/rascunhos do Buffer."""
    data = _gql("mutation { deletePost(input: { id: %s }) { __typename } }" % json.dumps(post_id))
    log.info(f"Buffer deletePost {post_id}: {data.get('deletePost')}")
    return bool(data.get("deletePost"))


def _format_instagram_caption(text: str) -> str:
    """Formata legenda enxuta para Instagram Reels (primeiras 2 linhas fortes, CTA de salvamento e <= 5 hashtags)."""
    raw = (text or "").strip()
    if not raw:
        return ""

    disclosure_line = ""
    if "conteúdo gerado com auxílio de ia" in raw.lower():
        disclosure_line = "🤖 Conteúdo gerado com auxílio de IA. #IA"
        raw = re.sub(r"🤖\s*Conteúdo gerado com auxílio de IA\.\s*#IA", "", raw, flags=re.IGNORECASE).strip()

    raw_tags = re.findall(r"#\w+", raw)
    core_tags: list[str] = []
    seen_low: set[str] = {"#ia"}
    for tag in raw_tags:
        low = tag.lower()
        if low not in seen_low:
            seen_low.add(low)
            core_tags.append(tag)
        if len(core_tags) >= 5:
            break

    body_no_tags = re.sub(r"#\w+", "", raw).strip()
    paragraphs = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", body_no_tags) if p.strip()]
    selected: list[str] = []
    total_chars = 0
    for p in paragraphs[:2]:
        if total_chars + len(p) > 550:
            avail = max(80, 550 - total_chars)
            trimmed = p[:avail].rsplit(" ", 1)[0].rstrip(".,;:") + "..."
            selected.append(trimmed)
            break
        selected.append(p)
        total_chars += len(p)

    cta = "🔖 Salve este Reel para rezar quando precisar e siga nosso perfil para receber a Palavra todos os dias."
    parts = ["\n\n".join(selected)] if selected else []
    parts.append(cta)
    if core_tags:
        parts.append(" ".join(core_tags))
    if disclosure_line:
        parts.append(disclosure_line)
    return "\n\n".join(p for p in parts if p).strip()


def _publish_via_gateway(
    post_data: dict[str, Any],
    media: Path | None,
    text: str,
    is_video: bool,
    mode: str | None = None,
    draft: bool | None = None,
    due_at: str | None = None,
    carousel_slides: list[Path] | None = None,
    services: str | None = None,
    title: str | None = None,
    niche: str | None = None,
) -> bool | None:
    gateway_url = os.getenv("BUFFER_GATEWAY_URL", "http://localhost:8090").strip().rstrip("/")
    if not gateway_url:
        return None

    gateway_api_key = os.getenv("BUFFER_GATEWAY_API_KEY", "gateway_secret_token_123").strip()
    eff_niche = (niche or post_data.get("channel_niche") or "catholic").lower()
    if eff_niche == "gospel":
        profile = os.getenv("BUFFER_GATEWAY_PROFILE_GOSPEL", "palavraegraca-tv").strip()
    else:
        profile = os.getenv("BUFFER_GATEWAY_PROFILE", "bible-reels").strip()
    eff_mode = mode or os.getenv("BUFFER_MODE", "shareNow").strip()
    eff_draft = draft if draft is not None else os.getenv("BUFFER_DRAFT", "false").strip().lower() in ("1", "true", "yes")

    is_carousel = bool(carousel_slides and len(carousel_slides) > 1)
    log.info(f"Tentando envio via Buffer Gateway ({gateway_url}) para perfil '{profile}' (serviços={services or 'todos'}, carrossel={is_carousel})...")
    headers = {"X-API-Key": gateway_api_key} if gateway_api_key else {}

    try:
        eff_title = title if title is not None else (post_data.get("hook_title") or post_data.get("reference", ""))
        data = {
            "profile": profile,
            "text": text,
            "mode": eff_mode,
            "draft": "true" if eff_draft else "false",
        }
        if services:
            data["services"] = services
        if due_at:
            data["due_at"] = due_at
            data["scheduled_at"] = due_at
        if eff_title:
            data["title"] = eff_title

        if is_carousel and carousel_slides:
            # Upload múltiplo no endpoint /api/v1/publish-carousel
            opened_files = []
            try:
                files_payload = []
                for s in carousel_slides:
                    f = open(s, "rb")
                    opened_files.append(f)
                    mime = "image/png" if s.suffix.lower() == ".png" else "image/jpeg"
                    files_payload.append(("files", (s.name, f, mime)))

                resp = requests.post(f"{gateway_url}/api/v1/publish-carousel", files=files_payload, data=data, headers=headers, timeout=180)
            finally:
                for f in opened_files:
                    f.close()
        elif media:
            with open(media, "rb") as f:
                files = {"file": (media.name, f, "video/mp4" if is_video else "image/jpeg")}
                resp = requests.post(f"{gateway_url}/api/v1/publish-file", files=files, data=data, headers=headers, timeout=120)
        else:
            return None

        if resp.status_code == 200:
            res_json = resp.json()
            if res_json.get("success"):
                log.info(f"[OK] Buffer Gateway: post publicado com sucesso no perfil '{profile}'! Canais: {res_json.get('channels_dispatched')}")
                return True
            else:
                log.warning(f"Buffer Gateway falhou: {res_json.get('message')}. Tentando fallback direto...")
        else:
            log.warning(f"Buffer Gateway HTTP {resp.status_code}: {resp.text[:200]}. Tentando fallback direto...")
    except Exception as exc:
        log.warning(f"Falha ao conectar no Buffer Gateway ({exc}). Tentando fallback direto...")
    return None


def _resolve_saint_target_date(ref: str) -> "date":
    """Resolve a data do Santo a partir da referência (ex: 'Santa Teresa (15/10)') ou assume amanhã se for noite."""
    import re
    from datetime import date, timedelta, datetime
    m = re.search(r"\((\d{1,2})/(\d{1,2})\)", ref)
    if m:
        try:
            return date(date.today().year, int(m.group(2)), int(m.group(1)))
        except Exception:
            pass
    if datetime.now().hour >= 18:
        return date.today() + timedelta(days=1)
    return date.today()


def publish_via_buffer(
    post_data: dict[str, Any],
    mode: str | None = None,
    draft: bool | None = None,
    due_at: str | None = None,
    target_service: str | None = None,
    prefer_carousel: bool = False,
    channel_niche: str | None = None,
) -> bool:
    """Roteia inteligentemente mídias para cada canal no Buffer:
    - Instagram: SEMPRE Vídeo Reel vertical prioritário com áudio/legenda (para Santo do Dia e Versículos).
    - TikTok & YouTube: envia exclusivamente vídeo vertical MP4.
    - Santo do Dia desacoplado: YouTube/TikTok às 20:30 da véspera, Instagram Reel agendado para 06:00 da manhã do dia.
    """
    _load_env()
    from src.publisher.webhook import resolve_public_media_url
    from src.media_gen.media_policy import prefers_carousel

    if not post_data.get("reference") and post_data.get("verse_id"):
        try:
            from config.settings import DB_PATH
            import sqlite3
            with sqlite3.connect(str(DB_PATH)) as c:
                r = c.execute("SELECT reference, source FROM verses WHERE id = ?", (post_data["verse_id"],)).fetchone()
                if r:
                    post_data["reference"] = r[0]
                    post_data["verse_source"] = r[1]
        except Exception:
            pass

    explicit_carousel = bool(prefer_carousel or post_data.get("prefer_carousel"))
    prefer_carousel = explicit_carousel

    # 1. Identifica todas as mídias disponíveis para o post
    video_path: Path | None = None
    carousel_slides: list[Path] = []
    single_image_path: Path | None = None

    v_cand = post_data.get("video_path")
    if v_cand:
        p_v = Path(v_cand)
        for opt in (p_v, OUTPUT_VIDEOS / p_v.name):
            if opt.is_file():
                video_path = opt
                break

    img_cand = post_data.get("image_path")
    if img_cand:
        p_img = Path(img_cand)
        for opt in (p_img, OUTPUT_IMAGES / p_img.name):
            if opt.is_file():
                # Detecta pasta do carrossel quer seja direto ou subpasta (ex: scenes/)
                c_dir = None
                if "carousel_" in opt.parent.name.lower():
                    c_dir = opt.parent
                elif "carousel_" in opt.parent.parent.name.lower():
                    c_dir = opt.parent.parent

                if c_dir:
                    carousel_slides = sorted([s for s in c_dir.iterdir() if s.is_file() and s.name.startswith("slide_") and s.suffix.lower() in ('.png', '.jpg', '.jpeg')])
                    if not carousel_slides:
                        carousel_slides = sorted([s for s in c_dir.iterdir() if s.is_file() and s.suffix.lower() in ('.png', '.jpg', '.jpeg') and not s.name.startswith(('tts_', 'temp_'))])
                else:
                    single_image_path = opt
                break

    if not video_path and not carousel_slides and not single_image_path:
        log.error(f"Post #{post_data.get('id')}: nenhuma mídia encontrada para enviar ao Buffer.")
        return False

    raw_caption = post_data.get("caption") or ""
    if raw_caption:
        text = raw_caption.strip()
    else:
        tags = post_data.get("hashtags", "")
        if isinstance(tags, list):
            tags = " ".join([f"#{t.lstrip('#')}" for t in tags])
        text = f"{post_data.get('formatted_text', '')}\n\n{tags}".strip()
    text = append_ai_disclosure(text)
    yt_title = _youtube_title(
        text,
        hook_title=str(post_data.get("hook_title") or ""),
        reference=str(post_data.get("reference") or ""),
    )
    yt_desc = _format_youtube_description(
        text,
        hook_title=str(post_data.get("hook_title") or ""),
        reference=str(post_data.get("reference") or ""),
    )

    # 1.1 Tenta enviar prioritariamente via Buffer Gateway (vídeos, imagens ou carrosséis multi-imagens)
    sent_via_gw: set[str] = set()
    niche = (channel_niche or post_data.get("channel_niche") or "catholic").lower()
    if os.getenv("BUFFER_GATEWAY_URL"):
        is_carousel_job = bool((prefer_carousel and len(carousel_slides) > 1) or (not video_path and len(carousel_slides) > 1))
        media_for_gw = None if is_carousel_job else (video_path or single_image_path)
        if media_for_gw or (is_carousel_job and carousel_slides):
            req_services = (
                [t.strip().lower() for t in target_service.split(",") if t.strip()]
                if isinstance(target_service, str) and target_service.strip()
                else [str(t).lower() for t in target_service] if target_service
                else ["tiktok", "youtube", "instagram"]
            )
            direct_other = [s for s in req_services if s not in ("instagram", "youtube")]
            if direct_other:
                gw_main = _publish_via_gateway(
                    post_data=post_data,
                    media=media_for_gw,
                    text=text,
                    is_video=bool(video_path),
                    mode=mode,
                    draft=draft,
                    due_at=due_at,
                    carousel_slides=carousel_slides if is_carousel_job else None,
                    services=",".join(direct_other),
                    niche=niche,
                )
                if gw_main is True:
                    sent_via_gw.update(direct_other)
            if "youtube" in req_services:
                gw_yt = _publish_via_gateway(
                    post_data=post_data,
                    media=media_for_gw,
                    text=yt_desc,
                    is_video=bool(video_path),
                    mode=mode,
                    draft=draft,
                    due_at=due_at,
                    carousel_slides=carousel_slides if is_carousel_job else None,
                    services="youtube",
                    title=yt_title,
                    niche=niche,
                )
                if gw_yt is True:
                    sent_via_gw.add("youtube")
            if "instagram" in req_services:
                gw_ig = _publish_via_gateway(
                    post_data=post_data,
                    media=media_for_gw,
                    text=_format_instagram_caption(text),
                    is_video=bool(video_path),
                    mode=mode,
                    draft=draft,
                    due_at=due_at,
                    carousel_slides=carousel_slides if is_carousel_job else None,
                    services="instagram",
                    niche=niche,
                )
                if gw_ig is True:
                    sent_via_gw.add("instagram")
            if all(s in sent_via_gw for s in req_services):
                return True
            log.warning("Envio via Buffer Gateway não concluiu todos os canais. Usando fallback direto para os pendentes...")

    try:
        channel_ids = _resolve_channel_ids(niche=niche)
        services = {c["id"]: str(c.get("service", "")).lower() for c in list_channels()}
    except Exception as exc:
        log.error(f"Erro ao consultar canais do Buffer: {exc}")
        return bool(sent_via_gw)

    # Cache de URLs públicas do Cloudinary para evitar re-uploads desnecessários
    uploaded_urls_cache: dict[str, str] = {}
    def _get_url(file_path: Path) -> str | None:
        k = str(file_path)
        if k not in uploaded_urls_cache:
            u = resolve_public_media_url(file_path)
            if u:
                uploaded_urls_cache[k] = u
        return uploaded_urls_cache.get(k)

    # Identifica tipo de conteúdo: Santo do Dia vs Versículos/Mensagens
    ref_lower = (post_data.get("reference") or "").lower()
    is_saint = (
        post_data.get("verse_source") == "saint"
        or any(k in ref_lower for k in ("santo", "santa", "são", "sao", "senhora", "nossa senhora"))
        or "carousel_" in str(post_data.get("image_path") or "").lower()
    )

    any_ok = bool(sent_via_gw)
    for ch_id in channel_ids:
        service = services.get(ch_id, "")
        if service in sent_via_gw:
            continue
        if target_service:
            targets = [t.strip().lower() for t in target_service.split(",")] if isinstance(target_service, str) else [str(t).lower() for t in target_service]
            if service not in targets:
                continue

        # Roteamento Inteligente por Plataforma e Tipo de Conteúdo:
        # - Instagram: SEMPRE Vídeo Reel 9:16 vertical (para Santo do Dia e Versículos)
        # - TikTok e YouTube Shorts: SEMPRE Vídeo MP4 vertical 9:16
        if service == "instagram":
            # Se prefer_carousel for True ou solicitado pelo agendador, prioriza envio das lâminas 4:5
            if (prefer_carousel or post_data.get("prefer_carousel")) and carousel_slides:
                slide_urls = [_get_url(s) for s in carousel_slides]
                slide_urls = [u for u in slide_urls if u]
                if not slide_urls: continue
                log.info(f"Buffer (instagram): enviando Carrossel 4:5 ({len(slide_urls)} lâminas no feed)...")
                target_urls = slide_urls
                is_vid = False
            elif video_path:
                v_url = _get_url(video_path)
                if not v_url: continue
                log.info(f"Buffer (instagram): enviando Vídeo Reel ({'Santo do Dia' if is_saint else 'Versículo'})...")
                target_urls = [v_url]
                is_vid = True
            elif carousel_slides:
                slide_urls = [_get_url(s) for s in carousel_slides]
                slide_urls = [u for u in slide_urls if u]
                if not slide_urls: continue
                log.info(f"Buffer (instagram): Vídeo indisponível, fallback para Carrossel ({len(slide_urls)} slides)...")
                target_urls = slide_urls
                is_vid = False
            elif single_image_path:
                i_url = _get_url(single_image_path)
                if not i_url: continue
                target_urls = [i_url]
                is_vid = False
            else:
                continue

        elif service == "youtube":
            # YouTube Shorts aceita apenas vídeo vertical MP4
            if prefer_carousel or post_data.get("prefer_carousel"):
                log.info(f"Buffer (youtube): ignorando canal para post carrossel (Shorts só aceita vídeo).")
                continue

            if video_path:
                v_url = _get_url(video_path)
                if not v_url:
                    log.warning(f"Buffer (youtube): falha ao gerar URL pública do vídeo MP4.")
                    continue
                log.info(f"Buffer (youtube): enviando Vídeo vertical MP4...")
                target_urls = [v_url]
                is_vid = True
            else:
                log.warning(f"Buffer (youtube): vídeo MP4 não encontrado para o Post #{post_data.get('id')}.")
                continue

        elif service == "tiktok":
            # Suporte oficial a Photo Mode no TikTok quando for job de carrossel
            if (prefer_carousel or post_data.get("prefer_carousel")) and carousel_slides:
                # Prioriza lâminas verticais 9:16 de tela cheia (scenes/), com fallback para 4:5
                scenes_dir = carousel_slides[0].parent / "scenes"
                v_slides = sorted([s for s in scenes_dir.iterdir() if s.is_file() and s.name.startswith("scene_") and s.suffix.lower() in ('.png', '.jpg', '.jpeg')]) if scenes_dir.is_dir() else []
                slides_to_use = v_slides if v_slides else carousel_slides
                slide_urls = [_get_url(s) for s in slides_to_use]
                slide_urls = [u for u in slide_urls if u]
                if slide_urls:
                    target_urls = slide_urls
                    is_vid = False
                    log.info(f"Buffer (tiktok): enviando Carrossel Photo Mode ({len(slide_urls)} lâminas verticais 9:16)...")
                else:
                    log.warning("Buffer (tiktok): falha ao obter URLs públicas das lâminas para Photo Mode.")
                    continue
            elif video_path:
                v_url = _get_url(video_path)
                if not v_url:
                    log.warning(f"Buffer (tiktok): falha ao gerar URL pública do vídeo MP4.")
                    continue
                log.info(f"Buffer (tiktok): enviando Vídeo vertical MP4...")
                target_urls = [v_url]
                is_vid = True
            elif carousel_slides:
                slide_urls = [_get_url(s) for s in carousel_slides]
                slide_urls = [u for u in slide_urls if u]
                target_urls = slide_urls
                is_vid = False
                log.info(f"Buffer (tiktok): vídeo indisponível, fallback para Photo Mode ({len(slide_urls)} lâminas)...")
            else:
                log.warning(f"Buffer (tiktok): nenhuma mídia válida para envio.")
                continue
        else:
            if video_path:
                v_url = _get_url(video_path)
                if not v_url: continue
                target_urls = [v_url]
                is_vid = True
            elif carousel_slides or single_image_path:
                first_img = carousel_slides[0] if carousel_slides else single_image_path
                i_url = _get_url(first_img)
                if not i_url: continue
                target_urls = [i_url]
                is_vid = False
            else:
                continue

        # Horário Desacoplado:
        # YouTube e TikTok saem às 20:30 da véspera (imediato)
        # Instagram Reel sai às 06:00 da manhã do próprio dia do Santo
        ch_due_at = due_at
        if is_saint and is_vid and not due_at:
            if service == "instagram":
                target_d = _resolve_saint_target_date(post_data.get("reference") or "")
                try:
                    from datetime import datetime, time, timezone, timedelta
                    tz_br = timezone(timedelta(hours=-3))
                    now_br = datetime.now(tz_br)
                    target_dt = datetime.combine(target_d, time(6, 0), tzinfo=tz_br)
                    if target_dt > now_br:
                        ch_due_at = target_dt.isoformat()
                        log.info(f"Buffer (instagram): Santo do Dia agendado para {ch_due_at} (06:00 da manhã do dia {target_d.strftime('%d/%m')})")
                    else:
                        log.info(f"Buffer (instagram): Horário das 06:00 de {target_d.strftime('%d/%m')} já passou; enviando imediatamente.")
                        ch_due_at = None
                except Exception as e_date:
                    log.warning(f"Erro ao calcular due_at do Instagram para o Santo: {e_date}")
            elif service in ("tiktok", "youtube"):
                ch_due_at = None

        try:
            ch_text = (
                _format_instagram_caption(text)
                if service == "instagram"
                else yt_desc
                if service == "youtube"
                else text
            )
            ch_title = yt_title if service == "youtube" else None
            data = _gql(_build_create_post(ch_id, service, ch_text, target_urls, is_vid, mode, draft, due_at=ch_due_at, title=ch_title))
            result = data.get("createPost") or {}
            if result.get("post"):
                kind = "Carrossel" if not is_vid and len(target_urls) > 1 else "Vídeo" if is_vid else "Imagem"
                log.info(f"Buffer ({service or ch_id}): post ({kind}) criado id={result['post']['id']} dueAt={result['post'].get('dueAt')}")
                any_ok = True
            else:
                log.error(f"Buffer ({service or ch_id}) recusou: {result.get('message') or result}")
        except Exception as exc:
            log.error(f"Buffer ({service or ch_id}) falhou: {exc}")

    return any_ok


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Buffer API (GraphQL) helper")
    parser.add_argument("--channels", action="store_true", help="Lista canais conectados")
    parser.add_argument("--post-id", type=int, help="Publica post do banco local")
    parser.add_argument("--now", action="store_true", help="Publica imediatamente (shareNow)")
    parser.add_argument("--draft", action="store_true", help="Salva apenas como rascunho")
    parser.add_argument("--delete", metavar="BUFFER_POST_ID", help="Remove post do Buffer")
    parser.add_argument("--status", metavar="BUFFER_POST_ID", help="Mostra status de publicação")
    parser.add_argument("--service", help="Filtra serviço de destino (ex: instagram, tiktok, youtube)")
    args = parser.parse_args()
    _load_env()

    if args.status:
        print(json.dumps(get_post_status(args.status), indent=2, ensure_ascii=False))
    elif args.channels:
        for ch in list_channels():
            print(f"{ch['service']:<12} {ch['id']}  {ch.get('displayName') or ch.get('name')}  paused={ch.get('isQueuePaused')}")
    elif args.delete:
        print("OK" if delete_post(args.delete) else "FALHOU")
    elif args.post_id:
        from config.settings import DB_PATH
        from src.processor.db_manager import DBManager
        db = DBManager(DB_PATH)
        try:
            row = db.conn.execute("SELECT * FROM posts WHERE id = ?", (args.post_id,)).fetchone()
            if not row:
                print("Post não encontrado.")
            else:
                ok = publish_via_buffer(
                    dict(row),
                    mode="shareNow" if args.now else None,
                    draft=True if args.draft else None,
                    target_service=args.service,
                )
                print("OK" if ok else "FALHOU (ver logs)")
        finally:
            db.close()
    else:
        parser.print_help()
