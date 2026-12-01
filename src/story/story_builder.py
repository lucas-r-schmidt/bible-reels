"""
src/story/story_builder.py
--------------------------
Orquestra a renderização completa de histórias bíblicas animadas e reconstruções
históricas em vídeo vertical 9:16 (1080x1920):
  roteiro -> imagens por cena -> narração por cena + legendas ASS Karaoke
  -> movimento Ken Burns + xfade + partículas sutis + HUD com transparência IA -> MP4.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import re
import subprocess
from typing import Any

from PIL import Image, ImageDraw
import textwrap

from config.settings import ALLOW_PAID_VIDEO_API, CANVAS_HEIGHT, CANVAS_WIDTH, FONTS_PATH, GEMINI_API_KEY, GEMINI_KIDS_API_KEY, STORY_JESUS_POLICY
from src.media_gen.image_builder import _get_font
from src.media_gen.scene_animator import CAMERA_MOTIONS, animate_image_gemini_omni, animate_image_hf_i2v, get_or_create_particles_overlay
from src.media_gen.tts import (
    _generate_narration_segment,
    _get_audio_duration_seconds,
    format_ass_time,
    select_voice_profile,
    split_sentence_into_subtitles,
)
from src.media_gen.video_builder import _build_audio_ducking_filter, select_audio_track
from src.processor.ai_formatter import append_ai_disclosure
from src.story.places import get_place, infer_place_for_passage
from src.story.scene_renderer import build_contact_sheet, build_scene_prompt, render_scene_image
from src.story.script_writer import StoryScene, StoryScript
from src.utils.logger import get_logger

log = get_logger(__name__)


def build_story_ass_subtitles(
    sentences: list[tuple[float, float, str]],
    output_path: Path,
    is_kids: bool = False,
) -> Path:
    """
    Gera legendas ASS Karaoke posicionadas no terço inferior seguro (Alignment=2, MarginV=480)
    para manter a arte central desimpedida e não colidir com o rodapé nem UI de Reels/TikTok.
    """
    font_size = 54 if is_kids else 48
    max_words = 5 if is_kids else 7
    max_chars = 28 if is_kids else 38
    margin_v = 540 if is_kids else 480
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: StoryKaraoke,Montserrat,{font_size},&H002FD4FF,&H00FFFFFF,&H00080C14,&H80000000,-1,0,0,0,100,100,0,0,1,3.5,1.5,2,85,85,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: list[str] = []
    for s_start, s_dur, text in sentences:
        clean_s = (text or "").strip()
        if not clean_s:
            continue
        chunks = split_sentence_into_subtitles(clean_s, max_words=max_words, max_chars=max_chars)
        if not chunks:
            continue

        words = clean_s.split()
        total_sentence_chars = max(1, sum(len(w) for w in words))
        c_start = s_start

        for chunk in chunks:
            chunk_chars = sum(len(w) for w in chunk)
            c_dur = max(0.25, s_dur * (chunk_chars / total_sentence_chars))
            c_end = c_start + c_dur

            total_cs = max(10, int(round(c_dur * 100)))
            w_cs_list: list[int] = []
            for w in chunk:
                w_cs = max(10, int(round((len(w) / max(1, chunk_chars)) * total_cs)))
                w_cs_list.append(w_cs)
            diff = total_cs - sum(w_cs_list)
            if w_cs_list:
                w_cs_list[-1] = max(10, w_cs_list[-1] + diff)

            k_text = " ".join(f"{{\\k{cs}}}{w}" for w, cs in zip(chunk, w_cs_list))
            events.append(
                f"Dialogue: 0,{format_ass_time(c_start)},{format_ass_time(c_end)},StoryKaraoke,,0,0,0,,{k_text}"
            )
            c_start = c_end

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return output_path


def _escape_ffmpeg_filter_path(path: Path) -> str:
    p = Path(path).resolve()
    try:
        return p.relative_to(Path.cwd().resolve()).as_posix()
    except Exception:
        return str(p).replace("\\", "/").replace(":", r"\:")


def _format_ffmpeg_subtitles_filter(subtitles_file: Path | None) -> str:
    if not subtitles_file or not Path(subtitles_file).is_file():
        return ""
    sub_arg = _escape_ffmpeg_filter_path(Path(subtitles_file))
    fonts_arg = _escape_ffmpeg_filter_path(FONTS_PATH) if FONTS_PATH.is_dir() else "data/fonts"
    return f"subtitles='{sub_arg}':fontsdir='{fonts_arg}'"


def _concat_audio_segments_ffmpeg(
    segments_with_pauses: list[tuple[Path, float]],
    output_mp3: Path,
) -> bool:
    if not segments_with_pauses:
        return False

    inputs: list[str] = []
    filter_parts: list[str] = []
    concat_nodes: list[str] = []

    for idx, (seg_path, pause_sec) in enumerate(segments_with_pauses):
        inputs.extend(["-i", str(seg_path)])
        norm_lbl = f"[seg{idx}]"
        filter_parts.append(f"[{idx}:a]aformat=sample_rates=24000:channel_layouts=mono{norm_lbl};")
        concat_nodes.append(norm_lbl)
        if pause_sec > 0.05:
            sil_lbl = f"[sil{idx}]"
            filter_parts.append(f"aevalsrc=0:d={pause_sec:.3f}:s=24000:c=mono{sil_lbl};")
            concat_nodes.append(sil_lbl)

    filter_str = "".join(filter_parts) + f"{''.join(concat_nodes)}concat=n={len(concat_nodes)}:v=0:a=1[aout]"
    cmd = [
        "ffmpeg", "-y",
        *inputs,
        "-filter_complex", filter_str,
        "-map", "[aout]",
        "-c:a", "libmp3lame", "-b:a", "192k",
        str(output_mp3),
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    return res.returncode == 0 and output_mp3.is_file() and output_mp3.stat().st_size > 500


def _generate_story_narration_per_scene(
    scenes: list[StoryScene],
    work_dir: Path,
    voice: str = "pt-BR-AntonioNeural",
    rate: str = "-3%",
    pitch: str = "-1Hz",
    inter_scene_pause: float = 0.45,
    is_kids: bool = False,
) -> tuple[Path, Path, list[float]]:
    """Gera áudio TTS cena a cena garantindo sincronia exata entre voz, legendas e corte de imagem."""
    work_dir.mkdir(parents=True, exist_ok=True)
    temp_segments: list[tuple[Path, float]] = []
    all_sentences: list[tuple[float, float, str]] = []
    scene_durations: list[float] = []
    t_cursor = 0.0

    try:
        for idx, scene in enumerate(scenes):
            seg_path = work_dir / f"seg_{idx + 1:02d}.mp3"
            res_path, seg_sents = _generate_narration_segment(
                scene.narration, seg_path, voice=voice, rate=rate, pitch=pitch
            )
            if not res_path or not seg_path.is_file():
                raise RuntimeError(f"Falha ao gerar áudio da cena {idx + 1}.")

            seg_dur = _get_audio_duration_seconds(seg_path)
            if seg_dur <= 0:
                seg_dur = max(2.0, len(scene.narration.split()) / 2.3)

            if seg_sents:
                for s_start, s_dur, s_txt in seg_sents:
                    all_sentences.append((t_cursor + s_start, max(0.2, s_dur), s_txt))
            else:
                all_sentences.append((t_cursor, seg_dur, scene.narration))

            pause_after = 1.0 if idx == len(scenes) - 1 else inter_scene_pause
            temp_segments.append((seg_path, pause_after))
            total_scene_dur = round(seg_dur + pause_after, 3)
            scene_durations.append(total_scene_dur)
            t_cursor += total_scene_dur

        master_mp3 = work_dir / "narration_master.mp3"
        if not _concat_audio_segments_ffmpeg(temp_segments, master_mp3):
            raise RuntimeError("Falha ao concatenar narração das cenas via FFmpeg.")

        ass_path = work_dir / "story_subtitles.ass"
        build_story_ass_subtitles(all_sentences, ass_path, is_kids=is_kids)
        return master_mp3, ass_path, scene_durations
    finally:
        for seg_p, _ in temp_segments:
            try:
                seg_p.unlink(missing_ok=True)
            except Exception:
                pass


def _generate_story_hud_overlays(
    title: str,
    reference: str,
    mode: str,
    disclosure_label: str = "",
    output_dir: Path | None = None,
    channel_niche: str | None = None,
    watermark_text: str | None = None,
    kids_format: str | None = None,
) -> tuple[Path, Path]:
    """Cria camadas RGBA transparentes de abertura e rodapé limpo (aviso de IA fica na legenda do post)."""
    if output_dir is None:
        raise ValueError("output_dir é obrigatório.")
    width, height = CANVAS_WIDTH, CANVAS_HEIGHT
    output_dir.mkdir(parents=True, exist_ok=True)

    # 1. HUD de Abertura (topo)
    intro = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    idraw = ImageDraw.Draw(intro)
    top_fade_h = 480
    for y in range(top_fade_h):
        alpha = int(150 * ((1.0 - y / float(top_fade_h)) ** 1.35))
        if alpha > 0:
            idraw.line([(0, y), (width, y)], fill=(8, 12, 22, alpha))

    niche_norm = (channel_niche or "").strip().lower()
    fmt_norm = (kids_format or "pov_animal").strip().lower()
    if niche_norm == "kids":
        if fmt_norm == "calm_sleep":
            badge_text = "HORA DE DORMIR • KIDS"
        elif fmt_norm == "quiz_mystery":
            badge_text = "DESAFIO BÍBLICO KIDS"
        else:
            badge_text = "BICHINHOS DA ARCA"
    else:
        badge_text = "COMO ERA NA BÍBLIA" if mode == "place" else "HISTÓRIA BÍBLICA"
    badge_text = re.sub(r"[^\w\sÁÉÍÓÚÂÊÔÃÕÇáéíóúâêôãõç•\-]", "", badge_text).strip()
    f_badge = _get_font(size=25, bold=True)
    bbox = f_badge.getbbox(badge_text)
    bw, bh = bbox[2] - bbox[0], bbox[3] - bbox[1]
    pill_y = 165
    idraw.rounded_rectangle(
        [(width - bw) // 2 - 26, pill_y - 12, (width + bw) // 2 + 26, pill_y + bh + 12],
        radius=18,
        fill=(14, 20, 32, 220),
        outline=(212, 175, 55, 235),
        width=2,
    )
    idraw.text((width // 2, pill_y + bh // 2), badge_text, font=f_badge, fill=(255, 215, 75, 255), anchor="mm")

    lines = textwrap.wrap(title.strip().upper(), width=24)[:3]
    font_size = 36 if len(lines) >= 3 else 40
    line_step = 44 if len(lines) >= 3 else 48
    f_title = _get_font(size=font_size, bold=True)
    ty = 260
    for ln in lines:
        idraw.text((width // 2 + 2, ty + 2), ln, font=f_title, fill=(0, 0, 0, 230), anchor="mm")
        idraw.text((width // 2, ty), ln, font=f_title, fill=(255, 255, 255, 255), anchor="mm")
        ty += line_step

    hud_intro_path = output_dir / "story_hud_intro.png"
    intro.save(hud_intro_path, format="PNG")

    # 2. HUD Persistente Inferior (mantém zona de segurança acima dos controles de Reels/TikTok)
    footer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    fdraw = ImageDraw.Draw(footer)
    bot_start = 1440
    for y in range(bot_start, height):
        ratio = (y - bot_start) / float(height - bot_start)
        alpha = int(175 * (ratio ** 1.15))
        if alpha > 0:
            fdraw.line([(0, y), (width, y)], fill=(6, 10, 18, alpha))

    f_ref = _get_font(size=32, bold=True)
    ref_fmt = f"— {reference.strip()} —"
    fdraw.text((width // 2 + 2, 1522), ref_fmt, font=f_ref, fill=(0, 0, 0, 225), anchor="mm")
    fdraw.text((width // 2, 1520), ref_fmt, font=f_ref, fill=(242, 212, 130, 255), anchor="mm")

    from src.media_gen.image_builder import resolve_watermark_text
    f_wm = _get_font(size=23, bold=False)
    wm_fmt = resolve_watermark_text(channel_niche, watermark_text)
    fdraw.text((width // 2 + 1, 1576), wm_fmt, font=f_wm, fill=(0, 0, 0, 210), anchor="mm")
    fdraw.text((width // 2, 1575), wm_fmt, font=f_wm, fill=(225, 230, 240, 235), anchor="mm")

    hud_footer_path = output_dir / "story_hud_footer.png"
    footer.save(hud_footer_path, format="PNG")
    return hud_intro_path, hud_footer_path


def _has_audio_stream(video_path: Path) -> bool:
    try:
        res = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(video_path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        return res.returncode == 0 and "audio" in (res.stdout or "").lower()
    except Exception:
        return False


def render_story_video_ffmpeg(
    scene_images: list[Path],
    scene_durations: list[float],
    out_file: Path,
    tts_audio: Path,
    subtitles_file: Path | None = None,
    hud_intro: Path | None = None,
    hud_footer: Path | None = None,
    bg_music: Path | None = None,
    particles_overlay: Path | None = None,
    theme: str = "gospel",
    scene_videos: list[Path | None] | None = None,
) -> bool:
    """Renderiza o vídeo animado sincronizando cada corte de cena com sua respectiva narração."""
    n = len(scene_images)
    if n == 0 or n != len(scene_durations):
        return False

    fps = 24
    min_dur = min(max(1.0, float(d)) for d in scene_durations)
    xfade = round(min(0.5, min_dur * 0.25), 3) if n > 1 else 0.0
    total_dur = sum(float(d) for d in scene_durations)

    inputs: list[str] = []
    filters: list[str] = []
    sfx_audio_segments: list[tuple[int, float]] = []

    for i, img_p in enumerate(scene_images):
        seg_dur = float(scene_durations[i]) + (xfade if i < n - 1 else 0.0)
        vid_p = scene_videos[i] if (scene_videos and i < len(scene_videos)) else None
        if vid_p and Path(vid_p).is_file() and Path(vid_p).stat().st_size > 10000:
            inputs.extend(["-stream_loop", "-1", "-t", f"{seg_dur:.3f}", "-i", str(vid_p)])
            filters.append(
                f"[{i}:v]fps={fps},scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
                f"eq=contrast=1.03:brightness=0.01:saturation=1.08,"
                f"trim=duration={seg_dur:.3f},setpts=PTS-STARTPTS,format=yuv420p,settb=AVTB[v{i}]"
            )
            continue

        frames_seg = max(24, int(math.ceil(seg_dur * fps)) + 4)
        motion = CAMERA_MOTIONS[i % len(CAMERA_MOTIONS)]
        p_expr = f"min(on/{frames_seg},1)"

        if motion == "pan_left":
            z_e, x_e, y_e = "1.10", f"(iw-iw/zoom)*(1-{p_expr})", "ih/2-(ih/zoom/2)"
        elif motion == "zoom_out":
            z_e, x_e, y_e = f"1.10-0.10*{p_expr}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
        elif motion == "pan_right":
            z_e, x_e, y_e = "1.10", f"(iw-iw/zoom)*{p_expr}", "ih/2-(ih/zoom/2)"
        elif motion == "tilt_up":
            z_e, x_e, y_e = "1.10", "iw/2-(iw/zoom/2)", f"(ih-ih/zoom)*(0.82-0.64*{p_expr})"
        elif motion == "zoom_in_diag":
            z_e, x_e, y_e = f"1.02+0.09*{p_expr}", f"(iw-iw/zoom)*(0.35+0.30*{p_expr})", f"(ih-ih/zoom)*(0.48-0.18*{p_expr})"
        else:
            z_e, x_e, y_e = f"1.0+0.10*{p_expr}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"

        inputs.extend(["-i", str(img_p)])
        filters.append(
            f"[{i}:v]scale=1620:2880:force_original_aspect_ratio=increase,crop=1620:2880,"
            f"zoompan=z='{z_e}':x='{x_e}':y='{y_e}':d={frames_seg}:s=1080x1920:fps={fps},"
            f"eq=contrast=1.04:brightness=0.01:saturation=1.08,"
            f"trim=duration={seg_dur:.3f},setpts=PTS-STARTPTS,format=yuv420p,settb=AVTB[v{i}]"
        )

    if n == 1:
        filters.append(f"[v0]trim=duration={total_dur:.3f},setpts=PTS-STARTPTS,format=yuv420p[vbase]")
    else:
        xfade_types = ("fade", "dissolve", "smoothleft", "smoothright")
        cur_lbl = "[v0]"
        acc = 0.0
        for k in range(1, n):
            acc += float(scene_durations[k - 1])
            trans = xfade_types[(k - 1) % len(xfade_types)]
            next_lbl = f"[vxf{k}]"
            filters.append(f"{cur_lbl}[v{k}]xfade=transition={trans}:duration={xfade:.3f}:offset={acc:.3f}{next_lbl}")
            cur_lbl = next_lbl
        filters.append(f"{cur_lbl}trim=duration={total_dur:.3f},setpts=PTS-STARTPTS,format=yuv420p[vbase]")

    v_cur = "[vbase]"
    next_idx = n

    if particles_overlay and Path(particles_overlay).is_file():
        vfx_idx = next_idx
        next_idx += 1
        inputs.extend(["-stream_loop", "-1", "-t", f"{total_dur:.3f}", "-i", str(particles_overlay)])
        filters.append(
            f"[{vfx_idx}:v]fps={fps},scale=1080:1920,trim=duration={total_dur:.3f},setpts=PTS-STARTPTS,format=yuv420p[vfx]"
        )
        filters.append(f"{v_cur}[vfx]blend=all_mode=screen:all_opacity=0.22:shortest=1[vvfx]")
        v_cur = "[vvfx]"

    if hud_intro and Path(hud_intro).is_file():
        hi_idx = next_idx
        next_idx += 1
        fade_st = 4.6 if total_dur > 6.5 else max(1.0, total_dur * 0.45)
        hud_len = min(total_dur, fade_st + 0.9)
        inputs.extend(["-loop", "1", "-t", f"{hud_len:.2f}", "-i", str(hud_intro)])
        filters.append(
            f"[{hi_idx}:v]format=rgba,fade=t=out:st={fade_st:.2f}:d=0.8:alpha=1[hudin];"
            f"{v_cur}[hudin]overlay=0:0:eof_action=pass[vhud1]"
        )
        v_cur = "[vhud1]"

    if hud_footer and Path(hud_footer).is_file():
        hf_idx = next_idx
        next_idx += 1
        inputs.extend(["-loop", "1", "-t", f"{total_dur:.3f}", "-i", str(hud_footer)])
        filters.append(f"[{hf_idx}:v]format=rgba[hudft];{v_cur}[hudft]overlay=0:0:shortest=1[vhud2]")
        v_cur = "[vhud2]"

    sub_filter = _format_ffmpeg_subtitles_filter(subtitles_file)
    if sub_filter:
        filters.append(f"{v_cur}{sub_filter}[vout]")
        map_video = "[vout]"
    else:
        map_video = v_cur

    tts_idx = next_idx
    next_idx += 1
    inputs.extend(["-i", str(tts_audio)])

    if bg_music and Path(bg_music).is_file():
        bg_idx = next_idx
        next_idx += 1
        inputs.extend(["-i", str(bg_music)])
        fade_start = max(1.0, total_dur - 2.0)
        filters.append(_build_audio_ducking_filter(vocal_idx=tts_idx, bg_idx=bg_idx, fade_start=fade_start, theme=theme))
        a_cur = "[aout]"
    else:
        filters.append(f"[{tts_idx}:a]volume=1.0,loudnorm=I=-14:TP=-1.5:LRA=11[aout]")
        a_cur = "[aout]"

    if sfx_audio_segments:
        sfx_labels: list[str] = []
        t_offset = 0.0
        for idx_pos in range(n):
            dur_s = float(scene_durations[idx_pos])
            match = [seg for seg in sfx_audio_segments if seg[0] == idx_pos]
            if match:
                delay_ms = int(round(t_offset * 1000))
                lbl = f"[sfx{idx_pos}]"
                filters.append(
                    f"[{idx_pos}:a]atrim=0:{dur_s:.3f},asetpts=PTS-STARTPTS,volume=0.14,"
                    f"adelay={delay_ms}|{delay_ms},aresample=44100,aformat=channel_layouts=stereo{lbl}"
                )
                sfx_labels.append(lbl)
            t_offset += dur_s
        if sfx_labels:
            filters.append(f"{a_cur}aresample=44100,aformat=channel_layouts=stereo[amain]")
            all_mix = "[amain]" + "".join(sfx_labels)
            filters.append(
                f"{all_mix}amix=inputs={1 + len(sfx_labels)}:duration=first:dropout_transition=0:normalize=0[aout_sfx]"
            )
            map_audio = "[aout_sfx]"
        else:
            map_audio = a_cur
    else:
        map_audio = a_cur

    out_file.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y",
        *inputs,
        "-filter_complex", ";".join(filters),
        "-map", map_video,
        "-map", map_audio,
        "-c:v", "libx264", "-preset", "fast", "-crf", "23", "-r", str(fps), "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k",
        "-t", f"{total_dur:.3f}",
        str(out_file),
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if res.returncode == 0 and out_file.is_file() and out_file.stat().st_size > 1000:
        return True
    log.error(f"FFmpeg story render falhou: {res.stderr[-500:]}")
    return False


def build_story_video(
    script: StoryScript,
    output_dir: Path,
    slug: str = "story",
    allow_network_images: bool = True,
    allow_placeholder_fallback: bool = True,
    enable_particles: bool = True,
    jesus_policy: str | None = None,
    cache_dir: Path | None = None,
    channel_niche: str | None = None,
    watermark_text: str | None = None,
    kids_format: str | None = None,
    allow_paid_video_api: bool = False,
) -> dict[str, Any]:
    """Executa geração completa (ilustrações -> contact sheet -> voz/ASS -> vídeo MP4 -> metadata)."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir = out_dir / "_work"
    work_dir.mkdir(parents=True, exist_ok=True)

    scene_images: list[Path] = []
    scene_providers: list[str] = []
    anachronisms_cleaned: list[dict[str, Any]] = []
    scene_prompts: list[str] = []

    eff_policy = jesus_policy or STORY_JESUS_POLICY
    eff_gemini_key = (GEMINI_KIDS_API_KEY or GEMINI_API_KEY) if (channel_niche or "").strip().lower() == "kids" else GEMINI_API_KEY
    for scene in script.scenes:
        place = get_place(scene.location) or infer_place_for_passage(script.reference, scene.narration)
        prompt, removed = build_scene_prompt(
            scene,
            style=script.style,
            place=place,
            jesus_policy=eff_policy,
        )
        scene_prompts.append(prompt)
        if removed:
            anachronisms_cleaned.append({"scene": scene.n, "removed_terms": removed})

        img_path, provider = render_scene_image(
            prompt=prompt,
            cache_key=f"{slug}_{script.reference}_{scene.n}_{script.style}_{eff_policy}",
            cache_dir=cache_dir,
            allow_network=allow_network_images,
            allow_placeholder_fallback=allow_placeholder_fallback,
            mood=scene.mood,
            scene_number=scene.n,
            gemini_api_key=eff_gemini_key,
        )
        scene_images.append(img_path)
        scene_providers.append(provider)

    labels = [f"Cena {s.n} ({s.shot_type})" for s in script.scenes]
    contact_sheet_path = build_contact_sheet(
        scene_images,
        out_dir / f"{slug}_contact_sheet.png",
        labels=labels,
    )

    niche_norm = (channel_niche or "").strip().lower()
    is_kids = niche_norm == "kids"
    fmt_norm = (kids_format or "pov_animal").strip().lower()
    if is_kids:
        v_name, v_rate, v_pitch = select_voice_profile(
            source=fmt_norm,
            narrator_style=fmt_norm,
            channel_niche="kids",
        )
        pause_sec = 0.85 if fmt_norm == "calm_sleep" else 0.45
    else:
        v_name, v_rate, v_pitch = "pt-BR-AntonioNeural", "-3%", "-1Hz"
        pause_sec = 0.45

    tts_mp3, ass_path, scene_durations = _generate_story_narration_per_scene(
        script.scenes,
        work_dir=work_dir,
        voice=v_name,
        rate=v_rate,
        pitch=v_pitch,
        inter_scene_pause=pause_sec,
        is_kids=is_kids,
    )
    hud_intro, hud_footer = _generate_story_hud_overlays(
        title=script.title,
        reference=script.reference,
        mode=script.mode,
        disclosure_label=script.disclosure_label,
        output_dir=work_dir,
        channel_niche=channel_niche,
        watermark_text=watermark_text,
        kids_format=kids_format,
    )

    particles = get_or_create_particles_overlay() if enable_particles else None
    if is_kids:
        audio_theme = "kids_calm" if fmt_norm == "calm_sleep" else "kids_story"
    else:
        audio_theme = "gospel"
    bg_music = select_audio_track(audio_theme)
    video_path = out_dir / f"{slug}.mp4"

    scene_videos: list[Path | None] = []
    if is_kids and allow_network_images:
        quota_exhausted = False
        for idx, (sc, img_p, sc_dur) in enumerate(zip(script.scenes, scene_images, scene_durations)):
            if fmt_norm == "calm_sleep":
                m_prompt = (
                    f"Cute 3D bedtime storybook animation: {sc.visual_en[:180]}. "
                    "Very gentle slow breathing, soft twinkling stars, peaceful calm water and warm lantern glow, no text"
                )
            elif fmt_norm == "quiz_mystery":
                m_prompt = (
                    f"Cute 3D Pixar-style animated scene: {sc.visual_en[:180]}. "
                    "Expressive curious animal gestures, blinking eyes, bright joyful motion, no text"
                )
            else:
                m_prompt = (
                    f"Cute 3D Pixar-style animated scene: {sc.visual_en[:180]}. "
                    "Expressive blinking eyes, soft ear wiggle, happy gestures, smooth child-friendly 3D animation, no text"
                )
            vid_clip = None
            if allow_paid_video_api and ALLOW_PAID_VIDEO_API and eff_gemini_key:
                clip_dur = max(4, min(10, int(math.ceil(sc_dur))))
                vid_clip = animate_image_gemini_omni(
                    image_path=img_p,
                    motion_prompt=m_prompt,
                    duration_seconds=clip_dur,
                    api_key=eff_gemini_key,
                )
            elif not quota_exhausted:
                vid_clip, quota_hit = animate_image_hf_i2v(
                    image_path=img_p,
                    prompt_hint=m_prompt,
                )
                if quota_hit:
                    quota_exhausted = True
            scene_videos.append(vid_clip)

    ok = render_story_video_ffmpeg(
        scene_images=scene_images,
        scene_durations=scene_durations,
        out_file=video_path,
        tts_audio=tts_mp3,
        subtitles_file=ass_path,
        hud_intro=hud_intro,
        hud_footer=hud_footer,
        bg_music=bg_music,
        particles_overlay=particles,
        theme=audio_theme,
        scene_videos=scene_videos or None,
    )
    if not ok:
        raise RuntimeError("Falha ao renderizar vídeo final da história.")

    if is_kids:
        tags_line = "#bichinhosdaarca #historiabiblicainfantil #desenhocristao #bibliaforkids #ebd"
    else:
        tags_line = "#historiabiblica #evangelho #fe #biblia #desenhobiblico"
    raw_caption = (
        f"{script.title} ({script.reference})\n\n"
        f"{script.disclosure_label}.\n"
        f"{tags_line}"
    )
    caption = append_ai_disclosure(raw_caption, enabled=True)

    total_duration = round(sum(scene_durations), 2)
    metadata = {
        "script": script.to_dict(),
        "video_path": str(video_path),
        "contact_sheet_path": str(contact_sheet_path),
        "duration_seconds": total_duration,
        "scene_durations": scene_durations,
        "scene_images": [str(p) for p in scene_images],
        "scene_providers": scene_providers,
        "scene_prompts": scene_prompts,
        "anachronisms_cleaned": anachronisms_cleaned,
        "bg_music": str(bg_music) if bg_music else None,
        "caption": caption,
    }
    metadata_path = out_dir / f"{slug}_metadata.json"
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "video_path": video_path,
        "contact_sheet_path": contact_sheet_path,
        "metadata_path": metadata_path,
        "duration_seconds": total_duration,
        "scene_durations": scene_durations,
        "scene_providers": scene_providers,
        "anachronisms_cleaned": anachronisms_cleaned,
        "caption": caption,
    }
