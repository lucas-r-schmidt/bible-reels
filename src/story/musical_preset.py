"""
src/story/musical_preset.py
---------------------------
Definições dos presets do Estúdio Musical Infantil e calculadora transparente de custos.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from config.settings import USD_TO_BRL_ESTIMATE

GEMINI_LITE_IMAGE_USD_STANDARD = 0.0336
GEMINI_LITE_IMAGE_USD_BATCH = 0.0168
LYRIA_CLIP_30S_USD = 0.04
LYRIA_FULL_SONG_USD = 0.08


@dataclass(frozen=True)
class MusicalPresetConfig:
    id: str
    label: str
    description: str
    image_provider: str  # "gemini_lite" | "cloudflare_flux"
    music_provider: str  # "lyria" | "user_audio"
    animation_provider: str  # "hf_wan22_zero"
    image_unit_usd: float


MUSICAL_PRESETS: dict[str, MusicalPresetConfig] = {
    "hybrid_standard": MusicalPresetConfig(
        id="hybrid_standard",
        label="Híbrido Padrão (Gemini Imagens + Lyria 3 + Wan 2.2 Grátis)",
        description="Melhor custo-benefício: imagens consistentes via Gemini Flash Lite, música cantada Lyria 3 e animação 3D gratuita via Hugging Face ZeroGPU.",
        image_provider="gemini_lite",
        music_provider="lyria",
        animation_provider="hf_wan22_zero",
        image_unit_usd=GEMINI_LITE_IMAGE_USD_STANDARD,
    ),
    "hybrid_eco": MusicalPresetConfig(
        id="hybrid_eco",
        label="Híbrido Econômico (FLUX Grátis + Lyria 3 + Wan 2.2 Grátis)",
        description="Gasta apenas na música cantada Lyria 3; imagens via Cloudflare FLUX e animação via Hugging Face ZeroGPU saem por $0,00.",
        image_provider="cloudflare_flux",
        music_provider="lyria",
        animation_provider="hf_wan22_zero",
        image_unit_usd=0.0,
    ),
    "free_upload": MusicalPresetConfig(
        id="free_upload",
        label="100% Grátis (Música Enviada + FLUX + Wan 2.2 Grátis)",
        description="Custo zero: usa seu próprio MP3/WAV (ex.: ACE-Step/Kaggle) com imagens FLUX e animação Wan 2.2 ZeroGPU.",
        image_provider="cloudflare_flux",
        music_provider="user_audio",
        animation_provider="hf_wan22_zero",
        image_unit_usd=0.0,
    ),
}


def get_musical_preset(preset_id: str | None = None) -> MusicalPresetConfig:
    key = (preset_id or "hybrid_standard").strip().lower()
    return MUSICAL_PRESETS.get(key, MUSICAL_PRESETS["hybrid_standard"])


def select_lyria_model(duration_target: int) -> tuple[str, float]:
    """Escolhe entre Lyria 3 Clip (30s, $0.04) e Lyria 3.5 (~2min, $0.08)."""
    if int(duration_target or 30) <= 35:
        return "lyria-3-clip-preview", LYRIA_CLIP_30S_USD
    return "lyria-3.5", LYRIA_FULL_SONG_USD


def estimate_episode_cost(
    preset_id: str,
    num_unique_scenes: int,
    duration_target: int = 30,
    has_custom_audio: bool = False,
    cached_images_count: int = 0,
    has_cached_music: bool = False,
    use_batch_images: bool = False,
    usd_to_brl: float | None = None,
) -> dict[str, Any]:
    """
    Calcula o custo exato estimado em USD e BRL antes da execução de mídia paga.
    """
    preset = get_musical_preset(preset_id)
    fx = float(usd_to_brl or USD_TO_BRL_ESTIMATE)

    billable_images = max(0, int(num_unique_scenes) - max(0, int(cached_images_count)))
    img_unit = (
        GEMINI_LITE_IMAGE_USD_BATCH
        if (preset.image_provider == "gemini_lite" and use_batch_images)
        else preset.image_unit_usd
    )
    images_usd = round(billable_images * img_unit, 4)

    if has_custom_audio or has_cached_music or preset.music_provider == "user_audio":
        music_model = "user_audio" if has_custom_audio or preset.music_provider == "user_audio" else "cached"
        music_usd = 0.0
    else:
        music_model, music_usd = select_lyria_model(duration_target)

    animation_usd = 0.0
    total_usd = round(images_usd + music_usd + animation_usd, 4)
    total_brl = round(total_usd * fx, 2)

    return {
        "preset": asdict(preset),
        "num_unique_scenes": int(num_unique_scenes),
        "billable_images": billable_images,
        "image_unit_usd": img_unit,
        "images_usd": images_usd,
        "music_model": music_model,
        "music_usd": music_usd,
        "animation_usd": animation_usd,
        "total_usd": total_usd,
        "total_brl": total_brl,
        "requires_paid_confirmation": total_usd > 0.0,
    }
