import json
from pathlib import Path
import subprocess
from unittest.mock import patch

import pytest

from src.media_gen.scene_animator import _extract_video_url_from_gradio_output
from src.story import musical_builder
from src.story.musical_preset import estimate_episode_cost
from src.story.script_writer import generate_musical_kids_script, validate_musical_script


def _make_silent_mp3(out_path: Path, dur_sec: float = 12.0) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i", f"sine=frequency=440:duration={dur_sec}",
            "-c:a", "libmp3lame", "-b:a", "96k", str(out_path),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    return out_path


def test_estimate_episode_cost_presets():
    c_std_30 = estimate_episode_cost("hybrid_standard", num_unique_scenes=4, duration_target=30)
    assert c_std_30["music_model"] == "lyria-3-clip-preview"
    assert c_std_30["music_usd"] == 0.04
    assert c_std_30["images_usd"] == pytest.approx(4 * 0.0336, rel=1e-3)
    assert c_std_30["requires_paid_confirmation"] is True

    c_std_120 = estimate_episode_cost("hybrid_standard", num_unique_scenes=8, duration_target=120, use_batch_images=True)
    assert c_std_120["music_model"] == "lyria-3.5"
    assert c_std_120["music_usd"] == 0.08
    assert c_std_120["images_usd"] == pytest.approx(8 * 0.0168, rel=1e-3)

    c_eco = estimate_episode_cost("hybrid_eco", num_unique_scenes=8, duration_target=95)
    assert c_eco["images_usd"] == 0.0
    assert c_eco["music_usd"] == 0.08

    c_free = estimate_episode_cost("free_upload", num_unique_scenes=8, duration_target=95, has_custom_audio=True)
    assert c_free["total_usd"] == 0.0
    assert c_free["requires_paid_confirmation"] is False


def test_musical_scripts_all_three_modes_and_safety(tmp_path):
    s_idea = generate_musical_kids_script(
        input_mode="idea",
        content="A ovelhinha Pipoca ensina a dividir os brinquedos",
        duration_target=30,
        aspect_ratio="both",
        allow_network=False,
    )
    assert len(s_idea.scenes) == 4
    assert s_idea.aspect_ratio == "both"

    s_pass = generate_musical_kids_script(
        input_mode="passage",
        content="Daniel na cova dos leões",
        reference="Dn 6,16-23",
        duration_target=95,
        aspect_ratio="16:9",
        characters=["leaozinho"],
        allow_network=False,
    )
    assert len(s_pass.scenes) >= 8
    assert s_pass.unique_scene_count < len(s_pass.scenes)

    mp3 = _make_silent_mp3(tmp_path / "custom.mp3", dur_sec=16.0)
    s_music = generate_musical_kids_script(
        input_mode="music",
        content="Canção da Alegria",
        custom_audio_path=str(mp3),
        custom_lyrics="Linha um alegre\nLinha dois feliz\nLinha três de fé\nLinha quatro amém",
        allow_network=False,
    )
    assert s_music.input_mode == "music"
    assert s_music.duration_target == 16

    with pytest.raises(ValueError):
        validate_musical_script({
            "title": "História de terror",
            "reference": "Teste",
            "scenes": [
                {"n": 1, "lyric_lines": ["a"], "visual_en": "lamb"},
                {"n": 2, "lyric_lines": ["b"], "visual_en": "lamb"},
            ],
        })


def test_gradio_url_normalization():
    raw = [{"video": {"url": "https://example.hf.space/g/gradio_api/file=/tmp/gradio/abc/out.mp4"}}]
    url = _extract_video_url_from_gradio_output(raw, "https://example.hf.space")
    assert url == "https://example.hf.space/gradio_api/file=/tmp/gradio/abc/out.mp4"


def test_paid_confirmation_guard_and_dual_format_offline_render(tmp_path, monkeypatch):
    monkeypatch.setattr(musical_builder, "KIDS_PROJECTS_DIR", tmp_path / "projects")
    monkeypatch.setattr(musical_builder, "OUTPUT_VIDEOS", tmp_path / "videos")

    # 1. Trava de custo: hybrid_standard sem confirm_paid=True DEVE bloquear
    draft_paid = musical_builder.create_musical_draft(
        input_mode="idea",
        content="Pipoca canta feliz",
        preset_id="hybrid_standard",
        duration_target=30,
        aspect_ratio="both",
        allow_network_llm=False,
    )
    with pytest.raises(PermissionError):
        musical_builder.render_musical_episode(draft_paid["slug"], confirm_paid=False, allow_network=False)

    # 2. Render offline completo Dual-Format (free_upload com MP3 sintético, allow_network=False -> Ken Burns)
    mp3 = _make_silent_mp3(tmp_path / "song.mp3", dur_sec=14.0)
    draft_free = musical_builder.create_musical_draft(
        input_mode="music",
        content="Canção da Pipoca",
        custom_audio_path=mp3,
        custom_lyrics="Oi amiguinhos!\nEu sou a Pipoca!\nJesus te ama!\nSempre com você!",
        preset_id="free_upload",
        aspect_ratio="both",
        allow_network_llm=False,
    )
    res = musical_builder.render_musical_episode(
        draft_free["slug"],
        confirm_paid=False,
        on_quota_exhausted="ken_burns",
        allow_network=False,
    )
    assert res["status"] == "completed"
    assert Path(res["outputs"]["16x9"]).is_file()
    assert Path(res["outputs"]["9x16"]).is_file()


def test_pause_and_resume_on_zerogpu_quota(tmp_path, monkeypatch):
    monkeypatch.setattr(musical_builder, "KIDS_PROJECTS_DIR", tmp_path / "projects")
    monkeypatch.setattr(musical_builder, "OUTPUT_VIDEOS", tmp_path / "videos")

    mp3 = _make_silent_mp3(tmp_path / "song2.mp3", dur_sec=12.0)
    draft = musical_builder.create_musical_draft(
        input_mode="music",
        content="Teste Pausa",
        custom_audio_path=mp3,
        preset_id="free_upload",
        aspect_ratio="16:9",
        allow_network_llm=False,
    )

    call_count = {"n": 0}

    def fake_render_img(**kwargs):
        p = Path(kwargs["cache_dir"]) / f"scene_{kwargs['scene_number']:02d}.jpg"
        p.parent.mkdir(parents=True, exist_ok=True)
        from PIL import Image
        Image.new("RGB", (640, 360), (120, 180, 220)).save(p)
        return p, "cache"

    def fake_hf_i2v(image_path, **kwargs):
        call_count["n"] += 1
        if call_count["n"] <= 2:
            out = Path(kwargs["cache_dir"]) / f"anim_{call_count['n']}.mp4"
            out.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=blue:s=320x180:d=3", "-c:v", "libx264", str(out)],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            return out, False
        return None, True  # Simula cota ZeroGPU esgotada na cena 3

    with patch.object(musical_builder, "render_scene_image", side_effect=fake_render_img), \
         patch.object(musical_builder, "animate_image_hf_i2v", side_effect=fake_hf_i2v):
        paused = musical_builder.render_musical_episode(
            draft["slug"], confirm_paid=True, on_quota_exhausted="pause", allow_network=True
        )
        assert paused["status"] == "paused_waiting_quota"
        assert len(paused["animated_clips"]) == 2

        # Simula retomada no dia seguinte (cenas 1 e 2 não devem ser refeitas)
        def fake_hf_resume(image_path, **kwargs):
            call_count["n"] += 1
            out = Path(kwargs["cache_dir"]) / f"anim_resumed_{call_count['n']}.mp4"
            subprocess.run(
                ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=green:s=320x180:d=3", "-c:v", "libx264", str(out)],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            return out, False

        with patch.object(musical_builder, "animate_image_hf_i2v", side_effect=fake_hf_resume):
            done = musical_builder.render_musical_episode(
                draft["slug"], confirm_paid=True, on_quota_exhausted="pause", allow_network=True
            )
            assert done["status"] == "completed"
            assert len(done["animated_clips"]) == 4
            assert Path(done["outputs"]["16x9"]).is_file()
            assert call_count["n"] == 5  # 2 iniciais + 1 falha na cena 3 + 2 na retomada (cenas 3 e 4)
