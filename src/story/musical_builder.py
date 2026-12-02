"""
src/story/musical_builder.py
----------------------------
Orquestrador resumível para o Estúdio Musical Infantil (Presets Híbridos):
- Etapa 1 (grátis): planeja roteiro + letra + estima custo e salva project_state.json.
- Etapa 2 (com trava de custo): gera/usa música -> imagens -> animação HF ZeroGPU (com pausa/retomada)
  -> montagem Dual-Format (16:9 TV + 9:16 Celular + Short 30s do refrão) com legendas Sing-Along (♪).
"""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any, Callable

import numpy as np
import requests

from config.settings import (
    GEMINI_API_KEY,
    GEMINI_KIDS_API_KEY,
    KIDS_PROJECTS_DIR,
    OUTPUT_VIDEOS,
    STORY_JESUS_POLICY,
)
from src.media_gen.scene_animator import animate_image_hf_i2v
from src.media_gen.tts import format_ass_time
from src.story.musical_preset import estimate_episode_cost, get_musical_preset, select_lyria_model
from src.story.places import get_place, infer_place_for_passage
from src.story.scene_renderer import build_scene_prompt, render_scene_image
from src.story.script_writer import MusicalScript, generate_musical_kids_script, validate_musical_script
from src.utils.logger import get_logger

log = get_logger(__name__)


def _slugify(text: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9]+", "_", (text or "kids_song").lower()).strip("_")
    return (clean or "kids_song")[:48]


def _ffprobe_duration(path: Path) -> float:
    r = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        capture_output=True, text=True, check=True,
    )
    return float(r.stdout.strip())


def parse_lyria_timestamps(txt: str) -> list[tuple[float, float, str]]:
    """Extrai blocos `[inicio:fim] texto` retornados pelo Google Lyria."""
    cues: list[tuple[float, float, str]] = []
    for line in (txt or "").splitlines():
        m = re.match(r"\s*\[(\d+(?:\.\d+)?):(\d+(?:\.\d+)?)\]\s*(.+)", line.strip())
        if m:
            t0 = float(m.group(1))
            t1 = max(t0 + 0.5, float(m.group(2)))
            cues.append((t0, t1, m.group(3).strip()))
    return cues


def _detect_audio_energy_window(audio_path: Path, total_dur: float) -> tuple[float, float]:
    """Detecta início e fim de energia vocal/musical para alinhar legendas quando usuário envia MP3."""
    raw_pcm = audio_path.with_suffix(".tmp.pcm")
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(audio_path), "-ac", "1", "-ar", "8000", "-f", "s16le", str(raw_pcm)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
        )
        samples = np.frombuffer(raw_pcm.read_bytes(), dtype=np.int16).astype(np.float32)
        win = 800
        n = len(samples) // win
        if n < 15:
            return 0.8, max(total_dur - 0.5, 4.0)
        rms = np.sqrt(np.mean(samples[: n * win].reshape(n, win) ** 2, axis=1))
        peak = float(np.max(rms)) or 1.0
        active = np.where((rms / peak) > 0.16)[0]
        start_s = max(0.5, (active[0] * 0.1) + 0.3) if len(active) else 0.8
        end_s = min(total_dur - 0.3, (active[-1] * 0.1)) if len(active) else total_dur - 0.5
        if end_s - start_s < 5.0:
            return 0.5, max(total_dur - 0.4, 5.0)
        return start_s, end_s
    except Exception:
        return 0.8, max(total_dur - 0.5, 4.0)
    finally:
        raw_pcm.unlink(missing_ok=True)


def build_singalong_ass(
    out_ass: Path,
    title: str,
    cues: list[tuple[float, float, str]],
    width: int = 1080,
    height: int = 1920,
) -> Path:
    """Gera legendas ASS Karaoke Sing-Along (♪) adaptadas para 16:9 (1920x1080) ou 9:16 (1080x1920)."""
    is_wide = width > height
    font_size = 50 if is_wide else 58
    title_size = 56 if is_wide else 62
    margin_v = 75 if is_wide else 420
    title_margin_v = 48 if is_wide else 150
    margin_lr = 120 if is_wide else 65

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: KidsSong,Montserrat,{font_size},&H0000EAFF,&H00FFFFFF,&H002B1408,&H80000000,-1,0,0,0,100,100,1,0,1,4.8,2.0,2,{margin_lr},{margin_lr},{margin_v},1
Style: SongTitle,Montserrat,{title_size},&H0000EAFF,&H00FFFFFF,&H002B1408,&H80000000,-1,0,0,0,100,100,2,0,1,5.2,2.5,8,60,60,{title_margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    clean_title = (title or "Bichinhos da Arca").upper()[:36]
    lines.append(
        f"Dialogue: 1,0:00:00.15,0:00:03.60,SongTitle,,0,0,0,,{{\\fad(250,450)}}♪ {clean_title} ♪\n"
    )
    for t0, t1, raw_text in cues:
        clean = (raw_text or "").strip().strip("♪").strip()
        if not clean:
            continue
        text = f"♪ {clean} ♪"
        words = text.split()
        total_chars = sum(max(1, len(w)) for w in words)
        dur_cs = max(20, int((t1 - t0) * 100))
        parts: list[str] = []
        used = 0
        for wi, w in enumerate(words):
            if wi == len(words) - 1:
                k = max(5, dur_cs - used)
            else:
                k = max(5, int(round(dur_cs * (max(1, len(w)) / total_chars))))
                used += k
            parts.append(f"{{\\k{k}}}{w}")
        lines.append(f"Dialogue: 0,{format_ass_time(t0)},{format_ass_time(t1)},KidsSong,,0,0,0,,{' '.join(parts)}\n")

    out_ass.parent.mkdir(parents=True, exist_ok=True)
    out_ass.write_text("".join(lines), encoding="utf-8")
    return out_ass


def generate_lyria_kids_song(
    style_prompt: str,
    lyrics_text: str,
    model_id: str,
    api_key: str,
    out_dir: Path,
) -> tuple[Path, list[tuple[float, float, str]]]:
    """Chama Google Lyria 3 (`lyria-3-clip-preview` ou `lyria-3.5`) e retorna MP3 + timestamps."""
    eff_key = (api_key or "").strip()
    if not eff_key:
        raise RuntimeError("GEMINI_KIDS_API_KEY / GEMINI_API_KEY não configurada para geração musical Lyria.")

    full_prompt = f"{style_prompt.strip()}\n\nLyrics:\n\n{lyrics_text.strip()}"
    resp = requests.post(
        "https://generativelanguage.googleapis.com/v1beta/interactions",
        headers={"x-goog-api-key": eff_key, "Content-Type": "application/json"},
        json={"model": model_id, "input": full_prompt},
        timeout=210,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"Lyria API HTTP {resp.status_code}: {resp.text[:300]}")

    data = resp.json()
    audio_b64: str | None = None
    audio_mime = "audio/mpeg"
    returned_texts: list[str] = []

    def _walk(obj: Any) -> None:
        nonlocal audio_b64, audio_mime
        if isinstance(obj, dict):
            if obj.get("type") == "audio" and obj.get("data"):
                audio_b64 = obj["data"]
                audio_mime = obj.get("mime_type", "audio/mpeg")
            elif isinstance(obj.get("output_audio"), dict) and obj["output_audio"].get("data"):
                audio_b64 = obj["output_audio"]["data"]
                audio_mime = obj["output_audio"].get("mime_type", "audio/mpeg")
            if obj.get("type") == "text" and isinstance(obj.get("text"), str):
                returned_texts.append(obj["text"])
            for v in obj.values():
                _walk(v)
        elif isinstance(obj, list):
            for it in obj:
                _walk(it)

    _walk(data)
    if not audio_b64:
        raise RuntimeError("Lyria API não retornou áudio na resposta.")

    out_dir.mkdir(parents=True, exist_ok=True)
    raw_bytes = base64.b64decode(audio_b64)
    ext = ".wav" if "wav" in audio_mime else ".mp3"
    raw_audio = out_dir / f"lyria_raw{ext}"
    raw_audio.write_bytes(raw_bytes)

    final_mp3 = out_dir / "song_master.mp3"
    if ext != ".mp3":
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(raw_audio), "-c:a", "libmp3lame", "-b:a", "192k", str(final_mp3)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    else:
        final_mp3.write_bytes(raw_bytes)

    raw_lrc = "\n".join(returned_texts).strip()
    if raw_lrc:
        (out_dir / "lyria_timestamps.txt").write_text(raw_lrc, encoding="utf-8")
    cues = parse_lyria_timestamps(raw_lrc)
    return final_mp3, cues


def _build_ken_burns_clip(image_path: Path, out_mp4: Path, dur_sec: float, width: int, height: int) -> Path:
    """Gera clipe Ken Burns suave como fallback opcional quando usuário opta por não pausar."""
    fps = 24
    frames = max(24, int(round(dur_sec * fps)))
    up_w, up_h = width * 2, height * 2
    vf = (
        f"scale={up_w}:{up_h}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={up_w}:{up_h},"
        f"zoompan=z='min(1.0+0.06*(on/{frames}),1.08)':"
        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps={fps},"
        f"format=yuv420p"
    )
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-y", "-loop", "1", "-i", str(image_path),
            "-vf", vf, "-t", f"{dur_sec:.3f}",
            "-an", "-c:v", "libx264", "-preset", "fast", "-crf", "20",
            str(out_mp4),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    return out_mp4


def _save_state(project_dir: Path, state: dict[str, Any]) -> None:
    state["updated_at"] = datetime.now(timezone.utc).isoformat()
    (project_dir / "project_state.json").write_text(
        json.dumps(state, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_musical_project(slug_or_dir: str | Path) -> dict[str, Any]:
    p = Path(slug_or_dir)
    if not p.is_dir():
        p = KIDS_PROJECTS_DIR / str(slug_or_dir)
    state_file = p / "project_state.json"
    if not state_file.is_file():
        raise FileNotFoundError(f"Projeto não encontrado: {state_file}")
    return json.loads(state_file.read_text(encoding="utf-8"))


def list_musical_projects(limit: int = 30) -> list[dict[str, Any]]:
    if not KIDS_PROJECTS_DIR.is_dir():
        return []
    projects: list[dict[str, Any]] = []
    for d in sorted(KIDS_PROJECTS_DIR.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
        st = d / "project_state.json"
        if d.is_dir() and st.is_file():
            try:
                data = json.loads(st.read_text(encoding="utf-8"))
                projects.append(data)
            except Exception:
                continue
        if len(projects) >= limit:
            break
    return projects


def create_musical_draft(
    input_mode: str = "idea",
    content: str = "",
    reference: str = "",
    custom_audio_path: str | Path | None = None,
    custom_lyrics: str = "",
    preset_id: str = "hybrid_standard",
    duration_target: int = 30,
    aspect_ratio: str = "both",
    characters: list[str] | None = None,
    allow_network_llm: bool = True,
    slug: str | None = None,
) -> dict[str, Any]:
    """
    Etapa 1 (100% grátis): cria rascunho em data/kids_projects/<slug>/project_state.json
    com roteiro, letra e estimativa exata de custo antes de qualquer API paga.
    """
    preset = get_musical_preset(preset_id)
    audio_str = str(custom_audio_path) if custom_audio_path else None
    script = generate_musical_kids_script(
        input_mode=input_mode,
        content=content,
        reference=reference,
        custom_audio_path=audio_str,
        custom_lyrics=custom_lyrics,
        duration_target=duration_target,
        aspect_ratio=aspect_ratio,
        characters=characters,
        allow_network=allow_network_llm,
    )

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    proj_slug = slug or f"{_slugify(script.title)}_{stamp}"
    proj_dir = KIDS_PROJECTS_DIR / proj_slug
    proj_dir.mkdir(parents=True, exist_ok=True)

    saved_custom_audio = ""
    if custom_audio_path and Path(custom_audio_path).is_file():
        dst_audio = proj_dir / f"user_audio{Path(custom_audio_path).suffix.lower() or '.mp3'}"
        shutil.copyfile(custom_audio_path, dst_audio)
        saved_custom_audio = str(dst_audio)

    cost = estimate_episode_cost(
        preset_id=preset.id,
        num_unique_scenes=script.unique_scene_count,
        duration_target=script.duration_target,
        has_custom_audio=bool(saved_custom_audio),
    )

    state: dict[str, Any] = {
        "slug": proj_slug,
        "project_dir": str(proj_dir),
        "status": "draft",
        "preset_id": preset.id,
        "aspect_ratio": script.aspect_ratio,
        "custom_audio_path": saved_custom_audio,
        "music_path": saved_custom_audio,
        "music_cues": [],
        "scene_images": {},
        "animated_clips": {},
        "outputs": {},
        "cost_estimate": cost,
        "script": script.to_dict(),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    _save_state(proj_dir, state)
    return state


def _conform_clip(src_mp4: Path, dst_mp4: Path, target_dur: float, width: int, height: int) -> float:
    src_dur = max(0.2, _ffprobe_duration(src_mp4))
    pts_factor = target_dur / src_dur
    vf = (
        f"setpts={pts_factor:.4f}*PTS,"
        f"fps=24,"
        f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={width}:{height},"
        f"unsharp=5:5:0.45:5:5:0.0,"
        f"format=yuv420p"
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(src_mp4),
            "-vf", vf, "-t", f"{target_dur:.3f}",
            "-an", "-c:v", "libx264", "-preset", "fast", "-crf", "19",
            str(dst_mp4),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    return _ffprobe_duration(dst_mp4)


def _assemble_format_video(
    ordered_clips: list[Path],
    scene_slots: list[float],
    audio_mp3: Path,
    ass_file: Path,
    out_mp4: Path,
    width: int,
    height: int,
    work_dir: Path,
) -> Path:
    xfade = 0.40 if len(ordered_clips) > 1 else 0.0
    norm_clips: list[Path] = []
    norm_durs: list[float] = []
    for idx, (clip, slot) in enumerate(zip(ordered_clips, scene_slots)):
        needed = slot + (xfade if idx < len(ordered_clips) - 1 else 0.20)
        norm_p = work_dir / f"norm_{width}x{height}_{idx+1:02d}.mp4"
        d = _conform_clip(clip, norm_p, needed, width, height)
        norm_clips.append(norm_p)
        norm_durs.append(d)

    inputs: list[str] = []
    for p in norm_clips:
        inputs.extend(["-i", str(p)])
    audio_idx = len(norm_clips)
    inputs.extend(["-i", str(audio_mp3)])

    ass_esc = str(ass_file.resolve()).replace("\\", "/").replace(":", r"\:")
    if len(norm_clips) == 1:
        total_v = norm_durs[0]
        v_chain = f"[0:v]ass='{ass_esc}',fade=t=out:st={max(0.5, total_v-0.45):.3f}:d=0.45[vout]"
    else:
        parts: list[str] = []
        offset = norm_durs[0] - xfade
        prev = "[0:v]"
        for i in range(1, len(norm_clips)):
            nxt = f"[{i}:v]"
            lbl = f"[vx{i}]" if i < len(norm_clips) - 1 else "[vmerged]"
            parts.append(f"{prev}{nxt}xfade=transition=fade:duration={xfade}:offset={offset:.3f}{lbl}")
            prev = lbl
            offset += norm_durs[i] - xfade
        total_v = sum(norm_durs) - xfade * (len(norm_clips) - 1)
        parts.append(f"[vmerged]ass='{ass_esc}',fade=t=out:st={max(0.5, total_v-0.45):.3f}:d=0.45[vout]")
        v_chain = ";".join(parts)

    audio_dur = _ffprobe_duration(audio_mp3)
    final_dur = min(audio_dur, total_v)
    fc = f"{v_chain};[{audio_idx}:a]afade=t=in:st=0:d=0.15,afade=t=out:st={max(0.5, final_dur-0.5):.3f}:d=0.5[aout]"

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", *inputs,
        "-filter_complex", fc,
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
        "-t", f"{final_dur:.3f}",
        str(out_mp4),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg falhou ({width}x{height}): {res.stderr[-500:]}")
    return out_mp4


def _build_default_cues_from_script(script: MusicalScript, total_dur: float, start_s: float, end_s: float) -> list[tuple[float, float, str]]:
    lines: list[str] = []
    for sc in script.scenes:
        lines.extend(sc.lyric_lines)
    if not lines:
        lines = [script.title]
    span = max(2.0, end_s - start_s)
    slot = span / len(lines)
    return [(start_s + i * slot, start_s + (i + 1) * slot - 0.05, ln) for i, ln in enumerate(lines)]


def render_musical_episode(
    slug_or_dir: str | Path,
    confirm_paid: bool = False,
    on_quota_exhausted: str = "pause",  # "pause" | "ken_burns"
    allow_network: bool = True,
    progress_cb: Callable[[str, dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """
    Etapa 2: executa música -> imagens -> animação HF ZeroGPU (resumível) -> Dual-Format FFmpeg.
    Bloqueia execução se custo > $0 e `confirm_paid=False`.
    """
    state = load_musical_project(slug_or_dir)
    proj_dir = Path(state["project_dir"])
    script = validate_musical_script(state["script"])
    preset = get_musical_preset(state.get("preset_id"))

    cached_imgs = len([k for k, v in state.get("scene_images", {}).items() if Path(v).is_file()])
    has_music = bool(state.get("music_path") and Path(state["music_path"]).is_file())
    cost = estimate_episode_cost(
        preset_id=preset.id,
        num_unique_scenes=script.unique_scene_count,
        duration_target=script.duration_target,
        has_custom_audio=bool(state.get("custom_audio_path")),
        cached_images_count=cached_imgs,
        has_cached_music=has_music,
    )
    state["cost_estimate"] = cost

    if cost["total_usd"] > 0 and not confirm_paid:
        raise PermissionError(
            f"Confirmação paga obrigatória: custo estimado de ${cost['total_usd']:.4f} "
            f"(~R$ {cost['total_brl']:.2f}). Passe confirm_paid=True / --confirm-paid para autorizar."
        )

    def _emit(msg: str) -> None:
        log.info(f"[Estúdio Kids:{state['slug']}] {msg}")
        if progress_cb:
            progress_cb(msg, state)

    eff_gemini_key = (GEMINI_KIDS_API_KEY or GEMINI_API_KEY or "").strip()

    # 1. Música (Lyria 3 ou áudio do usuário já salvo)
    if not has_music:
        if preset.music_provider == "user_audio":
            raise FileNotFoundError(
                "Preset '100% Grátis (Upload MP3)' exige um arquivo MP3/WAV enviado no campo 'Arquivo de Áudio' (ou troque para Híbrido Padrão/Econômico)."
            )
        model_id, _ = select_lyria_model(script.duration_target)
        _emit(f"Gerando música cantada via {model_id}...")
        song_mp3, cues = generate_lyria_kids_song(
            style_prompt=script.music_style_prompt,
            lyrics_text=script.lyrics_text,
            model_id=model_id,
            api_key=eff_gemini_key,
            out_dir=proj_dir,
        )
        state["music_path"] = str(song_mp3)
        state["music_cues"] = [list(c) for c in cues]
        _save_state(proj_dir, state)
    else:
        song_mp3 = Path(state["music_path"])

    song_dur = _ffprobe_duration(song_mp3)
    cues = [tuple(c) for c in (state.get("music_cues") or [])]
    if not cues:
        s0, s1 = _detect_audio_energy_window(song_mp3, song_dur)
        cues = _build_default_cues_from_script(script, song_dur, s0, s1)
        state["music_cues"] = [list(c) for c in cues]
        _save_state(proj_dir, state)

    # 2. Imagens das cenas únicas (16:9 center-safe quando aspect='both' ou '16:9')
    img_ar = "16:9" if script.aspect_ratio in ("both", "16:9") else "9:16"
    cache_dir = proj_dir / "scenes_img"
    for sc in script.scenes:
        if sc.reuse_scene_from is not None:
            continue
        key = str(sc.n)
        existing_img = state["scene_images"].get(key)
        if existing_img and Path(existing_img).is_file():
            continue
        _emit(f"Gerando ilustração da cena {sc.n} ({img_ar})...")
        place = get_place(sc.location) or infer_place_for_passage(script.reference, " ".join(sc.lyric_lines))
        prompt, _ = build_scene_prompt(
            sc, style=script.style, place=place, jesus_policy=STORY_JESUS_POLICY, aspect_ratio=img_ar
        )
        img_p, _prov = render_scene_image(
            prompt=prompt,
            cache_key=f"{state['slug']}_sc{sc.n}_{img_ar}",
            cache_dir=cache_dir,
            allow_network=allow_network,
            allow_placeholder_fallback=True,
            mood=sc.mood,
            scene_number=sc.n,
            gemini_api_key=eff_gemini_key,
            aspect_ratio=img_ar,
            image_provider=preset.image_provider,
        )
        state["scene_images"][key] = str(img_p)
        _save_state(proj_dir, state)

    # 3. Animação das cenas únicas via HF ZeroGPU (com pausa/retomada automática)
    anim_dir = proj_dir / "scenes_anim"
    quota_hit_any = False
    for sc in script.scenes:
        if sc.reuse_scene_from is not None:
            continue
        key = str(sc.n)
        existing_anim = state["animated_clips"].get(key)
        if existing_anim and Path(existing_anim).is_file():
            continue

        img_p = Path(state["scene_images"][key])
        if allow_network and not quota_hit_any:
            _emit(f"Animando cena {sc.n} via HF ZeroGPU Wan 2.2 ({img_ar})...")
            mp4, quota_hit = animate_image_hf_i2v(
                image_path=img_p,
                prompt_hint=sc.visual_en,
                cache_dir=anim_dir,
                aspect_ratio=img_ar,
                allow_anonymous_fallback=True,
            )
            if mp4 and mp4.is_file():
                state["animated_clips"][key] = str(mp4)
                _save_state(proj_dir, state)
                continue
            if quota_hit:
                quota_hit_any = True

        if on_quota_exhausted == "pause" and allow_network:
            state["status"] = "paused_waiting_quota"
            _save_state(proj_dir, state)
            _emit(f"Cota HF ZeroGPU esgotada na cena {sc.n}. Estado salvo para retomar depois.")
            return state

        # Fallback Ken Burns se permitido ou offline
        _emit(f"Gerando movimento Ken Burns suave na cena {sc.n}...")
        kw, kh = (1280, 720) if img_ar == "16:9" else (720, 1280)
        kb_mp4 = anim_dir / f"kb_scene_{sc.n:02d}.mp4"
        _build_ken_burns_clip(img_p, kb_mp4, max(4.0, sc.seconds), kw, kh)
        state["animated_clips"][key] = str(kb_mp4)
        _save_state(proj_dir, state)

    # 4. Montagem Dual-Format (Master 16:9 + Derivado 9:16 + Short 30s do refrão)
    ordered_clips: list[Path] = []
    for sc in script.scenes:
        src_n = sc.reuse_scene_from if sc.reuse_scene_from is not None else sc.n
        ordered_clips.append(Path(state["animated_clips"][str(src_n)]))

    raw_total = sum(sc.seconds for sc in script.scenes) or song_dur
    scene_slots = [max(3.0, (sc.seconds / raw_total) * song_dur) for sc in script.scenes]

    work_dir = proj_dir / "_work"
    work_dir.mkdir(parents=True, exist_ok=True)
    outputs: dict[str, str] = {}

    formats_to_render = (
        [("16x9", 1920, 1080), ("9x16", 1080, 1920)]
        if script.aspect_ratio == "both"
        else ([("16x9", 1920, 1080)] if script.aspect_ratio == "16:9" else [("9x16", 1080, 1920)])
    )

    for tag, w, h in formats_to_render:
        _emit(f"Montando vídeo {tag} ({w}x{h}) com legendas Sing-Along...")
        ass_p = build_singalong_ass(work_dir / f"subs_{tag}.ass", script.title, cues, width=w, height=h)
        out_p = OUTPUT_VIDEOS / f"kids_{state['slug']}_{tag}.mp4"
        _assemble_format_video(ordered_clips, scene_slots, song_mp3, ass_p, out_p, w, h, work_dir)
        outputs[tag] = str(out_p)

    # Short 30s do refrão quando duração > 40s e formato vertical estiver habilitado
    if song_dur > 40.0 and "9x16" in outputs:
        _emit("Exportando corte Short 30s do refrão (9:16)...")
        chorus_start = 0.0
        acc = 0.0
        for sc, slot in zip(script.scenes, scene_slots):
            if sc.is_chorus:
                chorus_start = acc
                break
            acc += slot
        short_len = min(30.0, max(15.0, song_dur - chorus_start))
        short_out = OUTPUT_VIDEOS / f"kids_{state['slug']}_short_30s.mp4"
        subprocess.run(
            [
                "ffmpeg", "-y", "-ss", f"{chorus_start:.2f}", "-i", outputs["9x16"],
                "-t", f"{short_len:.2f}", "-c", "copy", str(short_out),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        outputs["short_30s"] = str(short_out)

    state["outputs"] = outputs
    state["status"] = "completed"
    _save_state(proj_dir, state)
    _emit("Episódio musical concluído com sucesso!")
    return state
