"""
src/collector/backgrounds.py
----------------------------
Localizador e gerador de imagens de fundo temáticas para versículos, evangelho, salmos e orações.
- Cascata Resiliente de Geração / Obtenção 9:16 (1080x1920):
  1º Cloudflare Workers AI (@cf/black-forest-labs/flux-1-schnell nativo 9:16)
  2º Hugging Face Serverless API (black-forest-labs/FLUX.1-schnell)
  3º Wikimedia Commons Sacred Art (Domínio Público / CC0 / CC BY)
  4º Pexels / Pixabay API (Fotos verticais 9:16 com licença comercial)
  5º Unsplash Fallback (Acervo fotográfico sacro curado sob Unsplash License)
- Registra proveniência e licença de cada imagem em data/backgrounds/PROVENANCE.jsonl
- Mantém cache local em data/backgrounds/cache para velocidade instantânea
"""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from urllib.parse import quote
import requests

from config.settings import (
    ROOT_DIR,
    CLOUDFLARE_ACCOUNT_ID,
    CLOUDFLARE_API_TOKEN,
    HUGGINGFACE_API_TOKEN,
    PEXELS_API_KEY,
    PIXABAY_API_KEY,
)
from src.utils.logger import get_logger

log = get_logger(__name__)

BACKGROUNDS_DIR = ROOT_DIR / "data" / "backgrounds"
CACHE_DIR = BACKGROUNDS_DIR / "cache"
PROVENANCE_FILE = BACKGROUNDS_DIR / "PROVENANCE.jsonl"


def _prompt_hash(prompt: str) -> str:
    return hashlib.md5(prompt.strip().lower().encode("utf-8")).hexdigest()[:16]


def is_commercial_wikimedia_license(license_short: str) -> bool:
    """Aceita apenas licenças da Wikimedia compatíveis com uso comercial."""
    low = (license_short or "").strip().lower()
    if not low:
        return False
    if any(bad in low for bad in ("-nc", "non-commercial", "noncommercial", "-nd", "fair use", "copyrighted")):
        return False
    return any(ok in low for ok in ("public domain", "pd-", "cc0", "cc-by", "cc by"))


def record_image_provenance(
    file_path: Path,
    provider: str,
    source_url: str = "",
    author: str = "",
    license_name: str = "",
    commercial_use: bool = True,
    provenance_file: Path | None = None,
) -> None:
    """Registra origem e licença da imagem em arquivo JSONL."""
    target = provenance_file or PROVENANCE_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "file": str(file_path.name),
        "path": str(file_path),
        "provider": provider,
        "source_url": source_url,
        "author": author,
        "license": license_name,
        "commercial_use": bool(commercial_use),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    with open(target, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _try_generate_cloudflare_flux(prompt: str, cached_file: Path) -> Path | None:
    """1ª Opção: Cloudflare Workers AI (@cf/black-forest-labs/flux-1-schnell). Gratuito (10k neurônios/dia)."""
    if not (CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN):
        return None

    url = (
        f"https://api.cloudflare.com/client/v4/accounts/{CLOUDFLARE_ACCOUNT_ID}"
        f"/ai/run/@cf/black-forest-labs/flux-1-schnell"
    )
    headers = {
        "Authorization": f"Bearer {CLOUDFLARE_API_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {
        "prompt": prompt[:2048],
        "steps": 4,
    }

    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=30)
        if resp.status_code == 200:
            data = resp.json()
            if data.get("success") and data.get("result", {}).get("image"):
                img_bytes = base64.b64decode(data["result"]["image"])
                if len(img_bytes) > 10000:
                    cached_file.write_bytes(img_bytes)
                    record_image_provenance(
                        cached_file,
                        provider="cloudflare_workers_ai",
                        source_url=url,
                        author="AI Generated (@cf/black-forest-labs/flux-1-schnell)",
                        license_name="FLUX.1-schnell Apache 2.0 / Cloudflare Workers AI Terms",
                        commercial_use=True,
                    )
                    log.info(f"Fundo temático gerado com sucesso via Cloudflare Workers AI (FLUX.1 9:16): {cached_file.name}")
                    return cached_file
            else:
                log.warning(f"Cloudflare Workers AI erro: {data.get('errors')}")
        else:
            log.warning(f"Cloudflare Workers AI HTTP {resp.status_code}: {resp.text[:180]}")
    except Exception as exc:
        log.warning(f"Falha ao conectar no Cloudflare Workers AI ({exc}).")

    return None


def _try_generate_huggingface_flux(prompt: str, cached_file: Path) -> Path | None:
    """2ª Opção: Hugging Face Serverless Inference API (black-forest-labs/FLUX.1-schnell)."""
    if not HUGGINGFACE_API_TOKEN:
        return None

    url = "https://router.huggingface.co/hf-inference/models/black-forest-labs/FLUX.1-schnell"
    headers = {
        "Authorization": f"Bearer {HUGGINGFACE_API_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {"inputs": prompt[:2048]}

    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=12)
        if resp.status_code == 200 and len(resp.content) > 10000:
            cached_file.write_bytes(resp.content)
            record_image_provenance(
                cached_file,
                provider="huggingface_inference",
                source_url=url,
                author="AI Generated (black-forest-labs/FLUX.1-schnell)",
                license_name="FLUX.1-schnell Apache 2.0 / Hugging Face Terms",
                commercial_use=True,
            )
            log.info(f"Fundo temático gerado com sucesso via Hugging Face (FLUX.1): {cached_file.name}")
            return cached_file
        elif resp.status_code == 503:
            log.warning("Hugging Face FLUX.1 iniciando (cold start). Tentando próximo provedor...")
        else:
            log.warning(f"Hugging Face HTTP {resp.status_code}: {resp.text[:120]}. Tentando próximo provedor...")
    except Exception as exc:
        log.warning(f"Falha ao conectar no Hugging Face FLUX ({exc}).")

    return None


def _try_fetch_wikimedia_sacred_art(clean_prompt: str, reference: str, cached_file: Path) -> Path | None:
    """3ª Opção: Wikimedia Commons Sacred Art (apenas Domínio Público / CC0 / CC BY)."""
    try:
        terms = []
        low = f"{clean_prompt} {reference}".lower()
        if "imaculada" in low:
            terms.append("Bartolome Esteban Murillo Immaculate Conception")
        elif "aparecida" in low:
            terms.append("Our Lady of Aparecida")
        elif "maria" in low or "senhora" in low or "madonna" in low:
            terms.append("Madonna Child painting Raphael")
            terms.append("Madonna sacred painting Sassoferrato")
        elif "jesus" in low or "cristo" in low or "evangelho" in low:
            terms.append("Jesus Christ sacred painting")
        elif "anjo" in low or "arcanjo" in low or "miguel" in low:
            terms.append("Archangel Michael Guido Reni")
        elif "salmo" in low or "oracao" in low or "oração" in low:
            terms.append("Biblical prayer Rembrandt sacred painting")
        else:
            terms.append("Caravaggio sacred painting")

        search_query = terms[0]
        url = (
            "https://commons.wikimedia.org/w/api.php?action=query&generator=search"
            f"&gsrnamespace=6&gsrsearch={quote('filetype:bitmap ' + search_query)}"
            "&gsrlimit=8&prop=imageinfo&iiprop=url|size|extmetadata&format=json"
        )
        ua_contact = os.getenv("ADMIN_EMAIL", "https://github.com/biblereels")
        resp = requests.get(url, headers={"User-Agent": f"BibleReelsBot/1.0 ({ua_contact})"}, timeout=12)
        if resp.status_code == 200:
            pages = resp.json().get("query", {}).get("pages", {})
            for page in pages.values():
                title = page.get("title", "")
                if any(bad in title.lower() for bad in ("munch", "edvard", "nude", "naked", "erotic", "scandal")):
                    continue
                info = page.get("imageinfo", [{}])[0]
                img_url = info.get("url")
                width = info.get("width", 0)
                height = info.get("height", 0)
                extmeta = info.get("extmetadata", {}) or {}
                lic_short = str((extmeta.get("LicenseShortName") or {}).get("value", "")).strip()
                artist_raw = str((extmeta.get("Artist") or {}).get("value", "")).strip()
                artist = re.sub(r"<[^>]+>", "", artist_raw).strip()
                if not is_commercial_wikimedia_license(lic_short):
                    continue
                if img_url and (height >= 800 or width >= 800) and not img_url.lower().endswith(".svg"):
                    img_resp = requests.get(img_url, headers={"User-Agent": f"BibleReelsBot/1.0 ({ua_contact})"}, timeout=15)
                    if img_resp.status_code == 200 and len(img_resp.content) > 20000:
                        cached_file.write_bytes(img_resp.content)
                        record_image_provenance(
                            cached_file,
                            provider="wikimedia_commons",
                            source_url=img_url,
                            author=artist or "Wikimedia Commons Contributor",
                            license_name=lic_short,
                            commercial_use=True,
                        )
                        log.info(f"Arte Sacra obtida via Wikimedia Commons ({lic_short}): {cached_file.name}")
                        return cached_file
    except Exception as exc:
        log.warning(f"Wikimedia Commons fallback falhou: {exc}")

    return None


def _try_fetch_stock_vertical(clean_prompt: str, reference: str, cached_file: Path, channel_niche: str | None = None) -> Path | None:
    """4ª Opção: Pexels / Pixabay API para imagens verticais de alta resolução."""
    is_gospel = (channel_niche or "").lower().strip() == "gospel"
    # A. Pexels API
    if PEXELS_API_KEY:
        try:
            query = "nature sunrise mountains landscape morning light" if is_gospel else "church candle stained glass sanctuary cross"
            url = f"https://api.pexels.com/v1/search?query={quote(query)}&orientation=portrait&per_page=10"
            resp = requests.get(url, headers={"Authorization": PEXELS_API_KEY}, timeout=12)
            if resp.status_code == 200:
                photos = resp.json().get("photos", [])
                if photos:
                    pick = photos[int(hashlib.md5(reference.encode()).hexdigest(), 16) % len(photos)]
                    img_url = pick.get("src", {}).get("large2x") or pick.get("src", {}).get("portrait")
                    if img_url:
                        dl = requests.get(img_url, timeout=15)
                        if dl.status_code == 200 and len(dl.content) > 20000:
                            cached_file.write_bytes(dl.content)
                            record_image_provenance(
                                cached_file,
                                provider="pexels",
                                source_url=pick.get("url") or img_url,
                                author=pick.get("photographer", "Pexels Photographer"),
                                license_name="Pexels License (uso comercial permitido)",
                                commercial_use=True,
                            )
                            log.info(f"Fundo temático vertical obtido via Pexels API: {cached_file.name}")
                            return cached_file
        except Exception as exc:
            log.warning(f"Pexels API falhou: {exc}")

    # B. Pixabay API
    if PIXABAY_API_KEY:
        try:
            query = "nature sunrise mountains open sky peace" if is_gospel else "church sanctuary stained glass prayer"
            url = f"https://pixabay.com/api/?key={PIXABAY_API_KEY}&q={quote(query)}&image_type=photo&orientation=vertical&per_page=10"
            resp = requests.get(url, timeout=12)
            if resp.status_code == 200:
                hits = resp.json().get("hits", [])
                if hits:
                    pick = hits[int(hashlib.md5(reference.encode()).hexdigest(), 16) % len(hits)]
                    img_url = pick.get("largeImageURL")
                    if img_url:
                        dl = requests.get(img_url, timeout=15)
                        if dl.status_code == 200 and len(dl.content) > 20000:
                            cached_file.write_bytes(dl.content)
                            record_image_provenance(
                                cached_file,
                                provider="pixabay",
                                source_url=pick.get("pageURL") or img_url,
                                author=pick.get("user", "Pixabay Contributor"),
                                license_name="Pixabay Content License (uso comercial permitido)",
                                commercial_use=True,
                            )
                            log.info(f"Fundo temático vertical obtido via Pixabay API: {cached_file.name}")
                            return cached_file
        except Exception as exc:
            log.warning(f"Pixabay API falhou: {exc}")

    return None


def _try_fetch_unsplash_fallback(clean_prompt: str, reference: str, cached_file: Path, channel_niche: str | None = None) -> Path | None:
    """5ª Opção: Acervo curado Unsplash de alta resolução para redundância total."""
    is_gospel = (channel_niche or "").lower().strip() == "gospel"
    try:
        nature_fallbacks = [
            # Natureza Celestial Bíblica (Montanhas, Alvorada, Luz Divina, Sem ícones)
            "https://images.unsplash.com/photo-1464822759023-fed622ff2c3b?w=1080&h=1920&fit=crop",  # Montanhas e amanhecer
            "https://images.unsplash.com/photo-1507525428034-b723cf961d3e?w=1080&h=1920&fit=crop",  # Mar sereno ao entardecer
            "https://images.unsplash.com/photo-1437719417032-8595fd9e9dc6?w=1080&h=1920&fit=crop",  # Floresta com raios divinos
            "https://images.unsplash.com/photo-1470252649378-9c29740c9fa8?w=1080&h=1920&fit=crop",  # Campos dourados de trigo
            "https://images.unsplash.com/photo-1518495973542-4542c06a5843?w=1080&h=1920&fit=crop",  # Sol entre as folhas
            "https://images.unsplash.com/photo-1499346030926-9a72daac6c63?w=1080&h=1920&fit=crop",  # Céu dourado de esperança
            "https://images.unsplash.com/photo-1506744038136-46273834b3fb?w=1080&h=1920&fit=crop",  # Vale verdejante e paz
            "https://images.unsplash.com/photo-1500534314209-a25ddb2bd429?w=1080&h=1920&fit=crop",  # Céu aberto e caminho sereno
        ]
        catholic_fallbacks = [
            # Arte Sacra & Atmosfera Litúrgica (Velas, Vitrais, Catedral)
            "https://images.unsplash.com/photo-1548625361-16a70a8d8745?w=1080&h=1920&fit=crop",  # Luz divina e velas no altar
            "https://images.unsplash.com/photo-1519817650390-64a93db51149?w=1080&h=1920&fit=crop",  # Vitral sacro e raios de sol
            "https://images.unsplash.com/photo-1438232992991-995b7058bbb3?w=1080&h=1920&fit=crop",  # Bíblia sagrada sob luz de velas
            "https://images.unsplash.com/photo-1507692049790-de58290a4334?w=1080&h=1920&fit=crop",  # Catedral e teto gótico celestial
        ]
        fallbacks = nature_fallbacks if is_gospel else (catholic_fallbacks + nature_fallbacks)
        pick_idx = int(hashlib.md5((reference or clean_prompt).encode("utf-8")).hexdigest(), 16) % len(fallbacks)
        unsplash_url = fallbacks[pick_idx]

        resp_u = requests.get(unsplash_url, timeout=15)
        if resp_u.status_code == 200 and len(resp_u.content) > 15000:
            cached_file.write_bytes(resp_u.content)
            record_image_provenance(
                cached_file,
                provider="unsplash",
                source_url=unsplash_url,
                author="Unsplash Contributor",
                license_name="Unsplash License (uso comercial permitido)",
                commercial_use=True,
            )
            log.info(f"Fundo temático obtido via Unsplash ({pick_idx}): {cached_file.name}")
            return cached_file
    except Exception as exc:
        log.warning(f"Fallback Unsplash falhou: {exc}")

    return None


def _is_cached_ai_image(file_path: Path) -> bool:
    """Verifica no PROVENANCE.jsonl se o arquivo foi realmente gerado por modelo de IA."""
    if not PROVENANCE_FILE.is_file():
        return False
    try:
        fname = file_path.name
        with open(PROVENANCE_FILE, "r", encoding="utf-8") as f:
            for line in reversed(f.readlines()):
                if fname in line:
                    data = json.loads(line)
                    if data.get("file") == fname:
                        return data.get("provider") in ("cloudflare_workers_ai", "huggingface")
    except Exception:
        pass
    return False


def get_thematic_background(
    visual_prompt: str,
    reference: str = "",
    theme: str = "general",
    post_id: int | None = None,
    slide_index: int | None = None,
    narrator_style: str = "classic",
    ai_only: bool = False,
    channel_niche: str | None = None,
) -> Path | None:
    """
    Obtém uma imagem de fundo 9:16 (1080x1920) em cascata resiliente de 5 etapas:
    1º: Cloudflare Workers AI (FLUX.1 Schnell nativo 9:16)
    2º: Hugging Face Serverless (FLUX.1 Schnell)
    3º: Wikimedia Commons Sacred Art (Domínio público / CC0 / CC BY) [apenas Católico]
    4º: Pexels / Pixabay API (Stock vertical comercial, filtrado por nicho)
    5º: Unsplash (Fallback fotográfico curado rotativo por nicho)
    """
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    is_gospel = (channel_niche or "").lower().strip() == "gospel"

    clean_prompt = (visual_prompt or "").strip()
    if not clean_prompt:
        if is_gospel:
            clean_prompt = f"Majestic modern nature landscape, radiant morning sunlight over mountains, peaceful hope, inspiring {reference}"
        else:
            clean_prompt = f"Serene cinematic sacred landscape, peaceful celestial sunlight, holy divine atmosphere, inspiring {reference}"

    # Chave de cache inclui nicho, referência, post_id, slide_index e estilo 3D quando aplicável
    niche_tag = f"_{channel_niche.lower()}" if channel_niche else ""
    style_tag = f"_{narrator_style}" if narrator_style in ("mascot", "first_person") else ""
    cache_key = f"{clean_prompt}_{reference}_{post_id or ''}_{slide_index or ''}{niche_tag}{style_tag}"
    p_hash = hashlib.md5(cache_key.strip().lower().encode("utf-8")).hexdigest()[:16]
    cached_file = CACHE_DIR / f"bg_{p_hash}.jpg"
    if cached_file.is_file() and cached_file.stat().st_size > 15000:
        if not ai_only or _is_cached_ai_image(cached_file):
            return cached_file

    # Variação estilística rotativa conforme nicho do canal
    seed = int(hashlib.md5(cache_key.encode("utf-8")).hexdigest()[:8], 16)
    if narrator_style in ("mascot", "first_person"):
        style_suffix = (
            "stylized 3D animated film aesthetic, expressive cinematic 3D character render, "
            "sacred cinematic biblical scene, soft subsurface scattering, warm golden divine lighting, 8k"
        )
    elif is_gospel:
        gospel_styles = [
            "cinematic photography of majestic mountains at sunrise, golden morning light, volumetric holy sunbeams, hope and serenity, 8k vertical 9:16, no statues, no icons, no stained glass",
            "open landscape at dawn, tranquil holy atmosphere, celestial sunbeams piercing soft clouds, radiant faith, 8k vertical 9:16, no text, no cross",
            "warm golden morning light on open Bible on rustic wooden table, peaceful devotional morning atmosphere, 8k vertical 9:16, no icons",
            "peaceful golden sky at dusk, warm celestial light, reverent serene hope, majestic divine peace, 8k vertical 9:16, no statues",
            "majestic green valley, peaceful river under clear radiant sky, blooming nature, divine provision, 8k vertical 9:16, no text",
        ]
        style_suffix = gospel_styles[seed % len(gospel_styles)]
    else:
        catholic_styles = [
            "cinematic biblical photography, golden hour morning light, volumetric holy rays, 8k",
            "classical Renaissance sacred masterpiece, reverent oil painting, Caravaggio chiaroscuro lighting, fine detail",
            "majestic biblical landscape at dawn, tranquil holy atmosphere, celestial sunbeams piercing soft clouds, 8k",
            "ancient sacred sanctuary, radiant stained glass cathedral illumination, glowing divine ambiance, 8k",
            "peaceful celestial atmosphere of divine grace, ethereal golden particles, reverent serenity, masterpiece",
        ]
        style_suffix = catholic_styles[seed % len(catholic_styles)]

    # Refinamento estético puramente positivo (FLUX.1 não aceita prompt negativo na string)
    positive_aesthetic = ", serene peaceful facial expression, gentle reverence, closed mouth in silent prayer, noble graceful features, pristine anatomy, sharp focus, 8k"
    negative_clause = ", no statues, no icons, no stained glass, no crucifix" if is_gospel else ""
    full_prompt = (
        f"{clean_prompt}, {style_suffix}, vertical 9:16 aspect ratio, masterpiece, no text, no words, no watermark{negative_clause}{positive_aesthetic}"
    )

    log.info(f"Buscando/gerando fundo temático ({'GOSPEL' if is_gospel else 'CATÓLICO'}) para '{reference or clean_prompt[:35]}...' (seed={seed % 10000})")

    # 1. Cloudflare Workers AI (FLUX.1 Schnell)
    bg = _try_generate_cloudflare_flux(full_prompt, cached_file)
    if bg:
        return bg

    # 2. Hugging Face Inference API (FLUX.1 Schnell)
    bg = _try_generate_huggingface_flux(full_prompt, cached_file)
    if bg:
        return bg

    if ai_only:
        log.info(f"Modo ai_only=True: modelos generativos falharam ou sem cota para '{reference}'. Abortando fallback generico.")
        return None

    # 3. Wikimedia Commons Sacred Art (apenas Católico; Gospel nunca usa ícones/arte sacra medieval)
    if not is_gospel:
        bg = _try_fetch_wikimedia_sacred_art(clean_prompt, reference, cached_file)
        if bg:
            return bg

    # 4. Pexels / Pixabay API (filtrado por nicho)
    bg = _try_fetch_stock_vertical(clean_prompt, reference, cached_file, channel_niche=channel_niche)
    if bg:
        return bg

    # 5. Fallback Unsplash (filtrado por nicho)
    return _try_fetch_unsplash_fallback(clean_prompt, cache_key, cached_file, channel_niche=channel_niche)
