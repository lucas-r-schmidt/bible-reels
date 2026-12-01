"""
src/story/scene_renderer.py
---------------------------
Monta prompts historicamente consistentes, gera/cacheia ilustrações via
Cloudflare Workers AI (FLUX.1-schnell gratuito) -> Hugging Face -> Fallback PIL,
registra proveniência comercial e gera contact sheet de revisão.
"""
from __future__ import annotations

import base64
import hashlib
from pathlib import Path
from typing import Any
from urllib.parse import quote

from PIL import Image, ImageDraw
import requests

from config.settings import (
    CLOUDFLARE_ACCOUNT_ID,
    CLOUDFLARE_API_TOKEN,
    GEMINI_API_KEY,
    HUGGINGFACE_API_TOKEN,
    ROOT_DIR,
    STORY_JESUS_POLICY,
    STORY_STYLE,
)
from src.collector.backgrounds import record_image_provenance
from src.media_gen.image_builder import _get_font
from src.story.character_sheet import apply_character_consistency
from src.story.places import sanitize_historical_prompt
from src.story.script_writer import StoryScene
from src.utils.logger import get_logger

log = get_logger(__name__)

DEFAULT_STORY_CACHE_DIR = ROOT_DIR / "data" / "story_cache"

STYLE_PRESETS: dict[str, str] = {
    "2d_storybook": (
        "warm 2D storybook cartoon illustration, hand-painted gouache and gentle ink outlines, "
        "expressive storybook characters, classic illustrated children Bible book aesthetic, "
        "rich cinematic lighting, vertical 9:16 portrait composition, centered subject with sky headroom, "
        "no text, no speech bubbles, no watermark"
    ),
    "3d_animated": (
        "stylized 3D animated film aesthetic, expressive cinematic 3D character render, "
        "soft subsurface scattering, warm Pixar-inspired storytelling lighting, rich fabric and wood textures, "
        "vertical 9:16 portrait composition, centered subject with sky headroom, "
        "no text, no speech bubbles, no watermark"
    ),
    "3d_kids": (
        "cute 3D animated children's film style, Pixar-inspired adorable animals and characters, "
        "big expressive friendly eyes, soft rounded shapes, vibrant saturated cheerful colors, "
        "bright blue sky, turquoise water, lush green nature, warm joyful studio lighting, "
        "whimsical kid-safe biblical world, vertical 9:16 portrait composition, "
        "centered subject with sky headroom, no text, no speech bubbles, no watermark"
    ),
    "3d_kids_calm": (
        "cute 3D animated bedtime storybook style, soft pastel twilight and warm golden lantern glow, "
        "peaceful cozy atmosphere, gentle rounded characters with sleepy serene expressions, "
        "low-stimulation soothing palette, vertical 9:16 portrait composition, "
        "centered subject with sky headroom, no text, no speech bubbles, no watermark"
    ),
    "historical_realistic": (
        "cinematic historical archaeological reconstruction artwork, natural museum-grade lighting, "
        "authentic 1st-century Near East stone wood and textile textures, "
        "vertical 9:16 portrait composition, no text, no watermark"
    ),
}

_MOOD_PALETTES: dict[str, tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]]] = {
    "calmo": ((240, 178, 108), (48, 78, 118), (22, 42, 74)),
    "sereno": ((84, 110, 152), (34, 52, 92), (18, 30, 58)),
    "tenso": ((52, 62, 82), (24, 34, 54), (14, 22, 38)),
    "urgente": ((64, 72, 92), (28, 38, 60), (16, 26, 46)),
    "milagre": ((255, 224, 138), (92, 118, 158), (24, 44, 78)),
    "paz": ((36, 56, 94), (24, 44, 78), (14, 28, 56)),
}


def build_scene_prompt(
    scene: StoryScene | Any,
    style: str = STORY_STYLE,
    place: dict[str, Any] | None = None,
    jesus_policy: str | None = None,
    aspect_ratio: str = "9:16",
) -> tuple[str, list[str]]:
    """Combina descrição da cena + ficha de personagens + sanitização anti-anacronismo + estilo."""
    char_enriched = apply_character_consistency(
        scene.visual_en,
        characters=scene.characters,
        shot_type=scene.shot_type,
        jesus_policy=jesus_policy or STORY_JESUS_POLICY,
    )
    sanitized, removed = sanitize_historical_prompt(char_enriched, place=place)
    preset = STYLE_PRESETS.get((style or STORY_STYLE).strip().lower(), STYLE_PRESETS["2d_storybook"])
    ar_norm = (aspect_ratio or "9:16").strip().lower()
    if ar_norm in ("16:9", "both"):
        preset = preset.replace(
            "vertical 9:16 portrait composition, centered subject with sky headroom",
            "horizontal 16:9 widescreen cinematic framing, main subject strictly centered in the middle third (center-safe for vertical crop) with generous sky headroom",
        ).replace(
            "vertical 9:16 portrait composition",
            "horizontal 16:9 widescreen cinematic framing, main subject centered in middle third",
        )
    return f"{sanitized}, {preset}", removed


def _render_placeholder_scene(output_file: Path, mood: str = "calmo", scene_number: int = 1) -> Path:
    """Fallback local 1080x1920 estilizado para modo offline ou falha total de rede."""
    w, h = 1080, 1920
    top_c, mid_c, sea_c = _MOOD_PALETTES.get(mood, _MOOD_PALETTES["calmo"])
    img = Image.new("RGB", (w, h), mid_c)
    draw = ImageDraw.Draw(img)

    horizon = int(h * 0.56)
    for y in range(horizon):
        ratio = y / float(max(1, horizon))
        r = int(top_c[0] * (1 - ratio) + mid_c[0] * ratio)
        g = int(top_c[1] * (1 - ratio) + mid_c[1] * ratio)
        b = int(top_c[2] * (1 - ratio) + mid_c[2] * ratio)
        draw.line([(0, y), (w, y)], fill=(r, g, b))

    # Colinas ao fundo
    draw.polygon([(0, horizon), (280, horizon - 110), (620, horizon - 55), (1080, horizon - 130), (1080, horizon), (0, horizon)], fill=(38, 48, 66))

    # Mar/água na metade inferior
    for y in range(horizon, h):
        ratio = (y - horizon) / float(max(1, h - horizon))
        r = int(mid_c[0] * (1 - ratio) + sea_c[0] * ratio)
        g = int(mid_c[1] * (1 - ratio) + sea_c[1] * ratio)
        b = int(mid_c[2] * (1 - ratio) + sea_c[2] * ratio)
        draw.line([(0, y), (w, y)], fill=(r, g, b))

    # Silhueta simples de barco de madeira centralizado (sem texto intrusivo)
    hull_y = int(h * 0.63) + ((scene_number % 2) * 14)
    draw.polygon([(300, hull_y), (780, hull_y), (710, hull_y + 95), (370, hull_y + 95)], fill=(72, 46, 28))
    draw.rectangle([(532, hull_y - 220), (548, hull_y)], fill=(90, 58, 34))
    draw.polygon([(548, hull_y - 210), (700, hull_y - 120), (548, hull_y - 45)], fill=(235, 224, 198))

    if mood in ("milagre", "calmo", "paz"):
        draw.ellipse([(420, 260), (660, 500)], fill=(255, 232, 165))

    output_file.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_file, format="PNG")
    return output_file


def _try_cloudflare_flux(prompt: str, out_file: Path, prov_file: Path) -> tuple[bool, str | None]:
    if not (CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN):
        return False, "CLOUDFLARE_ACCOUNT_ID/CLOUDFLARE_API_TOKEN não configurados"

    url = (
        f"https://api.cloudflare.com/client/v4/accounts/{CLOUDFLARE_ACCOUNT_ID}"
        f"/ai/run/@cf/black-forest-labs/flux-1-schnell"
    )
    headers = {
        "Authorization": f"Bearer {CLOUDFLARE_API_TOKEN}",
        "Content-Type": "application/json",
    }
    try:
        resp = requests.post(url, headers=headers, json={"prompt": prompt[:2048], "steps": 4}, timeout=45)
        if resp.status_code == 200:
            data = resp.json()
            b64 = (data.get("result") or {}).get("image")
            if data.get("success") and b64:
                img_bytes = base64.b64decode(b64)
                if len(img_bytes) > 500:
                    out_file.parent.mkdir(parents=True, exist_ok=True)
                    out_file.write_bytes(img_bytes)
                    record_image_provenance(
                        out_file,
                        provider="cloudflare_workers_ai",
                        source_url=url,
                        author="AI Generated (@cf/black-forest-labs/flux-1-schnell)",
                        license_name="FLUX.1-schnell Apache 2.0 / Cloudflare Workers AI Terms",
                        commercial_use=True,
                        provenance_file=prov_file,
                    )
                    return True, None
            return False, f"Resposta inesperada Cloudflare: {data.get('errors')}"

        err_detail = resp.text[:220]
        if resp.status_code in (401, 403):
            return False, f"Cloudflare HTTP {resp.status_code} (token sem permissão Workers AI): {err_detail}"
        if resp.status_code == 429:
            return False, f"Cloudflare HTTP 429 (cota diária atingida): {err_detail}"
        return False, f"Cloudflare HTTP {resp.status_code}: {err_detail}"
    except Exception as exc:
        return False, f"Erro de conexão Cloudflare: {exc}"


def _try_huggingface_flux(prompt: str, out_file: Path, prov_file: Path) -> tuple[bool, str | None]:
    if not HUGGINGFACE_API_TOKEN:
        return False, "HUGGINGFACE_API_TOKEN não configurado"
    url = "https://router.huggingface.co/hf-inference/models/black-forest-labs/FLUX.1-schnell"
    headers = {"Authorization": f"Bearer {HUGGINGFACE_API_TOKEN}", "Content-Type": "application/json"}
    try:
        resp = requests.post(url, headers=headers, json={"inputs": prompt[:2048]}, timeout=30)
        if resp.status_code == 200 and len(resp.content) > 500:
            out_file.parent.mkdir(parents=True, exist_ok=True)
            out_file.write_bytes(resp.content)
            record_image_provenance(
                out_file,
                provider="huggingface_inference",
                source_url=url,
                author="AI Generated (black-forest-labs/FLUX.1-schnell)",
                license_name="FLUX.1-schnell Apache 2.0 / Hugging Face Terms",
                commercial_use=True,
                provenance_file=prov_file,
            )
            return True, None
        return False, f"Hugging Face HTTP {resp.status_code}: {resp.text[:220]}"
    except Exception as exc:
        return False, f"Erro de conexão Hugging Face: {exc}"


def _try_gemini_image(
    prompt: str,
    out_file: Path,
    prov_file: Path,
    api_key: str | None = None,
    aspect_ratio: str = "9:16",
) -> tuple[bool, str | None]:
    eff_key = (api_key or GEMINI_API_KEY or "").strip()
    if not eff_key:
        return False, "GEMINI_API_KEY não configurada"
    eff_ar = "16:9" if (aspect_ratio or "").strip().lower() in ("16:9", "both") else "9:16"
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=eff_key)
        model_id = "gemini-3.1-flash-lite-image"
        response = client.models.generate_content(
            model=model_id,
            contents=prompt[:2048],
            config=types.GenerateContentConfig(
                response_modalities=["IMAGE"],
                image_config=types.ImageConfig(aspect_ratio=eff_ar),
            ),
        )
        for part in getattr(response, "parts", None) or []:
            inline = getattr(part, "inline_data", None)
            if inline and getattr(inline, "data", None):
                img_bytes = inline.data
                if isinstance(img_bytes, str):
                    img_bytes = base64.b64decode(img_bytes)
                if len(img_bytes) > 500:
                    out_file.parent.mkdir(parents=True, exist_ok=True)
                    out_file.write_bytes(img_bytes)
                    record_image_provenance(
                        out_file,
                        provider="gemini_image",
                        source_url=f"https://generativelanguage.googleapis.com/{model_id}",
                        author=f"AI Generated ({model_id})",
                        license_name="Google Gemini API Terms",
                        commercial_use=True,
                        provenance_file=prov_file,
                    )
                    return True, None
        return False, "Gemini Image retornou resposta sem bytes de imagem"
    except Exception as exc:
        return False, f"Erro Gemini Image: {str(exc)[:220]}"


def _try_pollinations_flux(prompt: str, out_file: Path, prov_file: Path) -> tuple[bool, str | None]:
    encoded = quote(prompt[:1000], safe="")
    url = f"https://image.pollinations.ai/prompt/{encoded}?width=768&height=1344&model=flux&nologo=true"
    try:
        resp = requests.get(url, timeout=60)
        ctype = (resp.headers.get("content-type") or "").lower()
        if resp.status_code == 200 and "image" in ctype and len(resp.content) > 1000:
            out_file.parent.mkdir(parents=True, exist_ok=True)
            out_file.write_bytes(resp.content)
            record_image_provenance(
                out_file,
                provider="pollinations_flux",
                source_url="https://image.pollinations.ai",
                author="AI Generated (Pollinations FLUX)",
                license_name="FLUX / Pollinations.ai Terms",
                commercial_use=True,
                provenance_file=prov_file,
            )
            return True, None
        return False, f"Pollinations HTTP {resp.status_code} ({ctype}): {resp.text[:180]}"
    except Exception as exc:
        return False, f"Erro de conexão Pollinations: {exc}"


def render_scene_image(
    prompt: str,
    cache_key: str,
    cache_dir: Path | None = None,
    allow_network: bool = True,
    allow_placeholder_fallback: bool = True,
    mood: str = "calmo",
    scene_number: int = 1,
    gemini_api_key: str | None = None,
    aspect_ratio: str = "9:16",
    image_provider: str = "auto",
) -> tuple[Path, str]:
    """
    Gera ou recupera do cache a ilustração de uma cena.
    Retorna `(caminho_arquivo, nome_provedor)`.
    `image_provider`: 'auto' | 'gemini_lite' | 'cloudflare_flux' (nunca chama Gemini pago em 'cloudflare_flux').
    """
    target_dir = cache_dir or DEFAULT_STORY_CACHE_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    prov_file = target_dir / "PROVENANCE.jsonl"

    eff_ar = "16:9" if (aspect_ratio or "").strip().lower() in ("16:9", "both") else "9:16"
    digest = hashlib.md5(f"{cache_key}_{eff_ar}_{prompt}".encode("utf-8")).hexdigest()[:16]
    cached_jpg = target_dir / f"scene_{scene_number:02d}_{digest}.jpg"
    placeholder_png = target_dir / f"placeholder_{scene_number:02d}_{digest}.png"

    if cached_jpg.is_file() and cached_jpg.stat().st_size > 10000:
        return cached_jpg, "cache"

    pref = (image_provider or "auto").strip().lower()
    errors: list[str] = []
    if allow_network:
        if pref == "gemini_lite":
            ok_gm, gm_err = _try_gemini_image(prompt, cached_jpg, prov_file, api_key=gemini_api_key, aspect_ratio=eff_ar)
            if ok_gm:
                log.info(f"Cena {scene_number} gerada via Gemini Image ({eff_ar}): {cached_jpg.name}")
                return cached_jpg, "gemini_image"
            if gm_err:
                log.warning(f"Cena {scene_number}: {gm_err}")
                errors.append(gm_err)

        ok_cf, cf_err = _try_cloudflare_flux(prompt, cached_jpg, prov_file)
        if ok_cf:
            log.info(f"Cena {scene_number} gerada via Cloudflare FLUX.1-schnell: {cached_jpg.name}")
            return cached_jpg, "cloudflare_workers_ai"
        if cf_err:
            log.warning(f"Cena {scene_number}: {cf_err}")
            errors.append(cf_err)

        if pref == "auto":
            ok_gm, gm_err = _try_gemini_image(prompt, cached_jpg, prov_file, api_key=gemini_api_key, aspect_ratio=eff_ar)
            if ok_gm:
                log.info(f"Cena {scene_number} gerada via Gemini Image ({eff_ar}): {cached_jpg.name}")
                return cached_jpg, "gemini_image"
            if gm_err:
                log.warning(f"Cena {scene_number}: {gm_err}")
                errors.append(gm_err)

        ok_pl, pl_err = _try_pollinations_flux(prompt, cached_jpg, prov_file)
        if ok_pl:
            log.info(f"Cena {scene_number} gerada via Pollinations FLUX: {cached_jpg.name}")
            return cached_jpg, "pollinations_flux"
        if pl_err:
            log.warning(f"Cena {scene_number}: {pl_err}")
            errors.append(pl_err)

        ok_hf, hf_err = _try_huggingface_flux(prompt, cached_jpg, prov_file)
        if ok_hf:
            log.info(f"Cena {scene_number} gerada via Hugging Face FLUX: {cached_jpg.name}")
            return cached_jpg, "huggingface_inference"
        if hf_err:
            log.warning(f"Cena {scene_number}: {hf_err}")
            errors.append(hf_err)

    if not allow_placeholder_fallback:
        detail = " | ".join(errors) if errors else "provedores de imagem indisponíveis"
        raise RuntimeError(f"Falha ao gerar imagem da cena {scene_number}: {detail}")

    _render_placeholder_scene(placeholder_png, mood=mood, scene_number=scene_number)
    record_image_provenance(
        placeholder_png,
        provider="local_placeholder",
        source_url="local://pil_storybook_placeholder",
        author="Bible Reels Local Fallback",
        license_name="Internal Generated Asset",
        commercial_use=True,
        provenance_file=prov_file,
    )
    log.info(f"Cena {scene_number} renderizada em placeholder local: {placeholder_png.name}")
    return placeholder_png, "local_placeholder"


def build_contact_sheet(
    image_paths: list[Path],
    output_path: Path,
    labels: list[str] | None = None,
    cols: int = 3,
) -> Path:
    """Cria uma grade visual única (contact sheet) com todas as cenas para revisão humana."""
    valid = [Path(p) for p in image_paths if p and Path(p).is_file()]
    if not valid:
        raise ValueError("Nenhuma imagem válida para gerar contact sheet.")

    cell_w, cell_h = 360, 640
    pad = 16
    rows = (len(valid) + cols - 1) // cols
    sheet_w = cols * cell_w + (cols + 1) * pad
    sheet_h = rows * cell_h + (rows + 1) * pad

    sheet = Image.new("RGB", (sheet_w, sheet_h), (14, 18, 28))
    draw = ImageDraw.Draw(sheet)
    font = _get_font(size=22, bold=True)

    for idx, img_path in enumerate(valid):
        r = idx // cols
        c = idx % cols
        x0 = pad + c * (cell_w + pad)
        y0 = pad + r * (cell_h + pad)
        with Image.open(img_path) as im:
            rgb = im.convert("RGB")
            # Crop central 9:16 preservando proporção
            src_w, src_h = rgb.size
            target_ratio = cell_w / float(cell_h)
            if (src_w / float(src_h)) > target_ratio:
                new_w = int(src_h * target_ratio)
                left = max(0, (src_w - new_w) // 2)
                rgb = rgb.crop((left, 0, left + new_w, src_h))
            else:
                new_h = int(src_w / target_ratio)
                top = max(0, (src_h - new_h) // 2)
                rgb = rgb.crop((0, top, src_w, top + new_h))
            thumb = rgb.resize((cell_w, cell_h), Image.Resampling.LANCZOS)
        sheet.paste(thumb, (x0, y0))

        lbl = (labels[idx] if labels and idx < len(labels) else f"Cena {idx + 1}").strip()
        draw.rectangle([(x0, y0), (x0 + cell_w, y0 + 38)], fill=(12, 16, 26))
        draw.text((x0 + 12, y0 + 8), lbl[:34], font=font, fill=(255, 215, 90))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output_path, format="PNG")
    return output_path
