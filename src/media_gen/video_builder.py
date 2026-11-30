"""
src/media_gen/video_builder.py
------------------------------
Gera vídeo vertical (1080x1920) dinâmico a partir da imagem gerada, com suporte a:
- Efeito Ken Burns (pan/zoom contínuo 1.0x -> 1.10x) para evitar detecção de imagem estática
- Gate de validação de voz neural (Edge-TTS)
- Mixagem inteligente de voz + música ambiente de fundo
- Motor primário de alta performance via FFmpeg CLI e fallback MoviePy
"""
from pathlib import Path
import json
import random
import subprocess
import os
import re

from config.settings import VIDEO_DURATION, OUTPUT_VIDEOS, AUDIO_PATH
from src.media_gen.tts import generate_narration
from src.utils.logger import get_logger

log = get_logger(__name__)

AUDIO_THEME_MAP: dict[str, list[str]] = {
    "saint": [
        "canto_gregoriano.mp3", "cordas_bach_air.mp3", "piano_nocturne.mp3",
        "violoncelo_devocional_bach.mp3"
    ],
    "psalm": [
        "harpa_flauta_sagrada.mp3", "cordas_bach_air.mp3", "violoncelo_devocional_bach.mp3"
    ],
    "prayer": [
        "cordas_bach_air.mp3", "harpa_flauta_sagrada.mp3", "violoncelo_devocional_bach.mp3"
    ],
    "gospel": [
        "orquestral_canon_pachelbel.mp3", "piano_clair_de_lune.mp3", "cordas_bach_air.mp3",
        "piano_nocturne.mp3"
    ],
    "gospel_morning": [
        "orquestral_canon_pachelbel.mp3", "piano_nocturne.mp3", "cordas_bach_air.mp3"
    ],
    "gospel_midday": [
        "piano_nocturne.mp3", "cordas_bach_air.mp3", "orquestral_canon_pachelbel.mp3"
    ],
    "gospel_evening": [
        "piano_clair_de_lune.mp3", "violoncelo_devocional_bach.mp3", "harpa_flauta_sagrada.mp3"
    ],
    "faith": [
        "orquestral_canon_pachelbel.mp3", "piano_clair_de_lune.mp3", "cordas_bach_air.mp3",
        "piano_nocturne.mp3"
    ],
    "castelo_forte": [
        "orquestral_canon_pachelbel.mp3", "violoncelo_devocional_bach.mp3", "cordas_bach_air.mp3"
    ],
    "classic": [
        "cordas_bach_air.mp3", "piano_nocturne.mp3", "violoncelo_devocional_bach.mp3", "harpa_flauta_sagrada.mp3"
    ],
    "novena": [
        "canto_gregoriano.mp3", "cordas_bach_air.mp3", "harpa_flauta_sagrada.mp3"
    ],
}


def detect_theme(text: str = "", path: str = "") -> str:
    """Infere tema litúrgico a partir do texto ou caminho do arquivo."""
    combined = f"{text} {path}".lower()
    if any(k in combined for k in ("santo", "santa", "são ", "sao ", "liturgia_diaria")):
        return "saint"
    if any(k in combined for k in ("novena", "campanha")):
        return "novena"
    if any(k in combined for k in ("cafe com deus", "café com deus", "gospel_morning")):
        return "gospel_morning"
    if any(k in combined for k in ("gospel_evening", "palavra matinal")):
        return "gospel_evening"
    if any(k in combined for k in ("salmo", "psalm")):
        return "psalm"
    if any(k in combined for k in ("evangelho", "gospel")):
        return "gospel"
    if any(k in combined for k in ("oração", "oracao", "prece", "reze", "amém", "amem")):
        return "prayer"
    return "faith"


def select_audio_track(theme: str = "", audio_dir: Path | None = None) -> Path | None:
    """Seleciona trilha sonora licenciada de acordo com o tema litúrgico/devocional."""
    tracks = get_available_audio_tracks(audio_dir=audio_dir)
    if not tracks:
        return None

    t_clean = (theme or "").strip().lower()
    matching_names = AUDIO_THEME_MAP.get(t_clean)
    if matching_names:
        matched_paths = [t for t in tracks if t.name in matching_names]
        if matched_paths:
            return random.choice(matched_paths)

    return random.choice(tracks)


def _load_licensed_audio_filenames(audio_dir: Path) -> set[str]:
    """Lê LICENSES.json e retorna apenas filenames com licença comercial válida."""
    licenses_file = audio_dir / "LICENSES.json"
    if not licenses_file.is_file():
        return set()
    try:
        data = json.loads(licenses_file.read_text(encoding="utf-8"))
    except Exception as exc:
        log.warning(f"Falha ao ler {licenses_file}: {exc}")
        return set()

    tracks = data.get("tracks", [])
    if not isinstance(tracks, list):
        return set()

    valid: set[str] = set()
    for entry in tracks:
        if not isinstance(entry, dict):
            continue
        fname = str(entry.get("filename", "")).strip()
        lic = str(entry.get("license", "")).strip()
        src = str(entry.get("source_url", "")).strip()
        commercial = entry.get("commercial_use") is True
        if not fname or not lic or not src or not commercial:
            continue
        if any(bad in lic.lower() for bad in ("unknown", "desconhecid", "unverified")):
            continue
        valid.add(fname)
    return valid


def get_available_audio_tracks(audio_dir: Path | None = None) -> list[Path]:
    """Retorna arquivos de áudio licenciados disponíveis em data/audio."""
    target_dir = audio_dir or AUDIO_PATH
    if not target_dir.is_dir():
        return []
    licensed = _load_licensed_audio_filenames(target_dir)
    if not licensed:
        return []
    valid_exts = {".mp3", ".wav", ".m4a", ".aac", ".ogg"}
    return [
        p for p in target_dir.iterdir()
        if (
            p.is_file()
            and p.suffix.lower() in valid_exts
            and not p.name.startswith("temp_")
            and not p.name.startswith("teste_")
            and p.name in licensed
        )
    ]




def _build_audio_ducking_filter(vocal_idx: int, bg_idx: int, fade_start: float, theme: str = "") -> str:
    """
    Constrói filtro de mixagem de áudio profissional com Sidechain Ducking adaptativo:
    - Vocal frontal 100% nítido (volume=1.0) com ambiência acústica de santuário sutil (aecho leve)
    - Sidechain Ducking broadcast dinâmico:
      * Evangelho ('gospel') e reflexões: música ambiente a 15% nas pausas/intro,
        reduzindo automaticamente para ~3% (-16dB) durante a fala do narrador.
      * Outros temas litúrgicos: música a 18% nas pausas, reduzindo para ~4% durante a fala.
      * Quando a fala cessa (pausas entre frases, entrelinhas, final), a música encorpa e
        eleva suavemente o volume (bloom), preenchendo o silêncio com reverência.
    - Normalização EBU R128 (-14 LUFS) padrão Reels/Shorts/TikTok.
    """
    is_gospel = (theme or "").strip().lower() in ("gospel", "evangelho")
    bg_vol = 0.15 if is_gospel else 0.18
    sc_ratio = 16 if is_gospel else 14
    sc_thresh = 0.025

    return (
        f"[{vocal_idx}:a]volume=1.0,aecho=1.0:0.7:30:0.06,asplit=2[v_lead][v_sc];"
        f"[{bg_idx}:a]volume={bg_vol},afade=t=out:st={fade_start:.1f}:d=2[bg_raw];"
        f"[bg_raw][v_sc]sidechaincompress=threshold={sc_thresh}:ratio={sc_ratio}:attack=15:release=350[bg_ducked];"
        f"[v_lead][bg_ducked]amix=inputs=2:weights=1 1:duration=longest:dropout_transition=2,loudnorm=I=-14:TP=-1.5:LRA=11[aout]"
    )

def _get_audio_duration(path: Path) -> float:
    """Calcula duração exata de arquivo de áudio via ffprobe."""
    try:
        cmd = [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path)
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=5)
        if res.returncode == 0 and res.stdout.strip():
            return float(res.stdout.strip())
    except Exception:
        pass
    return 0.0


def _format_subtitles_filter(subtitles_file: Path | None) -> str:
    """Retorna a cláusula do filtro 'subtitles' com caminho seguro e fontsdir."""
    if not subtitles_file or not Path(subtitles_file).is_file():
        return ""
    p = Path(subtitles_file).resolve()
    try:
        rel = p.relative_to(Path.cwd()).as_posix()
        sub_arg = rel
    except Exception:
        sub_arg = str(p).replace("\\", "/").replace(":", r"\:")
    return f"subtitles={sub_arg}:fontsdir=data/fonts"


def _build_video_ffmpeg(
    image_path: Path,
    out_file: Path,
    dur: int,
    tts_audio: Path | None,
    bg_music: Path | None,
    subtitles_file: Path | None = None,
    theme: str = "",
    avatar_timeline: Path | None = None,
    particles_overlay: Path | None = None,
    i2v_clip: Path | None = None,
    clean_canvas: bool = False,
) -> bool:
    """Renderiza vídeo dinâmico com efeito Ken Burns ou clipe I2V, avatar opcional, partículas VFX celestiais, legendas dinâmicas ASS e mixagem via FFmpeg CLI."""
    total_frames = max(24, int(dur * 24))
    # Zoom suave: mais sutil em clean_canvas para estilo contemplativo (1.00 -> 1.05)
    max_zoom = 1.05 if clean_canvas else 1.10
    zoom_delta = max_zoom - 1.0
    zoom_step = zoom_delta / total_frames

    has_i2v = bool(i2v_clip and Path(i2v_clip).is_file())
    has_avatar = bool(avatar_timeline and Path(avatar_timeline).is_file()) and not clean_canvas
    has_particles = bool(particles_overlay and Path(particles_overlay).is_file())

    inputs: list[str] = []
    filters: list[str] = []
    next_idx = 0

    if has_i2v:
        # Loop contínuo do clipe I2V gerado via Wan 2.2 / LTX-Video
        v_base_idx = next_idx
        next_idx += 1
        inputs.extend(["-stream_loop", "-1", "-t", str(dur), "-i", str(i2v_clip)])
        filters.append(
            f"[{v_base_idx}:v]fps=24,scale=1080:1920:flags=lanczos,eq=contrast=1.05:brightness=0.01:saturation=1.08[vbase]"
        )
    else:
        v_base_idx = next_idx
        next_idx += 1
        inputs.extend(["-loop", "1", "-i", str(image_path)])
        filters.append(
            f"[{v_base_idx}:v]zoompan=z='min(zoom+{zoom_step:.6f},{max_zoom:.2f})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d=1:s=1080x1920:fps=24,eq=contrast=1.06:brightness=0.01:saturation=1.10[vbase]"
        )

    v_cur = "[vbase]"

    if has_particles:
        vfx_idx = next_idx
        next_idx += 1
        inputs.extend(["-stream_loop", "-1", "-t", str(dur), "-i", str(particles_overlay)])
        filters.append(
            f"[{vfx_idx}:v]fps=24,scale=1080:1920,trim=duration={dur:.3f},setpts=PTS-STARTPTS,format=yuv420p[vfx]"
        )
        filters.append(f"{v_cur}[vfx]blend=all_mode=screen:all_opacity=0.36:shortest=1[vvfx]")
        v_cur = "[vvfx]"

    if has_avatar:
        av_idx = next_idx
        next_idx += 1
        inputs.extend(["-f", "concat", "-safe", "0", "-i", str(avatar_timeline)])
        filters.append(f"[{av_idx}:v]scale=220:220:flags=lanczos[av]")
        filters.append(f"{v_cur}[av]overlay=48:1060:shortest=1[vav]")
        v_cur = "[vav]"

    sub_filter = _format_subtitles_filter(subtitles_file)
    if sub_filter:
        filters.append(f"{v_cur}{sub_filter}[vout]")
    else:
        filters.append(f"{v_cur}format=yuv420p[vout]")

    video_chain = ";".join(filters)
    audio_offset = next_idx
    fade_start = max(1, dur - 2)

    try:
        if tts_audio and Path(tts_audio).is_file() and bg_music and Path(bg_music).is_file():
            audio_filter = _build_audio_ducking_filter(
                vocal_idx=audio_offset, bg_idx=audio_offset + 1, fade_start=fade_start, theme=theme
            )
            cmd = [
                "ffmpeg", "-y",
                *inputs,
                "-i", str(tts_audio),
                "-i", str(bg_music),
                "-filter_complex",
                f"{video_chain};{audio_filter}",
                "-map", "[vout]",
                "-map", "[aout]",
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k",
                "-t", str(dur),
                str(out_file)
            ]
        elif tts_audio and Path(tts_audio).is_file():
            cmd = [
                "ffmpeg", "-y",
                *inputs,
                "-i", str(tts_audio),
                "-filter_complex",
                f"{video_chain};[{audio_offset}:a]volume=1.0[aout]",
                "-map", "[vout]",
                "-map", "[aout]",
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k",
                "-t", str(dur),
                str(out_file)
            ]
        elif bg_music and Path(bg_music).is_file():
            cmd = [
                "ffmpeg", "-y",
                *inputs,
                "-i", str(bg_music),
                "-filter_complex",
                f"{video_chain};"
                f"[{audio_offset}:a]volume=0.95,afade=t=out:st={fade_start}:d=2[aout]",
                "-map", "[vout]",
                "-map", "[aout]",
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k",
                "-t", str(dur),
                str(out_file)
            ]
        else:
            cmd = [
                "ffmpeg", "-y",
                *inputs,
                "-filter_complex", f"{video_chain}",
                "-map", "[vout]",
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-t", str(dur),
                str(out_file)
            ]

        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if res.returncode == 0 and out_file.is_file() and out_file.stat().st_size > 1000:
            return True
        else:
            log.warning(f"FFmpeg CLI falhou ({res.stderr[:200]}). Tentando fallback MoviePy...")
    except Exception as exc:
        log.warning(f"Erro ao executar FFmpeg CLI: {exc}. Tentando fallback MoviePy...")

def _build_multislide_video_ffmpeg(
    slides: list[Path],
    out_file: Path,
    dur: int,
    tts_audio: Path | None,
    bg_music: Path | None,
    subtitles_file: Path | None = None,
    theme: str = "",
    avatar_timeline: Path | None = None,
) -> bool:
    """Renderiza vídeo sequencial multi-cena (Ken Burns em cada lâmina + avatar opcional + mixagem + legendas ASS) via FFmpeg CLI."""
    n = len(slides)
    if n == 0:
        return False

    if n == 1:
        return _build_video_ffmpeg(
            slides[0], out_file, dur, tts_audio, bg_music,
            subtitles_file=subtitles_file, theme=theme, avatar_timeline=avatar_timeline,
        )

    dur_each = dur / n
    fps = 24
    frames_each = max(24, int(dur_each * fps))
    zoom_step = 0.06 / frames_each

    inputs = []
    for s in slides:
        inputs.extend(["-loop", "1", "-t", f"{dur_each:.2f}", "-i", str(s)])

    has_avatar = bool(avatar_timeline and Path(avatar_timeline).is_file())
    if has_avatar:
        inputs.extend(["-f", "concat", "-safe", "0", "-i", str(avatar_timeline)])

    if tts_audio and Path(tts_audio).is_file():
        inputs.extend(["-i", str(tts_audio)])
    if bg_music and Path(bg_music).is_file():
        inputs.extend(["-i", str(bg_music)])

    filters = []
    concat_inputs = []
    for i in range(n):
        # Alterna dinamicamente a movimentação de câmera:
        # Cenas pares: Zoom In contínuo (1.0 -> 1.07)
        # Cenas ímpares: Zoom Out contínuo (1.07 -> 1.0)
        if i % 2 == 0:
            z_expr = f"min(zoom+{zoom_step:.6f},1.07)"
        else:
            z_expr = f"if(lte(zoom,1.0),1.07,max(1.0,zoom-{zoom_step:.6f}))"

        f_scene = (
            f"[{i}:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
            f"zoompan=z='{z_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d=1:s=1080x1920:fps={fps},eq=contrast=1.06:brightness=0.01:saturation=1.10,setpts=PTS-STARTPTS[v{i}]"
        )
        filters.append(f_scene)
        concat_inputs.append(f"[v{i}]")

    concat_str = "".join(concat_inputs) + f"concat=n={n}:v=1:a=0[vconcat]"
    filters.append(concat_str)

    if has_avatar:
        filters.append(f"[{n}:v]scale=220:220:flags=lanczos[av];[vconcat][av]overlay=48:1060:shortest=1[vwithav]")
        v_cur = "[vwithav]"
    else:
        v_cur = "[vconcat]"

    sub_filter = _format_subtitles_filter(subtitles_file)
    if sub_filter:
        filters.append(f"{v_cur}{sub_filter}[vout]")
        map_video = "[vout]"
    else:
        map_video = v_cur

    fade_start = max(1, dur - 2)
    has_tts = tts_audio and Path(tts_audio).is_file()
    has_bg = bg_music and Path(bg_music).is_file()

    audio_base_idx = n + (1 if has_avatar else 0)
    audio_idx_tts = audio_base_idx if has_tts else None
    audio_idx_bg = (audio_base_idx + 1 if has_tts else audio_base_idx) if has_bg else None

    if has_tts and has_bg:
        duck_filter = _build_audio_ducking_filter(vocal_idx=audio_idx_tts, bg_idx=audio_idx_bg, fade_start=fade_start, theme=theme)
        filters.append(duck_filter)
        map_audio = "[aout]"
    elif has_tts:
        filters.append(f"[{audio_idx_tts}:a]volume=1.0[aout]")
        map_audio = "[aout]"
    elif has_bg:
        filters.append(f"[{audio_idx_bg}:a]volume=0.95,afade=t=out:st={fade_start}:d=2[aout]")
        map_audio = "[aout]"
    else:
        map_audio = None

    cmd = [
        "ffmpeg", "-y",
        *inputs,
        "-filter_complex", ";".join(filters),
        "-map", map_video,
    ]
    if map_audio:
        cmd.extend(["-map", map_audio, "-c:a", "aac", "-b:a", "192k"])

    cmd.extend([
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-t", str(dur),
        str(out_file)
    ])

    try:
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if res.returncode == 0 and out_file.is_file() and out_file.stat().st_size > 1000:
            return True
        else:
            log.warning(f"FFmpeg multi-slide falhou ({res.stderr[:250]}).")
    except Exception as exc:
        log.warning(f"Erro no FFmpeg multi-slide: {exc}")

    return False


def _get_media_duration(media_path: Path) -> float:
    """Retorna duração em segundos de um arquivo de mídia via ffprobe."""
    try:
        out = subprocess.check_output(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                str(media_path),
            ],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=10,
        ).strip()
        return float(out)
    except Exception:
        return 0.0


def _build_animated_scene_video_ffmpeg(
    scene_assets: list[dict],
    out_file: Path,
    dur: int,
    tts_audio: Path | None,
    bg_music: Path | None,
    subtitles_file: Path | None = None,
    theme: str = "",
    avatar_timeline: Path | None = None,
    presentation_mode: str = "integrated",
    particles_overlay: Path | None = None,
    hud_intro: Path | None = None,
    hud_footer: Path | None = None,
) -> bool:
    """
    Renderiza vídeo 100% animado em tela cheia (9:16 1080x1920):
    - Combina clipes AI Image-to-Video (ping-pong suave) e cenas 2.5D com 6 coreografias de câmera.
    - Encadeia cenas com transições cinematográficas `xfade`.
    - Compõe partículas douradas + raios celestiais (`blend=screen`).
    - Sobrepõe apresentador integrado (Frei Lucas recortado no modo mascot) e HUD RGBA nítido.
    """
    import math

    n = len(scene_assets)
    if n == 0:
        return False

    fps = 24
    xfade_dur = 0.6 if (n > 1 and dur >= 6) else 0.0
    dur_each = dur / float(n)
    seg_dur = dur_each + xfade_dur
    frames_seg = max(24, int(math.ceil(seg_dur * fps)) + 4)

    inputs: list[str] = []
    filters: list[str] = []

    for i, asset in enumerate(scene_assets):
        a_path = Path(asset["path"])
        a_type = asset.get("type", "image")
        motion = asset.get("motion", "zoom_in")

        if a_type == "video" and a_path.is_file():
            inputs.extend(["-i", str(a_path)])
            clip_dur = max(1.0, _get_media_duration(a_path))
            slow = min(1.55, max(1.15, seg_dur / max(2.0 * clip_dur, 0.1)))
            pass_dur = clip_dur * slow
            pp_dur = 2.0 * pass_dur

            if pass_dur >= seg_dur + 0.2:
                chain = (
                    f"[{i}:v]setpts={slow:.3f}*(PTS-STARTPTS),fps={fps},"
                    f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
                    f"eq=contrast=1.05:brightness=0.01:saturation=1.08,"
                    f"tpad=stop_mode=clone:stop_duration=2,trim=duration={seg_dur:.3f},"
                    f"setpts=PTS-STARTPTS,format=yuv420p,settb=AVTB[v{i}]"
                )
            elif pp_dur >= seg_dur + 0.2:
                chain = (
                    f"[{i}:v]setpts={slow:.3f}*(PTS-STARTPTS),fps={fps},split=2[sf{i}][sr{i}];"
                    f"[sr{i}]reverse[srev{i}];"
                    f"[sf{i}][srev{i}]concat=n=2:v=1:a=0,"
                    f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
                    f"eq=contrast=1.05:brightness=0.01:saturation=1.08,"
                    f"tpad=stop_mode=clone:stop_duration=2,trim=duration={seg_dur:.3f},"
                    f"setpts=PTS-STARTPTS,format=yuv420p,settb=AVTB[v{i}]"
                )
            else:
                chain = (
                    f"[{i}:v]setpts={slow:.3f}*(PTS-STARTPTS),fps={fps},split=2[sf{i}][sr{i}];"
                    f"[sr{i}]reverse[srev{i}];"
                    f"[sf{i}][srev{i}]concat=n=2:v=1:a=0,split=2[pp1_{i}][pp2_{i}];"
                    f"[pp1_{i}][pp2_{i}]concat=n=2:v=1:a=0,"
                    f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
                    f"eq=contrast=1.05:brightness=0.01:saturation=1.08,"
                    f"tpad=stop_mode=clone:stop_duration=3,trim=duration={seg_dur:.3f},"
                    f"setpts=PTS-STARTPTS,format=yuv420p,settb=AVTB[v{i}]"
                )
            filters.append(chain)
        else:
            inputs.extend(["-i", str(a_path)])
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

            chain = (
                f"[{i}:v]scale=1620:2880:force_original_aspect_ratio=increase,crop=1620:2880,"
                f"zoompan=z='{z_e}':x='{x_e}':y='{y_e}':d={frames_seg}:s=1080x1920:fps={fps},"
                f"eq=contrast=1.05:brightness=0.01:saturation=1.10,"
                f"trim=duration={seg_dur:.3f},setpts=PTS-STARTPTS,format=yuv420p,settb=AVTB[v{i}]"
            )
            filters.append(chain)

    # Transições xfade entre cenas
    if n == 1:
        filters.append(f"[v0]trim=duration={dur:.3f},setpts=PTS-STARTPTS,format=yuv420p[vbase]")
        v_cur = "[vbase]"
    else:
        xfade_types = ("fade", "dissolve", "smoothleft", "smoothright")
        cur_lbl = "[v0]"
        for k in range(1, n):
            offset = k * dur_each
            trans = xfade_types[(k - 1) % len(xfade_types)]
            next_lbl = f"[vxf{k}]"
            filters.append(
                f"{cur_lbl}[v{k}]xfade=transition={trans}:duration={xfade_dur:.2f}:offset={offset:.3f}{next_lbl}"
            )
            cur_lbl = next_lbl
        filters.append(f"{cur_lbl}trim=duration={dur:.3f},setpts=PTS-STARTPTS,format=yuv420p[vbase]")
        v_cur = "[vbase]"

    next_idx = n

    # Camada de partículas douradas + raios celestiais (loop cached)
    if particles_overlay and Path(particles_overlay).is_file():
        vfx_idx = next_idx
        next_idx += 1
        inputs.extend(["-stream_loop", "-1", "-t", str(dur), "-i", str(particles_overlay)])
        filters.append(
            f"[{vfx_idx}:v]fps={fps},scale=1080:1920,trim=duration={dur:.3f},setpts=PTS-STARTPTS,format=yuv420p[vfx]"
        )
        filters.append(f"{v_cur}[vfx]blend=all_mode=screen:all_opacity=0.34:shortest=1[vvfx]")
        v_cur = "[vvfx]"

    # Apresentador integrado (Frei Lucas recortado no modo mascot; None no modo first_person integrado)
    has_avatar = bool(avatar_timeline and Path(avatar_timeline).is_file())
    if has_avatar:
        av_idx = next_idx
        next_idx += 1
        inputs.extend(["-f", "concat", "-safe", "0", "-i", str(avatar_timeline)])
        if presentation_mode == "integrated":
            filters.append(f"{v_cur}[{av_idx}:v]overlay=18:1000:shortest=1[vwithav]")
        else:
            filters.append(f"[{av_idx}:v]scale=220:220:flags=lanczos[av];{v_cur}[av]overlay=48:1060:shortest=1[vwithav]")
        v_cur = "[vwithav]"

    # HUD Intro (Badge + Hook com fade-out suave após 5.2s)
    if hud_intro and Path(hud_intro).is_file():
        hi_idx = next_idx
        next_idx += 1
        if dur > 8:
            inputs.extend(["-loop", "1", "-t", "6.2", "-i", str(hud_intro)])
            filters.append(
                f"[{hi_idx}:v]format=rgba,fade=t=out:st=5.2:d=0.8:alpha=1[hudin];"
                f"{v_cur}[hudin]overlay=0:0:eof_action=pass[vhud1]"
            )
        else:
            inputs.extend(["-loop", "1", "-t", str(dur), "-i", str(hud_intro)])
            filters.append(f"[{hi_idx}:v]format=rgba[hudin];{v_cur}[hudin]overlay=0:0:shortest=1[vhud1]")
        v_cur = "[vhud1]"

    # HUD Footer (Referência + Marca d'água estável sobre o vídeo animado)
    if hud_footer and Path(hud_footer).is_file():
        hf_idx = next_idx
        next_idx += 1
        inputs.extend(["-loop", "1", "-t", str(dur), "-i", str(hud_footer)])
        filters.append(f"[{hf_idx}:v]format=rgba[hudft];{v_cur}[hudft]overlay=0:0:shortest=1[vhud2]")
        v_cur = "[vhud2]"

    # Legendas Karaoke ASS
    sub_filter = _format_subtitles_filter(subtitles_file)
    if sub_filter:
        filters.append(f"{v_cur}{sub_filter}[vout]")
        map_video = "[vout]"
    else:
        map_video = v_cur

    # Áudio (narração + trilha com ducking)
    has_tts = bool(tts_audio and Path(tts_audio).is_file())
    has_bg = bool(bg_music and Path(bg_music).is_file())
    audio_idx_tts: int | None = None
    audio_idx_bg: int | None = None
    if has_tts:
        audio_idx_tts = next_idx
        next_idx += 1
        inputs.extend(["-i", str(tts_audio)])
    if has_bg:
        audio_idx_bg = next_idx
        next_idx += 1
        inputs.extend(["-i", str(bg_music)])

    fade_start = max(1, dur - 2)
    if has_tts and has_bg and audio_idx_tts is not None and audio_idx_bg is not None:
        duck_filter = _build_audio_ducking_filter(
            vocal_idx=audio_idx_tts, bg_idx=audio_idx_bg, fade_start=fade_start, theme=theme
        )
        filters.append(duck_filter)
        map_audio: str | None = "[aout]"
    elif has_tts and audio_idx_tts is not None:
        filters.append(f"[{audio_idx_tts}:a]volume=1.0[aout]")
        map_audio = "[aout]"
    elif has_bg and audio_idx_bg is not None:
        filters.append(f"[{audio_idx_bg}:a]volume=0.95,afade=t=out:st={fade_start}:d=2[aout]")
        map_audio = "[aout]"
    else:
        map_audio = None

    cmd = [
        "ffmpeg", "-y",
        *inputs,
        "-filter_complex", ";".join(filters),
        "-map", map_video,
    ]
    if map_audio:
        cmd.extend(["-map", map_audio, "-c:a", "aac", "-b:a", "192k"])

    cmd.extend([
        "-c:v", "libx264", "-preset", "fast", "-crf", "23", "-r", str(fps), "-pix_fmt", "yuv420p",
        "-t", str(dur),
        str(out_file),
    ])

    try:
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if res.returncode == 0 and out_file.is_file() and out_file.stat().st_size > 1000:
            return True
        log.warning(f"FFmpeg animated-scene falhou ({res.stderr[-350:]}).")
    except Exception as exc:
        log.warning(f"Erro no FFmpeg animated-scene: {exc}")

    return False


def _build_video_moviepy(
    image_path: Path,
    out_file: Path,
    dur: int,
    tts_audio: Path | None,
    bg_music: Path | None
) -> bool:
    """Renderiza vídeo de fallback via MoviePy."""
    try:
        try:
            from moviepy import ImageClip, AudioFileClip, CompositeAudioClip
        except ImportError:
            from moviepy.editor import ImageClip, AudioFileClip, CompositeAudioClip

        try:
            clip = ImageClip(str(image_path), duration=dur)
        except Exception:
            clip = ImageClip(str(image_path))
            if hasattr(clip, "with_duration"):
                clip = clip.with_duration(dur)
            else:
                clip = clip.set_duration(dur)

        tts_clip = None
        if tts_audio and tts_audio.is_file():
            try:
                tts_clip = AudioFileClip(str(tts_audio))
            except Exception:
                pass

        audio_layers = []
        if tts_clip:
            audio_layers.append(tts_clip)

        bg_clip = None
        if bg_music and Path(bg_music).is_file():
            try:
                raw_bg = AudioFileClip(str(bg_music))
                bg_sub = raw_bg.subclipped(0, dur) if hasattr(raw_bg, "subclipped") else raw_bg.subclip(0, dur)
                is_gospel = (theme or "").strip().lower() in ("gospel", "evangelho")
                vol_factor = 0.05 if is_gospel else (0.08 if tts_clip else 0.95)
                if hasattr(bg_sub, "with_volume_scaled"):
                    bg_sub = bg_sub.with_volume_scaled(vol_factor)
                elif hasattr(bg_sub, "volumex"):
                    bg_sub = bg_sub.volumex(vol_factor)
                audio_layers.append(bg_sub)
                bg_clip = bg_sub
            except Exception:
                pass

        final_audio = None
        if len(audio_layers) > 1:
            final_audio = CompositeAudioClip(audio_layers)
        elif len(audio_layers) == 1:
            final_audio = audio_layers[0]

        if final_audio:
            clip = clip.with_audio(final_audio) if hasattr(clip, "with_audio") else clip.set_audio(final_audio)

        clip.write_videofile(
            str(out_file),
            fps=24,
            codec="libx264",
            audio_codec="aac" if final_audio else None,
            ffmpeg_params=["-pix_fmt", "yuv420p"],
            logger=None
        )
        clip.close()
        if tts_clip:
            tts_clip.close()
        if bg_clip:
            bg_clip.close()

        return out_file.is_file() and out_file.stat().st_size > 1000
    except Exception as exc:
        log.error(f"MoviePy fallback também falhou: {exc}")
        return False



def generate_video_from_image(
    image_path: Path,
    output_path: Path | None = None,
    duration: int | None = None,
    audio_path: Path | None = None,
    narration_text: str | None = None,
    with_narration: bool = True,
    slides: list[Path] | None = None,
    theme: str = "",
    subtitles_path: Path | None = None,
    content_type: str | None = None,
    narrator_style: str | None = None,
    reference: str = "",
    raw_scenes: list[Path] | None = None,
    hud_badge: str = "",
    hud_hook: str = "",
    channel_niche: str | None = None,
    watermark_text: str | None = None,
    clean_canvas: bool = False,
    subtitle_style: str = "default",
) -> Path | None:
    """
    Renderiza vídeo dinâmico 9:16 (1080x1920) com efeito Ken Burns ou animação I2V e áudio mixado.
    Suporta modo 'clean_canvas' (Oração Contemplativa da Manhã com canvas 100% desobstruído, sem HUD e com partículas VFX).
    Se o post possui carrossel com múltiplas cenas (scenes/ ou slide_*.png),
    gera um vídeo sequencial dinâmico que alterna as imagens e frases automaticamente!
    Garante que se narração foi solicitada, o vídeo não será publicado sem voz.
    """
    from config.settings import VIDEO_DURATION_VERSE
    from src.media_gen.duration_policy import resolve_video_duration

    normalized_type = content_type or theme
    is_contemplative = clean_canvas or (normalized_type in ("contemplative_prayer", "morning_prayer"))
    eff_sub_style = "compact_prayer" if is_contemplative or subtitle_style == "compact_prayer" else subtitle_style

    default_dur = duration or VIDEO_DURATION_VERSE
    dur = resolve_video_duration(normalized_type, 0, duration or default_dur)
    # Nome previsível do arquivo de saída
    match_id = re.search(r'(?:post|verse|carousel|saint|multi_scenes)_(\d+)', str(image_path))
    if output_path:
        out_file = Path(output_path)
    else:
        # Tenta extrair id do post do caminho para evitar sobreescrita genérica como 'vscene_01.mp4'
        if match_id:
            out_file = OUTPUT_VIDEOS / f"post_{int(match_id.group(1)):04d}.mp4"
        else:
            out_file = OUTPUT_VIDEOS / f"{image_path.stem}.mp4"

    # Resolve estilo de narrador antes da seleção de voz para alinhar gênero do apresentador
    from config.settings import AVATAR_PRESENTATION_MODE, ENABLE_FULL_SCENE_ANIMATION
    from src.media_gen.avatar_builder import resolve_narrator_style
    post_id_num = int(match_id.group(1)) if match_id else None
    eff_style = "classic" if is_contemplative else resolve_narrator_style(
        narrator_style, post_id=post_id_num, reference=reference or str(image_path)
    )

    # 1. Gate Crítico de Narração Neural & Legendas ASS
    tts_audio: Path | None = None
    ass_subtitles: Path | None = subtitles_path if (subtitles_path and Path(subtitles_path).is_file()) else None

    if with_narration and narration_text:
        from config.settings import ENABLE_AUDIO_CTA, CTA_VERSE_TEXT
        text_to_narrate = narration_text.strip()
        # Se CTA estiver ativo e o texto ainda não tiver chamada de encerramento (ignorado em clean_canvas / oração contemplativa)
        if not is_contemplative and ENABLE_AUDIO_CTA and CTA_VERSE_TEXT:
            lower_end = text_to_narrate[-140:].lower()
            if not any(k in lower_end for k in ("compartilhe", "salve", "siga", "curta")):
                from src.media_gen.tts import build_verse_narration_text
                text_to_narrate = build_verse_narration_text(text_to_narrate)

        tts_temp = OUTPUT_VIDEOS / f"{out_file.stem}_narration.mp3"
        ass_temp = OUTPUT_VIDEOS / f"{out_file.stem}_subtitles.ass"

        from src.media_gen.tts import generate_narration_with_subtitles, select_voice_profile
        v_name, v_rate, v_pitch = select_voice_profile(
            source=normalized_type,
            reference=reference or str(image_path),
            text=text_to_narrate,
            narrator_style=eff_style,
            channel_niche=channel_niche or "catholic",
        )
        log.info(f"Perfil de voz selecionado: {v_name} (rate={v_rate}, pitch={v_pitch}) para tema '{normalized_type}' [estilo={eff_style}]")
        tts_audio, ass_generated = generate_narration_with_subtitles(
            text_to_narrate, tts_temp, ass_temp, voice=v_name, rate=v_rate, pitch=v_pitch, subtitle_style=eff_sub_style
        )
        if ass_generated and not ass_subtitles:
            ass_subtitles = ass_generated

        if not tts_audio or not tts_audio.is_file():
            err_msg = (
                f"Falha crítica na geração de narração neural para '{image_path.stem}'. "
                f"Renderização abortada para evitar publicação de vídeo mudo sem retenção."
            )
            log.error(err_msg)
            raise RuntimeError(err_msg)

        # Ajusta duração baseado na fala + 1s de respiro musical final (evita vácuo de silêncio)
        tts_dur = _get_audio_duration(tts_audio)
        if tts_dur > 0:
            dur = resolve_video_duration(normalized_type, tts_dur, duration)

    # 1b. Prepara avatar 3D animado sincronizado com a voz quando estilo != 'classic'
    avatar_timeline: Path | None = None
    av_work_dir: Path | None = None
    presentation_mode = AVATAR_PRESENTATION_MODE
    if eff_style in ("mascot", "first_person") and tts_audio and tts_audio.is_file():
        try:
            from src.media_gen.avatar_builder import prepare_avatar_overlay_timeline
            av_work_dir = OUTPUT_VIDEOS / f"{out_file.stem}_avatar"
            avatar_timeline = prepare_avatar_overlay_timeline(
                content_type=normalized_type,
                reference=reference or str(image_path),
                narrator_style=eff_style,
                tts_audio=tts_audio,
                dur=float(dur),
                work_dir=av_work_dir,
                presentation_mode=presentation_mode,
                channel_niche=channel_niche or "catholic",
            )
        except Exception as e_av:
            log.warning(f"Falha ao preparar avatar animado ({e_av}). Seguindo sem avatar.")
            avatar_timeline = None

    # 2. Seleciona trilha ambiente de fundo contextualmente
    eff_theme = theme or detect_theme(narration_text or "", str(image_path))
    bg_music = audio_path
    if not bg_music:
        bg_music = select_audio_track(eff_theme)
    if bg_music and Path(bg_music).is_file():
        log.info(f"Trilha de fundo selecionada: {Path(bg_music).name}")

    # 3. Identifica se há múltiplas lâminas/cenas (Carrossel -> Vídeo multi-cena)
    # REGRA: Para vídeos verticais (TikTok/Reels/Shorts), prioriza SEMPRE cenas verticais (scenes/scene_*.png)
    slides_to_use: list[Path] = []
    
    # 1º: Procura pasta 'scenes' (cenas 9:16 sem textos de 'deslize para o lado')
    cand_dirs = []
    if slides and len(slides) > 0:
        cand_dirs.append(Path(slides[0]).parent)
    if image_path:
        cand_dirs.append(Path(image_path).parent)
        cand_dirs.append(Path(image_path).parent.parent)
        cand_dirs.append(Path(image_path).parent.parent.parent)

    for c_dir in cand_dirs:
        if c_dir.name.lower() == "scenes":
            found = sorted([s for s in c_dir.glob("scene_*.png") if s.is_file()])
            if len(found) > 1:
                slides_to_use = found
                break
        scenes_sub = c_dir / "scenes"
        if scenes_sub.is_dir():
            found = sorted([s for s in scenes_sub.glob("scene_*.png") if s.is_file()])
            if len(found) > 1:
                slides_to_use = found
                break

    # 2º: Fallback para lista explícita ou slide_*.png
    if not slides_to_use:
        if slides:
            slides_to_use = [Path(s) for s in slides if Path(s).is_file()]
        elif image_path:
            p = Path(image_path).resolve()
            found = sorted([s for s in p.parent.glob("slide_*.png") if s.is_file()])
            if len(found) > 1:
                slides_to_use = found

    # 3b. Vídeos longos (leitura integral): cicla as cenas para trocar de imagem a cada ~12s
    if len(slides_to_use) > 1 and dur / len(slides_to_use) > 16:
        import math
        target_n = math.ceil(dur / 12)
        slides_to_use = [slides_to_use[i % len(slides_to_use)] for i in range(target_n)]
        log.info(f"Vídeo longo ({dur}s): ciclando cenas para {len(slides_to_use)} trocas de imagem.")

    # 4. Renderiza com Motor Animado Tela Cheia (I2V + 2.5D + xfade + VFX + HUD), Oração Contemplativa ou Fallback Ken Burns
    success = False
    hud_work_dir: Path | None = None

    if is_contemplative:
        log.info(
            f"Renderizando vídeo em formato Oração Contemplativa da Manhã "
            f"(Canvas 100% limpo, I2V/Ken Burns ultra-suave + Partículas celestiais)..."
        )
        i2v_clip: Path | None = None
        from config.settings import ENABLE_AI_I2V
        if ENABLE_AI_I2V:
            try:
                from src.media_gen.scene_animator import animate_image_hf_i2v
                i2v_clip, _ = animate_image_hf_i2v(image_path, prompt_hint=reference or "peaceful Jesus prayer at dawn")
            except Exception as e_i2v:
                log.warning(f"I2V falhou ({e_i2v}). Seguindo com Ken Burns ultra-suave.")
                i2v_clip = None

        try:
            from src.media_gen.scene_animator import get_or_create_particles_overlay
            particles_mp4 = get_or_create_particles_overlay()
        except Exception:
            particles_mp4 = None

        success = _build_video_ffmpeg(
            image_path=image_path,
            out_file=out_file,
            dur=dur,
            tts_audio=tts_audio,
            bg_music=bg_music,
            subtitles_file=ass_subtitles,
            theme=eff_theme,
            avatar_timeline=None,
            particles_overlay=particles_mp4,
            i2v_clip=i2v_clip,
            clean_canvas=True,
        )
        if not success:
            success = _build_video_moviepy(image_path, out_file, dur, tts_audio, bg_music)
    else:
        raw_scene_list: list[Path] = [Path(p) for p in (raw_scenes or []) if p and Path(p).is_file()]
        if not raw_scene_list:
            for c_dir in cand_dirs:
                raw_sub = c_dir / "raw_scenes"
                if raw_sub.is_dir():
                    found_raw = sorted(
                        [s for s in raw_sub.iterdir() if s.is_file() and s.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")]
                    )
                    if found_raw:
                        raw_scene_list = found_raw
                        break

        if ENABLE_FULL_SCENE_ANIMATION and raw_scene_list:
            try:
                import math
                from src.media_gen.image_builder import generate_hud_overlays
                from src.media_gen.scene_animator import (
                    get_or_create_particles_overlay,
                    prepare_animated_scene_assets,
                )

                # Cicla cenas se o vídeo for longo para trocar de cena a cada ~11-13s (máx 7 trocas)
                if len(raw_scene_list) > 1 and dur / len(raw_scene_list) > 16:
                    target_raw = min(7, math.ceil(dur / 12))
                    raw_scene_list = [raw_scene_list[i % len(raw_scene_list)] for i in range(target_raw)]
                elif len(raw_scene_list) > 7:
                    raw_scene_list = raw_scene_list[:7]

                scene_assets = prepare_animated_scene_assets(
                    raw_scene_list,
                    prompt_hint=reference or normalized_type or "",
                )
                particles_mp4 = get_or_create_particles_overlay()
                hud_work_dir = OUTPUT_VIDEOS / f"{out_file.stem}_hud"
                hud_ref = (reference or "").split("(")[0].strip() if normalized_type == "saint" else (reference or "")
                hud_intro_p, hud_footer_p = generate_hud_overlays(
                    post_id=post_id_num or 0,
                    reference=hud_ref,
                    badge_text=hud_badge,
                    hook_title=hud_hook,
                    output_dir=hud_work_dir,
                    watermark_text=watermark_text,
                    channel_niche=channel_niche,
                )

                log.info(
                    f"Renderizando vídeo animado em tela cheia ({len(scene_assets)} cenas, "
                    f"xfade + partículas VFX + HUD separado)..."
                )
                success = _build_animated_scene_video_ffmpeg(
                    scene_assets=scene_assets,
                    out_file=out_file,
                    dur=dur,
                    tts_audio=tts_audio,
                    bg_music=bg_music,
                    subtitles_file=ass_subtitles,
                    theme=eff_theme,
                    avatar_timeline=avatar_timeline,
                    presentation_mode=presentation_mode,
                    particles_overlay=particles_mp4,
                    hud_intro=hud_intro_p,
                    hud_footer=hud_footer_p,
                )
            except Exception as exc_anim:
                log.warning(f"Pipeline animado em tela cheia falhou ({exc_anim}). Usando fallback multi-cena.")
                success = False

    if not success:
        if len(slides_to_use) > 1:
            log.info(f"Renderizando vídeo multi-cena sequencial com {len(slides_to_use)} lâminas dinâmicas...")
            success = _build_multislide_video_ffmpeg(
                slides_to_use, out_file, dur, tts_audio, bg_music,
                subtitles_file=ass_subtitles, theme=eff_theme, avatar_timeline=avatar_timeline,
            )
            if not success:
                success = _build_video_ffmpeg(
                    slides_to_use[0], out_file, dur, tts_audio, bg_music,
                    subtitles_file=ass_subtitles, theme=eff_theme, avatar_timeline=avatar_timeline,
                )
        else:
            success = _build_video_ffmpeg(
                image_path, out_file, dur, tts_audio, bg_music,
                subtitles_file=ass_subtitles, theme=eff_theme, avatar_timeline=avatar_timeline,
            )
            if not success:
                success = _build_video_moviepy(image_path, out_file, dur, tts_audio, bg_music)

    # 5. Limpeza de áudio temporário de voz, sprites e HUD temporários
    if tts_audio and tts_audio.is_file():
        try:
            tts_audio.unlink()
        except Exception:
            pass
    for tmp_dir in (av_work_dir, hud_work_dir):
        if tmp_dir and tmp_dir.exists():
            try:
                import shutil
                shutil.rmtree(tmp_dir, ignore_errors=True)
            except Exception:
                pass

    if success:
        log.info(f"Vídeo dinâmico gerado com sucesso: {out_file.name} (Ken Burns 1080x1920, {dur}s)")
        return out_file

    log.error(f"Falha ao gerar vídeo para {image_path.name}")
    return None