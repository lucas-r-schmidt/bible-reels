import pytest
from pathlib import Path
from src.media_gen.image_builder import (
    resolve_watermark_text,
    generate_hud_overlays,
    get_niche_theme,
    generate_post_image,
    generate_video_frame,
)


def test_resolve_watermark_by_channel_niche():
    # Gospel channel must resolve to @PalavraeGracaTV
    gospel_wm = resolve_watermark_text(channel_niche="gospel")
    assert "@PalavraeGracaTV" in gospel_wm
    assert "@biblia.reels" not in gospel_wm

    # Catholic channel must resolve to @biblia.reels
    catholic_wm = resolve_watermark_text(channel_niche="catholic")
    assert "@biblia.reels" in catholic_wm
    assert "@PalavraeGracaTV" not in catholic_wm

    # Default fallback must be Catholic (@biblia.reels)
    default_wm = resolve_watermark_text(channel_niche=None)
    assert "@biblia.reels" in default_wm

    # Explicit override takes precedence
    override_wm = resolve_watermark_text(channel_niche="gospel", watermark_text="Custom Brand")
    assert override_wm == "Custom Brand"


def test_get_niche_theme():
    gospel_theme = get_niche_theme("gospel")
    catholic_theme = get_niche_theme("catholic")

    assert gospel_theme["is_gospel"] is True
    assert catholic_theme["is_gospel"] is False

    assert "@PalavraeGracaTV" in gospel_theme["footer_text"]
    assert "Palavra diária" in catholic_theme["footer_text"]

    assert gospel_theme["pill_radius"] == 22
    assert catholic_theme["pill_radius"] == 18

    # Amber outline for Gospel vs gold for Catholic
    assert gospel_theme["pill_outline"] == (245, 158, 11, 235)
    assert catholic_theme["pill_outline"] == (212, 175, 55, 235)


def test_generate_hud_overlays_watermark(tmp_path):
    # Generates HUD with gospel channel niche
    intro_p, footer_p = generate_hud_overlays(
        post_id=999,
        reference="Salmo 46:1",
        badge_text="PROMESSA DO DIA",
        hook_title="DEUS É NOSSO REFÚGIO",
        output_dir=tmp_path,
        channel_niche="gospel",
    )
    assert intro_p.is_file()
    assert footer_p.is_file()


def test_generate_post_image_and_video_frame(tmp_path):
    # Generates static card
    img_p = generate_post_image(
        post_id=998,
        text="O Senhor é o meu pastor e nada me faltará.",
        reference="Salmo 23:1",
        output_path=tmp_path / "post_998.png",
        channel_niche="gospel",
    )
    assert img_p.is_file()

    # Generates video frame
    frame_p = generate_video_frame(
        post_id=998,
        reference="Salmo 23:1",
        badge_text="CAFÉ COM DEUS",
        hook_title="DESCANSE NO SENHOR",
        output_path=tmp_path / "vframe_998.png",
        channel_niche="gospel",
    )
    assert frame_p.is_file()
