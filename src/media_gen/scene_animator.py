"""
src/media_gen/scene_animator.py
-------------------------------
Motor híbrido gratuito de animação em tela cheia (9:16):
- Tier A (Nuvem gratuita): HuggingFace ZeroGPU Gradio 5 REST API (Wan 2.2 Lightning / LTX-Video)
  usando apenas `requests` + cache local de MP4 em data/scenes_video_cache.
- Tier B (Local CPU): loop contínuo de partículas douradas + raios celestiais em data/vfx
  e coreografia 2.5D variada de câmera (fallback 100% resiliente quando a cota gratuita esgota).
"""
from __future__ import annotations

import hashlib
import io
import json
import math
from pathlib import Path
import subprocess
import time
from typing import Any

import numpy as np
from PIL import Image
import requests

from config.settings import (
    AI_I2V_MAX_CLIPS_PER_VIDEO,
    AI_I2V_TIMEOUT_SEC,
    ENABLE_AI_I2V,
    HUGGINGFACE_API_TOKEN,
    ROOT_DIR,
)
from src.utils.logger import get_logger

log = get_logger(__name__)

SCENES_VIDEO_CACHE_DIR = ROOT_DIR / "data" / "scenes_video_cache"
VFX_DIR = ROOT_DIR / "data" / "vfx"

DEFAULT_HF_I2V_PROVIDERS: tuple[dict[str, str], ...] = (
    {
        "name": "wan22_lightning",
        "host": "https://saravutw-wan2-2-i2v-lightning-4-8step-custom.hf.space",
        "endpoint": "/generate_video",
    },
    {
        "name": "wan22_pro",
        "host": "https://prashant-ai-ml-wan-2-2-pro-superb.hf.space",
        "endpoint": "/generate_video",
    },
    {
        "name": "ltx_video_distilled",
        "host": "https://lightricks-ltx-video-distilled.hf.space",
        "endpoint": "/text_to_video",
    },
)

DEFAULT_I2V_NEGATIVE_PROMPT = (
    "tongue, visible tongue, split tongue, forked tongue, open mouth distortion, weird teeth, "
    "deformed muzzle, deformed face, extra limbs, extra fingers, blurry, low quality, chaotic, "
    "deformed, watermark, text, letters, shaky camera, morphing, flickering"
)

CAMERA_MOTIONS: tuple[str, ...] = (
    "zoom_in",
    "pan_left",
    "zoom_out",
    "pan_right",
    "tilt_up",
    "zoom_in_diag",
)


def _is_quota_or_rate_error(text: str, status_code: int = 0) -> bool:
    if status_code in (429, 402):
        return True
    low = (text or "").lower()
    return any(
        k in low
        for k in (
            "zerogpu",
            "gpu quota",
            "quota exceeded",
            "daily quota",
            "rate limit",
            "too many requests",
            "exceeded your",
        )
    )


def _prepare_i2v_upload_bytes(
    image_path: Path,
    aspect_ratio: str = "9:16",
    target_w: int | None = None,
    target_h: int | None = None,
) -> bytes:
    """Redimensiona imagem limpa para 9:16 (480x832) ou 16:9 (832x480) divisível por 16 antes do upload I2V."""
    from PIL import ImageOps

    ar_norm = (aspect_ratio or "9:16").strip().lower()
    if target_w is None or target_h is None:
        if ar_norm in ("16:9", "both"):
            target_w, target_h = 832, 480
        else:
            target_w, target_h = 480, 832

    with Image.open(image_path) as im:
        rgb = im.convert("RGB")
        fitted = ImageOps.fit(rgb, (target_w, target_h), method=Image.Resampling.LANCZOS, centering=(0.5, 0.40))
        buf = io.BytesIO()
        fitted.save(buf, format="JPEG", quality=92)
        return buf.getvalue()


def _prepare_portrait_upload_bytes(image_path: Path, target_w: int = 480, target_h: int = 832) -> bytes:
    return _prepare_i2v_upload_bytes(image_path, aspect_ratio="9:16", target_w=target_w, target_h=target_h)


def _normalize_hf_file_url(url: str) -> str:
    if "/g/gradio_api/file=" in url:
        return url.replace("/g/gradio_api/file=", "/gradio_api/file=")
    return url


def _extract_video_url_from_gradio_output(payload: Any, host: str) -> str | None:
    """Extrai URL de download do MP4 a partir da lista de retorno de um Space Gradio 5."""
    items = payload if isinstance(payload, list) else [payload]
    for item in items:
        if isinstance(item, dict):
            inner = item.get("video") if isinstance(item.get("video"), dict) else item
            url = inner.get("url")
            if isinstance(url, str) and url.startswith("http"):
                return _normalize_hf_file_url(url)
            path_val = inner.get("path")
            if isinstance(path_val, str) and path_val:
                return f"{host.rstrip('/')}/gradio_api/file={path_val}"
        elif isinstance(item, str):
            if item.startswith("http"):
                return _normalize_hf_file_url(item)
            if item.endswith(".mp4") or "/tmp/gradio/" in item:
                return f"{host.rstrip('/')}/gradio_api/file={item}"
    return None


def _build_gradio_i2v_payload(
    provider_name: str,
    uploaded_path: str,
    motion_prompt: str,
    seed: int,
    steps: int = 8,
    quality: int = 7,
) -> list[Any]:
    if provider_name in ("wan22_lightning", "wan22_pro"):
        safe_mode = provider_name == "wan22_pro"
        return [
            {"path": uploaded_path, "meta": {"_type": "gradio.FileData"}},
            None,
            motion_prompt,
            steps,
            DEFAULT_I2V_NEGATIVE_PROMPT,
            5.0,
            1,
            1,
            seed,
            False,
            quality,
            "UniPCMultistep",
            3.0,
            16,
            safe_mode,
            True,
        ]
    # ltx_video_distilled (/text_to_video em modo image-to-video)
    return [
        motion_prompt,
        "worst quality, inconsistent motion, blurry, jittery, distorted, text, watermark, extra limbs",
        uploaded_path,
        None,
        768,
        448,
        "image-to-video",
        3,
        9,
        seed,
        False,
        1,
        True,
    ]


def _call_hf_gradio_space_i2v(
    provider: dict[str, str],
    image_bytes: bytes,
    motion_prompt: str,
    seed: int,
    out_mp4: Path,
    timeout_sec: int,
    hf_token: str = "",
) -> tuple[Path | None, bool]:
    """
    Executa Image-to-Video via Gradio 5 REST API (upload -> call -> SSE -> download).
    Retorna (caminho_mp4_ou_None, quota_exhausted).
    """
    host = provider["host"].rstrip("/")
    endpoint = provider["endpoint"]
    name = provider["name"]
    headers = {"Authorization": f"Bearer {hf_token}"} if hf_token else {}
    deadline = time.monotonic() + max(15, int(timeout_sec))

    try:
        # 1. Upload da imagem
        up_resp = requests.post(
            f"{host}/gradio_api/upload",
            headers=headers,
            files={"files": ("scene.jpg", image_bytes, "image/jpeg")},
            timeout=min(25, max(10, int(deadline - time.monotonic()))),
        )
        if up_resp.status_code != 200:
            quota = _is_quota_or_rate_error(up_resp.text, up_resp.status_code)
            log.warning(f"I2V [{name}] upload HTTP {up_resp.status_code}: {up_resp.text[:160]}")
            return None, quota

        uploaded = up_resp.json()
        if not isinstance(uploaded, list) or not uploaded:
            log.warning(f"I2V [{name}] resposta inesperada no upload: {str(uploaded)[:160]}")
            return None, False
        uploaded_path = str(uploaded[0])

        # 2. Inicia job assíncrono Gradio 5
        payload_data = _build_gradio_i2v_payload(name, uploaded_path, motion_prompt, seed)
        call_resp = requests.post(
            f"{host}/gradio_api/call{endpoint}",
            headers={**headers, "Content-Type": "application/json"},
            json={"data": payload_data},
            timeout=min(25, max(10, int(deadline - time.monotonic()))),
        )
        if call_resp.status_code != 200:
            quota = _is_quota_or_rate_error(call_resp.text, call_resp.status_code)
            log.warning(f"I2V [{name}] call HTTP {call_resp.status_code}: {call_resp.text[:160]}")
            return None, quota

        event_id = call_resp.json().get("event_id")
        if not event_id:
            log.warning(f"I2V [{name}] sem event_id na resposta.")
            return None, False

        # 3. Consome stream SSE até completar ou atingir timeout
        remaining = max(10, int(deadline - time.monotonic()))
        sse_resp = requests.get(
            f"{host}/gradio_api/call{endpoint}/{event_id}",
            headers=headers,
            stream=True,
            timeout=(15, remaining),
        )
        if sse_resp.status_code != 200:
            quota = _is_quota_or_rate_error(sse_resp.text, sse_resp.status_code)
            log.warning(f"I2V [{name}] SSE HTTP {sse_resp.status_code}: {sse_resp.text[:160]}")
            return None, quota

        cur_event = ""
        video_url: str | None = None
        for raw_line in sse_resp.iter_lines(decode_unicode=True):
            if time.monotonic() > deadline:
                log.warning(f"I2V [{name}] timeout de {timeout_sec}s excedido durante SSE.")
                return None, False
            if not raw_line:
                continue
            line = raw_line.strip()
            if line.startswith("event:"):
                cur_event = line.split(":", 1)[1].strip().lower()
            elif line.startswith("data:"):
                data_str = line.split(":", 1)[1].strip()
                if cur_event == "error":
                    quota = _is_quota_or_rate_error(data_str)
                    log.warning(f"I2V [{name}] erro no Space: {data_str[:220]}")
                    return None, quota
                if cur_event == "complete":
                    try:
                        parsed = json.loads(data_str)
                        video_url = _extract_video_url_from_gradio_output(parsed, host)
                    except Exception as exc:
                        log.warning(f"I2V [{name}] falha ao ler JSON complete: {exc}")
                    break

        if not video_url:
            log.warning(f"I2V [{name}] concluiu sem URL de vídeo.")
            return None, False

        # 4. Baixa o MP4 gerado para cache local validando assinatura ftyp
        dl_resp = requests.get(video_url, headers=headers, timeout=45)
        if dl_resp.status_code == 200 and len(dl_resp.content) > 20000 and b"ftyp" in dl_resp.content[:64]:
            out_mp4.parent.mkdir(parents=True, exist_ok=True)
            tmp_mp4 = out_mp4.with_suffix(".tmp.mp4")
            tmp_mp4.write_bytes(dl_resp.content)
            tmp_mp4.replace(out_mp4)
            log.info(f"I2V [{name}] clipe animado gerado com sucesso: {out_mp4.name} ({len(dl_resp.content) // 1024} KB)")
            return out_mp4, False

        log.warning(f"I2V [{name}] download do vídeo falhou (HTTP {dl_resp.status_code}, {len(dl_resp.content)} bytes).")
        return None, False
    except requests.Timeout:
        log.warning(f"I2V [{name}] timeout de rede ({timeout_sec}s).")
        return None, False
    except Exception as exc:
        quota = _is_quota_or_rate_error(str(exc))
        log.warning(f"I2V [{name}] exceção: {exc}")
        return None, quota


def animate_image_hf_i2v(
    image_path: Path,
    prompt_hint: str = "",
    cache_dir: Path | None = None,
    timeout_sec: int | None = None,
    providers: tuple[dict[str, str], ...] = DEFAULT_HF_I2V_PROVIDERS,
    hf_token: str | None = None,
    aspect_ratio: str = "9:16",
    allow_anonymous_fallback: bool = False,
) -> tuple[Path | None, bool]:
    """
    Converte uma imagem limpa em clipe MP4 animado via HF ZeroGPU (com cache local).
    Retorna (mp4_path_ou_None, quota_exhausted).
    """
    if not image_path or not Path(image_path).is_file():
        return None, False

    eff_cache = cache_dir or SCENES_VIDEO_CACHE_DIR
    eff_cache.mkdir(parents=True, exist_ok=True)

    motion_prompt = (
        "stylized 3D animated film aesthetic, gentle natural breathing and subtle expressive head and hand movement, "
        "robes softly moving in warm breeze, glowing golden volumetric light rays floating dust motes, smooth slow camera drift, "
        "high quality, stable faces, no text"
    )
    if prompt_hint:
        motion_prompt = f"{prompt_hint.strip()[:160]}, {motion_prompt}"

    ar_norm = "16:9" if (aspect_ratio or "").strip().lower() in ("16:9", "both") else "9:16"
    # Chave de cache baseada no conteúdo real da imagem + orientação + prompt de movimento
    img_bytes_raw = Path(image_path).read_bytes()
    h = hashlib.md5(img_bytes_raw + f"{ar_norm}|{motion_prompt}".encode("utf-8")).hexdigest()[:16]
    cached_mp4 = eff_cache / f"i2v_{h}.mp4"
    if cached_mp4.is_file() and cached_mp4.stat().st_size > 20000:
        log.info(f"I2V cache hit: {cached_mp4.name}")
        return cached_mp4, False

    eff_token = HUGGINGFACE_API_TOKEN if hf_token is None else hf_token
    eff_timeout = timeout_sec if timeout_sec is not None else AI_I2V_TIMEOUT_SEC
    seed = int(h[:8], 16) % 2147483647

    try:
        upload_bytes = _prepare_i2v_upload_bytes(Path(image_path), aspect_ratio=ar_norm)
    except Exception as exc:
        log.warning(f"Falha ao preparar imagem para I2V ({exc}).")
        return None, False

    token_attempts = [eff_token]
    if allow_anonymous_fallback and eff_token:
        token_attempts.append("")

    any_quota_error = False
    for tok in token_attempts:
        for provider in providers:
            mp4, quota_hit = _call_hf_gradio_space_i2v(
                provider=provider,
                image_bytes=upload_bytes,
                motion_prompt=motion_prompt,
                seed=seed,
                out_mp4=cached_mp4,
                timeout_sec=eff_timeout,
                hf_token=tok,
            )
            if mp4 and mp4.is_file():
                return mp4, False
            if quota_hit:
                any_quota_error = True
                break

    return None, any_quota_error


def animate_image_gemini_omni(
    image_path: Path,
    motion_prompt: str,
    duration_seconds: int = 5,
    api_key: str | None = None,
    cache_dir: Path | None = None,
    resolution: str = "720p",
    model_id: str = "gemini-omni-flash-preview",
) -> Path | None:
    """
    Anima uma imagem 9:16 em clipe MP4 real com áudio ambiente nativo usando Gemini Omni Flash.
    Retorna o Path do MP4 em cache ou None em caso de erro.
    """
    eff_key = (api_key or "").strip()
    if not eff_key or not image_path or not Path(image_path).is_file():
        return None

    dur_sec = max(3, min(15, int(round(duration_seconds or 5))))
    eff_cache = cache_dir or SCENES_VIDEO_CACHE_DIR
    eff_cache.mkdir(parents=True, exist_ok=True)

    img_bytes = Path(image_path).read_bytes()
    h = hashlib.md5(img_bytes + f"{motion_prompt}|{dur_sec}|{resolution}|{model_id}".encode("utf-8")).hexdigest()[:16]
    cached_mp4 = eff_cache / f"omni_{h}.mp4"
    if cached_mp4.is_file() and cached_mp4.stat().st_size > 20000:
        log.info(f"Gemini Omni cache hit: {cached_mp4.name}")
        return cached_mp4

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=eff_key, http_options=types.HttpOptions(timeout=300 * 1000))
        uploaded = client.files.upload(file=str(image_path))
        for _ in range(30):
            state_name = getattr(getattr(uploaded, "state", None), "name", str(getattr(uploaded, "state", "")))
            if state_name == "ACTIVE":
                break
            if state_name == "FAILED":
                log.warning("Gemini Omni upload falhou (state=FAILED).")
                return None
            time.sleep(1.5)
            uploaded = client.files.get(name=uploaded.name)

        mime = getattr(uploaded, "mime_type", None) or "image/jpeg"
        uri = getattr(uploaded, "uri", None)
        if not uri:
            return None

        full_prompt = (motion_prompt or "").strip()
        if "starting frame" not in full_prompt.lower():
            full_prompt = f"{full_prompt}. Use this image as the starting frame."

        interaction = client.interactions.create(
            model=model_id,
            input=[
                {"type": "image", "uri": uri, "mime_type": mime},
                {"type": "text", "text": full_prompt},
            ],
            response_format={
                "type": "video",
                "delivery": "uri",
                "aspect_ratio": "9:16",
                "duration": f"{dur_sec}s",
                "resolution": resolution,
            },
        )
        out_video = getattr(interaction, "output_video", None)
        out_uri = getattr(out_video, "uri", None) if out_video else None
        if not out_uri:
            log.warning("Gemini Omni não retornou output_video.uri.")
            return None

        video_bytes = client.files.download(file=out_uri)
        if isinstance(video_bytes, (bytes, bytearray)) and len(video_bytes) > 10000:
            cached_mp4.write_bytes(bytes(video_bytes))
            log.info(f"Cena animada via Gemini Omni Flash: {cached_mp4.name} ({dur_sec}s)")
            return cached_mp4
        return None
    except Exception as exc:
        log.warning(f"Falha ao animar cena via Gemini Omni Flash: {str(exc)[:220]}")
        return None


def get_or_create_particles_overlay(
    vfx_dir: Path | None = None,
    width: int = 1080,
    height: int = 1920,
    duration_sec: int = 6,
    fps: int = 24,
) -> Path | None:
    """
    Gera (uma única vez) e cacheia um loop contínuo de 6s com partículas douradas ascendentes
    e raios de luz celestiais sobre fundo preto puro (para composição `blend=screen` no FFmpeg).
    """
    target_dir = vfx_dir or VFX_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    out_mp4 = target_dir / f"celestial_particles_{width}x{height}_{duration_sec}s.mp4"
    if out_mp4.is_file() and out_mp4.stat().st_size > 15000:
        return out_mp4

    # Renderiza em meia resolução (540x960) para velocidade na CPU + bokeh suave e escala via FFmpeg
    rw, rh = max(180, width // 2), max(320, height // 2)
    total_frames = max(24, duration_sec * fps)

    rng = np.random.default_rng(42)
    num_particles = 58
    p_x0 = rng.uniform(0.04, 0.96, num_particles) * rw
    p_y0 = rng.uniform(0.0, 1.0, num_particles) * rh
    p_speed_cycles = rng.choice([1.0, 1.0, 2.0], size=num_particles)  # ciclos verticais inteiros p/ loop perfeito
    p_radius = rng.uniform(2.5, 9.5, num_particles)
    p_sway_amp = rng.uniform(6.0, 22.0, num_particles)
    p_phase = rng.uniform(0.0, 2.0 * math.pi, num_particles)
    p_twinkle_freq = rng.choice([1.0, 2.0, 3.0], size=num_particles)
    p_bright = rng.uniform(0.45, 1.0, num_particles)

    # Mapa estático suave de feixes de luz celestiais vindos do topo central
    yy, xx = np.mgrid[0:rh, 0:rw].astype(np.float32)
    nx = (xx - rw * 0.5) / float(rw)
    ny = (yy + rh * 0.08) / float(rh)
    angle = np.arctan2(nx, np.maximum(ny, 0.05))
    dist_fade = np.clip(1.0 - (yy / (rh * 0.82)), 0.0, 1.0) ** 1.65
    ray1 = np.exp(-((angle + 0.24) / 0.11) ** 2) * dist_fade
    ray2 = np.exp(-((angle - 0.02) / 0.14) ** 2) * dist_fade
    ray3 = np.exp(-((angle - 0.28) / 0.11) ** 2) * dist_fade

    # Pré-calcula sprites circulares gaussianos por partícula
    particle_stamps: list[tuple[np.ndarray, int]] = []
    for r in p_radius:
        rad = max(3, int(math.ceil(r * 2.2)))
        gy, gx = np.mgrid[-rad : rad + 1, -rad : rad + 1].astype(np.float32)
        g = np.exp(-(gx * gx + gy * gy) / (2.0 * (r * 0.68) ** 2))
        particle_stamps.append((g, rad))

    tmp_mp4 = out_mp4.with_suffix(".tmp.mp4")
    cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", f"{rw}x{rh}",
        "-r", str(fps),
        "-i", "-",
        "-vf", f"scale={width}:{height}:flags=bilinear",
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "22",
        "-pix_fmt", "yuv420p",
        str(tmp_mp4),
    ]

    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        assert proc.stdin is not None
        for f_idx in range(total_frames):
            t = f_idx / float(total_frames)
            theta = 2.0 * math.pi * t

            # Feixes de luz respirando suavemente em ciclo perfeito
            i1 = 0.11 + 0.05 * math.sin(theta)
            i2 = 0.14 + 0.06 * math.sin(theta + 2.1)
            i3 = 0.10 + 0.05 * math.sin(theta + 4.2)
            glow = (ray1 * i1 + ray2 * i2 + ray3 * i3).astype(np.float32)

            # Partículas douradas flutuando para cima em loop perfeito
            for idx in range(num_particles):
                cx = int(round((p_x0[idx] + p_sway_amp[idx] * math.sin(theta + p_phase[idx])) % rw))
                cy = int(round((p_y0[idx] - t * p_speed_cycles[idx] * rh) % rh))
                twinkle = p_bright[idx] * (0.55 + 0.45 * math.sin(theta * p_twinkle_freq[idx] + p_phase[idx]))
                stamp, rad = particle_stamps[idx]

                y1, y2 = max(0, cy - rad), min(rh, cy + rad + 1)
                x1, x2 = max(0, cx - rad), min(rw, cx + rad + 1)
                sy1, sy2 = y1 - (cy - rad), rad + (y2 - cy)
                sx1, sx2 = x1 - (cx - rad), rad + (x2 - cx)
                if y2 > y1 and x2 > x1:
                    glow[y1:y2, x1:x2] += stamp[sy1:sy2, sx1:sx2] * twinkle

            glow = np.clip(glow, 0.0, 1.0)
            frame = np.empty((rh, rw, 3), dtype=np.uint8)
            frame[:, :, 0] = (glow * 255.0).astype(np.uint8)
            frame[:, :, 1] = (glow * 222.0).astype(np.uint8)
            frame[:, :, 2] = (glow * 138.0).astype(np.uint8)
            proc.stdin.write(frame.tobytes())

        proc.stdin.close()
        _, stderr_bytes = proc.communicate(timeout=60)
        if proc.returncode == 0 and tmp_mp4.is_file() and tmp_mp4.stat().st_size > 15000:
            tmp_mp4.replace(out_mp4)
            log.info(f"Loop VFX de partículas celestiais gerado e cacheado: {out_mp4.name}")
            return out_mp4
        log.warning(f"Falha ao gerar loop VFX ({stderr_bytes.decode(errors='ignore')[:200]}).")
    except Exception as exc:
        log.warning(f"Exceção ao gerar loop VFX de partículas: {exc}")
    finally:
        if tmp_mp4.exists():
            try:
                tmp_mp4.unlink()
            except Exception:
                pass
    return None


def prepare_animated_scene_assets(
    raw_scenes: list[Path],
    prompt_hint: str = "",
    enable_ai_i2v: bool | None = None,
    max_ai_clips: int | None = None,
    allow_network: bool = True,
    cache_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """
    Prepara lista de ativos por cena para o motor de vídeo animado:
    - Tenta gerar clipes AI Image-to-Video (HF ZeroGPU) para até `max_ai_clips` cenas prioritárias.
    - Para cenas excedentes ou se a cota ZeroGPU acabar, retorna o ativo 2.5D local com coreografia variada.
    """
    valid_scenes = [Path(p) for p in raw_scenes if p and Path(p).is_file()]
    if not valid_scenes:
        return []

    use_i2v = ENABLE_AI_I2V if enable_ai_i2v is None else bool(enable_ai_i2v)
    budget = AI_I2V_MAX_CLIPS_PER_VIDEO if max_ai_clips is None else max(0, int(max_ai_clips))

    assets: list[dict[str, Any]] = []
    ai_generated = 0
    quota_exhausted = False

    for idx, img_path in enumerate(valid_scenes):
        motion = CAMERA_MOTIONS[idx % len(CAMERA_MOTIONS)]
        if use_i2v and allow_network and not quota_exhausted and ai_generated < budget:
            mp4_path, quota_hit = animate_image_hf_i2v(
                img_path,
                prompt_hint=prompt_hint,
                cache_dir=cache_dir,
            )
            if mp4_path and mp4_path.is_file():
                assets.append({"type": "video", "path": mp4_path, "motion": motion, "source_image": img_path})
                ai_generated += 1
                continue
            if quota_hit:
                quota_exhausted = True
                log.info("Cota gratuita ZeroGPU atingida; cenas restantes usarão motor 2.5D Vivo local.")

        assets.append({"type": "image", "path": img_path, "motion": motion, "source_image": img_path})

    log.info(
        f"Ativos de cena preparados: {len(assets)} cenas ({ai_generated} vídeo IA + {len(assets) - ai_generated} 2.5D Vivo)."
    )
    return assets
