"""
src/media_gen/avatar_builder.py
-------------------------------
Gera e anima personagens 3D (Mascote Fixo ou Personagem em 1ª Pessoa)
sincronizados com a voz do Edge-TTS de forma 100% gratuita na CPU (Pillow + FFmpeg).
"""
from __future__ import annotations

from array import array
from collections import deque
import hashlib
import math
from pathlib import Path
import re
import subprocess
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from config.settings import AVATAR_PRESENTATION_MODE, NARRATOR_STYLE, ROOT_DIR
from src.collector.backgrounds import (
    _try_generate_cloudflare_flux,
    _try_generate_huggingface_flux,
)
from src.utils.logger import get_logger

log = get_logger(__name__)

AVATAR_CACHE_DIR = ROOT_DIR / "data" / "avatars" / "cache"
VALID_NARRATOR_STYLES = ("classic", "mascot", "first_person")


def resolve_narrator_style(
    style: str | None = None,
    post_id: int | None = None,
    reference: str = "",
) -> str:
    """Resolve o estilo de narrador efetivo ('classic', 'mascot' ou 'first_person')."""
    eff = (style or NARRATOR_STYLE or "auto").strip().lower()
    if eff in VALID_NARRATOR_STYLES:
        return eff

    # Modo 'auto' (alternado): ímpar -> 1ª pessoa, par -> mascote fixo
    if post_id is not None:
        return "first_person" if (int(post_id) % 2 == 1) else "mascot"

    digest = hashlib.md5((reference or "bible-reels").encode("utf-8")).hexdigest()
    return "first_person" if (int(digest[:8], 16) % 2 == 1) else "mascot"


def _detect_evangelist(reference: str, channel_niche: str = "catholic") -> str:
    low = (reference or "").lower()
    is_gospel = (channel_niche or "").lower().strip() == "gospel"
    prefix = "" if is_gospel else "São "
    title_suffix = "Evangelista " if is_gospel else ""

    if "lc" in low or "lucas" in low:
        return f"{title_suffix}Lucas" if is_gospel else "São Lucas"
    if "mc" in low or "marcos" in low:
        return f"{title_suffix}Marcos" if is_gospel else "São Marcos"
    if "jo" in low or "joão" in low or "joao" in low:
        return f"{title_suffix}João" if is_gospel else "São João"
    if "mt" in low or "mateus" in low:
        return f"{title_suffix}Mateus" if is_gospel else "São Mateus"
    return f"{title_suffix}Lucas" if is_gospel else "São Lucas"


def resolve_character_identity(
    content_type: str,
    reference: str,
    narrator_style: str,
    channel_niche: str = "catholic",
) -> dict[str, str]:
    """Define identidade, prompt 3D estilizado e estilo de cena para o personagem narrador."""
    ctype = (content_type or "").strip().lower()
    ref = (reference or "").strip()
    ref_low = ref.lower()
    is_gospel = (channel_niche or "").lower().strip() == "gospel"

    mascot_identity = {
        "slug": "mascot_friar_lucas",
        "cutout_slug": "mascot_friar_lucas_cutout",
        "display_name": "Frei Lucas",
        "role": "mascot",
        "avatar_prompt": (
            "stylized 3D animated film aesthetic portrait of a friendly young Catholic Franciscan friar monk "
            "wearing brown habit, warm gentle smile, expressive eyes looking at camera, "
            "centered head and shoulders portrait, golden sacred rim lighting, dark sanctuary background, 8k"
        ),
        "cutout_prompt": (
            "stylized 3D animated film aesthetic upper-body bust portrait of a friendly young Catholic Franciscan friar monk "
            "wearing brown habit, warm gentle smile, expressive eyes looking forward, centered head and shoulders, "
            "isolated on a completely plain uniform solid dark navy blue studio background, no candles, no objects, "
            "clean sharp silhouette edges, warm soft golden rim light on hair and shoulders, 8k"
        ),
        "scene_style_prefix": (
            "stylized 3D animated film aesthetic, sacred cinematic biblical scene, warm golden divine lighting"
        ),
    }

    gospel_mascot_identity = {
        "slug": "mascot_gospel_davi",
        "cutout_slug": "mascot_gospel_davi_cutout",
        "display_name": "Mentor Davi",
        "role": "mascot",
        "avatar_prompt": (
            "stylized 3D animated film aesthetic portrait of a friendly young evangelical Christian mentor and pastor, "
            "around 32 years old, neat short modern hair and well-groomed short beard, warm gentle closed-mouth smile, "
            "expressive bright eyes looking at camera, wearing modern navy blue buttoned shirt with light beige casual blazer, "
            "no clerical collar, no cross necklace, centered head and shoulders portrait, warm golden morning light, "
            "dark soft modern study background, 8k"
        ),
        "cutout_prompt": (
            "stylized 3D animated film aesthetic upper-body bust portrait of a friendly young evangelical Christian mentor and pastor, "
            "around 32 years old, neat short hair and well-groomed short beard, warm gentle closed-mouth smile, expressive eyes looking forward, "
            "wearing modern navy blue buttoned shirt with light beige casual blazer, no clerical collar, no cross, no rosary, "
            "centered head and shoulders, isolated on a completely plain uniform solid dark navy blue studio background, "
            "no candles, no objects, clean sharp silhouette edges, soft golden rim light on hair and shoulders, 8k"
        ),
        "scene_style_prefix": (
            "stylized 3D animated film aesthetic, majestic peaceful biblical nature, golden morning rays, inspirational serene atmosphere"
        ),
    }

    if narrator_style == "mascot":
        return gospel_mascot_identity if is_gospel else mascot_identity

    is_saint = (
        ctype in ("saint", "santo", "santos", "santa")
        or any(k in ref_low for k in ("santo", "santa", "são", "sao", "senhora", "beato", "beata"))
    )

    if ctype in ("gospel", "evangelho") or "evangelho" in ref_low:
        evangelist = _detect_evangelist(ref, channel_niche=channel_niche)
        slug = "fp_evangelist_" + re.sub(r"[^a-z0-9]+", "_", evangelist.lower()).strip("_")
        return {
            "slug": slug,
            "display_name": evangelist,
            "role": "first_person",
            "avatar_prompt": (
                f"stylized 3D animated film aesthetic portrait of biblical Evangelist {evangelist}, "
                "1st century robe, warm wise eyes looking at camera, centered head and shoulders portrait, "
                "golden rim lighting, 8k"
            ),
            "scene_style_prefix": (
                "stylized 3D animated film aesthetic, 1st century biblical Galilee Judea scene with Jesus and disciples, "
                "golden hour divine light"
            ),
        }

    # Epístolas / Cartas Paulinas no canal Gospel
    if is_gospel and any(k in ref_low for k in ("romanos", "coríntios", "corintios", "gálatas", "galatas", "efésios", "efesios", "filipenses", "colossenses", "tessalonicenses", "timóteo", "timoteo", "tito", "filemom")):
        return {
            "slug": "fp_apostle_paul",
            "display_name": "Apóstolo Paulo",
            "role": "first_person",
            "avatar_prompt": (
                "stylized 3D animated film aesthetic portrait of biblical Apostle Paul writing scriptures, "
                "1st century mantle, wise intense eyes looking forward, centered head and shoulders portrait, "
                "warm dramatic morning light, 8k"
            ),
            "scene_style_prefix": (
                "stylized 3D animated film aesthetic, ancient 1st century biblical scene, golden rays of hope and faith"
            ),
        }

    if ctype in ("psalm", "salmo") or "salmo" in ref_low:
        return {
            "slug": "fp_king_david",
            "display_name": "Rei Davi",
            "role": "first_person",
            "avatar_prompt": (
                "stylized 3D animated film aesthetic portrait of biblical King David the Psalmist with simple golden crown "
                "and ancient harp, faithful expressive eyes looking at camera, centered head and shoulders portrait, "
                "golden sacred lighting, 8k"
            ),
            "scene_style_prefix": (
                "stylized 3D animated film aesthetic, biblical refuge and divine protection scene, golden heavenly light"
            ),
        }

    if is_saint and not is_gospel:
        clean_name = ref.split("(")[0].strip() or "Santo do Dia"
        slug_part = re.sub(r"[^a-z0-9]+", "_", clean_name.lower()).strip("_")[:28] or "santo"
        return {
            "slug": f"fp_saint_{slug_part}",
            "display_name": clean_name,
            "role": "first_person",
            "avatar_prompt": (
                f"stylized 3D animated film aesthetic portrait of Catholic {clean_name}, "
                "compassionate expressive eyes looking at camera, centered head and shoulders portrait, "
                "golden halo rim lighting, sacred atmosphere, 8k"
            ),
            "scene_style_prefix": (
                f"stylized 3D animated film aesthetic featuring Catholic {clean_name}, "
                "consistent character appearance, warm divine golden light"
            ),
        }

    return gospel_mascot_identity if is_gospel else mascot_identity


def _render_stylized_fallback_avatar(identity: dict[str, str], target_file: Path) -> Path:
    """Renderiza retrato estilizado em Pillow (fallback offline garantido)."""
    size = 512
    img = Image.new("RGBA", (size, size), (18, 22, 36, 255))
    draw = ImageDraw.Draw(img)

    # Fundo com halo dourado suave
    halo_layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    h_draw = ImageDraw.Draw(halo_layer)
    h_draw.ellipse([76, 40, 436, 400], fill=(212, 175, 55, 75))
    h_draw.ellipse([116, 80, 396, 360], fill=(255, 220, 110, 95))
    halo_layer = halo_layer.filter(ImageFilter.GaussianBlur(24))
    img = Image.alpha_composite(img, halo_layer)
    draw = ImageDraw.Draw(img)

    # Cor da roupa conforme o papel
    role = identity.get("role", "mascot")
    slug = identity.get("slug", "")
    is_gospel_mascot = "gospel" in slug or ("davi" in slug and "king" not in slug)
    if is_gospel_mascot:
        robe_color = (28, 48, 86, 255)
        accent_color = (225, 215, 195, 255)
    elif "david" in slug or "king" in slug:
        robe_color = (110, 42, 68, 255)
        accent_color = (222, 185, 75, 255)
    elif role == "first_person":
        robe_color = (42, 72, 118, 255)
        accent_color = (212, 175, 55, 255)
    else:
        robe_color = (108, 68, 44, 255)
        accent_color = (232, 214, 184, 255)

    # Ombros e túnica
    draw.ellipse([80, 315, 432, 570], fill=robe_color)
    draw.arc([165, 305, 347, 420], start=0, end=180, fill=accent_color, width=10)

    # Pescoço e cabeça com sombreamento suave
    draw.rectangle([222, 275, 290, 345], fill=(230, 185, 152, 255))
    draw.ellipse([156, 112, 356, 316], fill=(244, 202, 170, 255), outline=(215, 168, 134, 255), width=3)

    # Cabelo / Capuz estilizado
    draw.chord([154, 102, 358, 225], start=180, end=360, fill=(68, 44, 32, 255))

    # Olhos expressivos com brilho
    for ex in (212, 300):
        draw.ellipse([ex - 16, 186, ex + 16, 220], fill=(255, 255, 255, 255))
        draw.ellipse([ex - 10, 192, ex + 10, 214], fill=(48, 34, 26, 255))
        draw.ellipse([ex - 5, 195, ex + 2, 202], fill=(255, 255, 255, 255))
        draw.arc([ex - 20, 172, ex + 20, 192], start=195, end=345, fill=(65, 42, 30, 255), width=4)

    # Nariz suave e sorriso
    draw.arc([246, 222, 266, 242], start=10, end=170, fill=(205, 154, 122, 255), width=3)
    draw.arc([226, 248, 286, 276], start=15, end=165, fill=(140, 62, 54, 255), width=5)

    target_file.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(target_file, format="PNG", quality=95)
    return target_file


def get_or_create_avatar_image(
    identity: dict[str, str],
    allow_network: bool = True,
) -> Path:
    """Obtém ou gera retrato base 3D do personagem com cache em data/avatars/cache."""
    AVATAR_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    target_file = AVATAR_CACHE_DIR / f"{identity['slug']}.png"
    if target_file.is_file() and target_file.stat().st_size > 5000:
        return target_file

    if allow_network:
        res = _try_generate_cloudflare_flux(identity["avatar_prompt"], target_file)
        if res and res.is_file():
            return res
        res = _try_generate_huggingface_flux(identity["avatar_prompt"], target_file)
        if res and res.is_file():
            return res

    return _render_stylized_fallback_avatar(identity, target_file)


def build_avatar_sprites(
    base_avatar_path: Path,
    out_dir: Path,
    size: int = 240,
) -> dict[str, Path]:
    """Gera os 6 sprites RGBA (idle, blink, talk_1, talk_2, talk_3, talk_blink) do medalhão."""
    out_dir.mkdir(parents=True, exist_ok=True)
    raw = Image.open(base_avatar_path).convert("RGBA")
    fitted = ImageOps.fit(raw, (size, size), method=Image.Resampling.LANCZOS, centering=(0.5, 0.38))

    # Máscara circular com borda anti-aliased
    mask = Image.new("L", (size, size), 0)
    m_draw = ImageDraw.Draw(mask)
    pad = 8
    m_draw.ellipse([pad, pad, size - pad, size - pad], fill=255)

    states: list[tuple[str, int, int, bool, tuple[int, int, int, int], int]] = [
        # (nome, mouth_ry, y_bob, is_blink, ring_color, ring_width)
        ("idle", 0, 0, False, (212, 175, 55, 210), 4),
        ("blink", 0, 0, True, (212, 175, 55, 210), 4),
        ("talk_1", max(3, int(size * 0.016)), -1, False, (230, 192, 65, 235), 6),
        ("talk_2", max(6, int(size * 0.030)), -2, False, (255, 215, 64, 255), 8),
        ("talk_3", max(9, int(size * 0.044)), -4, False, (255, 224, 90, 255), 8),
        ("talk_blink", max(6, int(size * 0.030)), -2, True, (255, 215, 64, 255), 8),
    ]

    mouth_cx = size // 2
    mouth_cy = int(size * 0.65)
    mouth_rx = max(10, int(size * 0.055))
    eye_y = int(size * 0.43)
    eye_dx = int(size * 0.14)
    eye_rx = max(10, int(size * 0.055))

    result: dict[str, Path] = {}
    for name, mouth_ry, y_bob, is_blink, ring_color, ring_w in states:
        canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        shifted = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        shifted.paste(fitted, (0, y_bob))

        # Aplica máscara circular
        portrait = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        portrait.paste(shifted, (0, 0), mask)
        draw = ImageDraw.Draw(portrait)

        # Movimento progressivo da boca / queixo durante a fala
        if mouth_ry > 0:
            my = mouth_cy + y_bob
            draw.ellipse(
                [mouth_cx - mouth_rx, my - mouth_ry, mouth_cx + mouth_rx, my + mouth_ry],
                fill=(48, 22, 20, 230),
                outline=(185, 118, 96, 180),
                width=2,
            )
            if mouth_ry >= 6:
                draw.chord(
                    [mouth_cx - mouth_rx + 3, my - mouth_ry + 1, mouth_cx + mouth_rx - 3, my + 2],
                    start=180,
                    end=360,
                    fill=(245, 238, 230, 210),
                )

        # Piscada suave
        if is_blink:
            ey = eye_y + y_bob
            for sign in (-1, 1):
                cx = mouth_cx + sign * eye_dx
                draw.arc(
                    [cx - eye_rx, ey - 5, cx + eye_rx, ey + 9],
                    start=10,
                    end=170,
                    fill=(70, 46, 34, 220),
                    width=3,
                )

        canvas = Image.alpha_composite(canvas, portrait)
        c_draw = ImageDraw.Draw(canvas)
        c_draw.ellipse(
            [pad, pad, size - pad, size - pad],
            outline=ring_color,
            width=ring_w,
        )

        out_path = out_dir / f"{name}.png"
        canvas.save(out_path, format="PNG")
        result[name] = out_path

    return result


def _extract_foreground_bust(
    raw: Image.Image,
    width: int = 260,
    height: int = 300,
    color_tol: float = 54.0,
) -> Image.Image:
    """
    Remove fundo pelas bordas via flood-fill BFS + suavização alpha + degradê suave na base
    para integrar o busto 3D diretamente na cena sem moldura circular.
    """
    fitted = ImageOps.fit(raw.convert("RGBA"), (width, height), method=Image.Resampling.LANCZOS, centering=(0.5, 0.30))
    arr = np.array(fitted, dtype=np.float32)
    rgb = arr[:, :, :3]

    # Estima cor dominante do fundo pelos cantos superiores e bordas laterais superiores
    top_h = max(12, int(height * 0.45))
    samples = np.concatenate(
        [
            rgb[0:6, :, :].reshape(-1, 3),
            rgb[0:top_h, 0:6, :].reshape(-1, 3),
            rgb[0:top_h, width - 6 : width, :].reshape(-1, 3),
        ],
        axis=0,
    )
    bg_rgb = np.median(samples, axis=0)

    dist_bg = np.linalg.norm(rgb - bg_rgb, axis=2)
    visited = np.zeros((height, width), dtype=bool)
    bg_mask = np.zeros((height, width), dtype=bool)
    q: deque[tuple[int, int]] = deque()

    # Sementes ao longo do topo e laterais superiores (evita apagar túnica na base)
    for x in range(width):
        if dist_bg[0, x] < color_tol * 1.15:
            visited[0, x] = True
            bg_mask[0, x] = True
            q.append((0, x))
    for y in range(1, int(height * 0.78)):
        for x in (0, width - 1):
            if not visited[y, x] and dist_bg[y, x] < color_tol * 1.15:
                visited[y, x] = True
                bg_mask[y, x] = True
                q.append((y, x))

    while q:
        cy, cx = q.popleft()
        c_pix = rgb[cy, cx]
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < height and 0 <= nx < width and not visited[ny, nx]:
                if dist_bg[ny, nx] < color_tol or np.linalg.norm(rgb[ny, nx] - c_pix) < 16.0 and dist_bg[ny, nx] < color_tol * 1.35:
                    visited[ny, nx] = True
                    bg_mask[ny, nx] = True
                    q.append((ny, nx))

    # Fallback de segurança: se o flood-fill cobriu quase tudo (>82% da imagem), usa máscara elíptica suave
    if bg_mask.mean() > 0.82:
        yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
        ell = ((xx - width * 0.5) / (width * 0.44)) ** 2 + ((yy - height * 0.52) / (height * 0.46)) ** 2
        alpha_arr = np.clip((1.0 - ell) * 3.0, 0.0, 1.0) * 255.0
    else:
        alpha_arr = np.where(bg_mask, 0.0, 255.0)

    alpha_img = Image.fromarray(alpha_arr.astype(np.uint8), mode="L").filter(ImageFilter.GaussianBlur(radius=1.5))
    alpha_f = np.array(alpha_img, dtype=np.float32)

    # Fade suave nos últimos 18% inferiores para fundir ombros organicamente no cenário
    fade_start = int(height * 0.82)
    fade_len = max(1, height - fade_start)
    for y in range(fade_start, height):
        factor = max(0.0, 1.0 - (y - fade_start) / float(fade_len))
        alpha_f[y, :] *= factor

    out_rgba = np.array(fitted, dtype=np.uint8)
    out_rgba[:, :, 3] = np.clip(alpha_f, 0, 255).astype(np.uint8)
    fg = Image.fromarray(out_rgba, mode="RGBA")

    # Sutil aura dourada de recorte atrás do personagem para separar do cenário
    glow_alpha = fg.split()[3].filter(ImageFilter.GaussianBlur(radius=7))
    glow_layer = Image.new("RGBA", (width, height), (245, 200, 95, 0))
    glow_arr = np.array(glow_alpha, dtype=np.float32) * 0.42
    glow_layer.putalpha(Image.fromarray(np.clip(glow_arr, 0, 255).astype(np.uint8), mode="L"))
    return Image.alpha_composite(glow_layer, fg)


def build_integrated_avatar_sprites(
    base_avatar_path: Path,
    out_dir: Path,
    width: int = 260,
    height: int = 300,
) -> dict[str, Path]:
    """Gera os 6 sprites RGBA recortados sem fundo (apresentador 3D integrado na cena)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    raw = Image.open(base_avatar_path).convert("RGBA")
    bust = _extract_foreground_bust(raw, width=width, height=height)

    states: list[tuple[str, int, int, bool]] = [
        ("idle", 0, 0, False),
        ("blink", 0, 0, True),
        ("talk_1", max(3, int(width * 0.015)), -1, False),
        ("talk_2", max(5, int(width * 0.026)), -3, False),
        ("talk_3", max(8, int(width * 0.038)), -5, False),
        ("talk_blink", max(5, int(width * 0.026)), -3, True),
    ]

    mouth_cx = width // 2
    is_davi = "davi" in base_avatar_path.stem.lower() or "gospel" in base_avatar_path.stem.lower()
    mouth_cy = int(height * 0.473) if is_davi else int(height * 0.495)
    mouth_rx = max(11, int(width * 0.052)) if is_davi else max(9, int(width * 0.048))
    eye_y = int(height * 0.365) if is_davi else int(height * 0.37)
    eye_dx = int(width * 0.125)
    eye_rx = max(9, int(width * 0.048))

    result: dict[str, Path] = {}
    for name, mouth_ry, y_bob, is_blink in states:
        canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        canvas.paste(bust, (0, y_bob), bust)
        draw = ImageDraw.Draw(canvas)

        if mouth_ry > 0:
            my = mouth_cy + y_bob
            draw.ellipse(
                [mouth_cx - mouth_rx, my - mouth_ry, mouth_cx + mouth_rx, my + mouth_ry],
                fill=(48, 22, 20, 230),
                outline=(185, 118, 96, 175),
                width=2,
            )
            if mouth_ry >= 5:
                draw.chord(
                    [mouth_cx - mouth_rx + 3, my - mouth_ry + 1, mouth_cx + mouth_rx - 3, my + 2],
                    start=180,
                    end=360,
                    fill=(245, 238, 230, 210),
                )

        if is_blink:
            ey = eye_y + y_bob
            for sign in (-1, 1):
                cx = mouth_cx + sign * eye_dx
                draw.arc(
                    [cx - eye_rx, ey - 4, cx + eye_rx, ey + 8],
                    start=10,
                    end=170,
                    fill=(70, 46, 34, 215),
                    width=3,
                )

        out_path = out_dir / f"{name}.png"
        canvas.save(out_path, format="PNG")
        result[name] = out_path

    return result


def extract_audio_rms_envelope(
    audio_path: Path | None,
    step_sec: float = 0.08,
    fallback_dur: float = 10.0,
) -> list[float]:
    """Extrai envelope RMS normalizado [0..1] da voz usando FFmpeg + stdlib array."""
    sample_rate = 8000
    chunk_samples = max(160, int(sample_rate * step_sec))

    if audio_path and Path(audio_path).is_file():
        try:
            cmd = [
                "ffmpeg", "-v", "error",
                "-i", str(audio_path),
                "-ac", "1", "-ar", str(sample_rate),
                "-f", "s16le", "-",
            ]
            res = subprocess.run(cmd, capture_output=True, timeout=20)
            if res.returncode == 0 and len(res.stdout) >= 2:
                pcm = array("h")
                usable = len(res.stdout) - (len(res.stdout) % 2)
                pcm.frombytes(res.stdout[:usable])
                if pcm:
                    rms_vals: list[float] = []
                    for i in range(0, len(pcm), chunk_samples):
                        seg = pcm[i : i + chunk_samples]
                        if not seg:
                            continue
                        sq_sum = sum(s * s for s in seg)
                        rms_vals.append(math.sqrt(sq_sum / len(seg)))
                    if rms_vals:
                        sorted_vals = sorted(rms_vals)
                        p95_idx = min(len(sorted_vals) - 1, int(len(sorted_vals) * 0.95))
                        ref_peak = max(1.0, sorted_vals[p95_idx])
                        return [min(1.0, v / ref_peak) for v in rms_vals]
        except Exception as exc:
            log.warning(f"Falha ao extrair envelope RMS via FFmpeg ({exc}). Usando envelope sintético.")

    steps = max(12, int(round(max(1.0, fallback_dur) / step_sec)))
    return [
        0.0 if (i % 19 in (0, 1)) else (0.35 + 0.55 * abs(math.sin(i * 0.55)))
        for i in range(steps)
    ]


def build_avatar_concat_timeline(
    sprites: dict[str, Path],
    envelope: list[float],
    out_file: Path,
    step_sec: float = 0.08,
    min_total_sec: float = 0.0,
) -> Path:
    """Gera arquivo ffconcat version 1.0 sincronizando sprites com o envelope de fala."""
    if not envelope:
        envelope = [0.0]

    chosen_states: list[str] = []
    for idx, amp in enumerate(envelope):
        is_blink = (idx % 38) in (36, 37)
        if amp < 0.08:
            state = "blink" if is_blink else "idle"
        elif amp < 0.35:
            state = "talk_blink" if is_blink else "talk_1"
        elif amp < 0.70:
            state = "talk_blink" if is_blink else "talk_2"
        else:
            state = "talk_blink" if is_blink else "talk_3"
        chosen_states.append(state)

    runs: list[tuple[Path, float]] = []
    cur_state = chosen_states[0]
    cur_dur = step_sec
    for st in chosen_states[1:]:
        if st == cur_state:
            cur_dur += step_sec
        else:
            runs.append((sprites[cur_state], cur_dur))
            cur_state = st
            cur_dur = step_sec
    runs.append((sprites[cur_state], cur_dur))

    total_dur = sum(d for _, d in runs)
    if min_total_sec > total_dur:
        runs.append((sprites["idle"], (min_total_sec - total_dur) + 0.5))

    out_file.parent.mkdir(parents=True, exist_ok=True)
    lines = ["ffconcat version 1.0"]
    for sp_path, sp_dur in runs:
        p_str = sp_path.resolve().as_posix().replace("'", "\\'")
        lines.append(f"file '{p_str}'")
        lines.append(f"duration {sp_dur:.3f}")
    # Repete a última entrada sem duration conforme exigido pelo demuxer concat do FFmpeg
    last_str = runs[-1][0].resolve().as_posix().replace("'", "\\'")
    lines.append(f"file '{last_str}'")

    out_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_file


def prepare_avatar_overlay_timeline(
    content_type: str,
    reference: str,
    narrator_style: str,
    tts_audio: Path | None,
    dur: float,
    work_dir: Path,
    allow_network: bool = True,
    presentation_mode: str | None = None,
    channel_niche: str = "catholic",
) -> Path | None:
    """
    Pipeline completo: identidade -> retrato 3D -> sprites -> envelope -> timeline ffconcat.
    Modos de apresentação (`AVATAR_PRESENTATION_MODE`):
    - `integrated` (padrão): sem bolinha em `first_person` (personagem já está em tela cheia);
      em `mascot`, Frei Lucas ou Mentor Davi aparece recortado sem fundo como apresentador 3D integrado.
    - `medallion`: medalhão circular clássico em ambos os estilos.
    - `none`: desativa overlay de personagem.
    """
    if narrator_style == "classic":
        return None

    mode = (presentation_mode or AVATAR_PRESENTATION_MODE or "integrated").strip().lower()
    if mode == "none":
        return None

    if mode == "integrated" and narrator_style == "first_person":
        log.info("Modo integrated + first_person: suprimindo medalhão circular (protagonista em tela cheia).")
        return None

    identity = resolve_character_identity(content_type, reference, narrator_style, channel_niche=channel_niche)
    if mode == "integrated" and identity.get("cutout_prompt"):
        cutout_identity = {
            **identity,
            "slug": identity.get("cutout_slug", f"{identity['slug']}_cutout"),
            "avatar_prompt": identity["cutout_prompt"],
        }
        base_avatar = get_or_create_avatar_image(cutout_identity, allow_network=allow_network)
        sprites_dir = work_dir / f"sprites_int_{cutout_identity['slug']}"
        sprites = build_integrated_avatar_sprites(base_avatar, sprites_dir)
    else:
        base_avatar = get_or_create_avatar_image(identity, allow_network=allow_network)
        sprites_dir = work_dir / f"sprites_{identity['slug']}"
        sprites = build_avatar_sprites(base_avatar, sprites_dir)

    envelope = extract_audio_rms_envelope(tts_audio, step_sec=0.08, fallback_dur=float(dur or 10.0))
    timeline_file = work_dir / "avatar_timeline.txt"
    return build_avatar_concat_timeline(
        sprites,
        envelope,
        timeline_file,
        step_sec=0.08,
        min_total_sec=float(dur or 0.0),
    )
