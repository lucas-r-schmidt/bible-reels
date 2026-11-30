import base64
import io
import json
from pathlib import Path
import subprocess
from unittest.mock import MagicMock, patch

from PIL import Image

from src.story.script_writer import validate_story_script
from src.story.story_builder import build_story_video


def _make_b64_png(color: tuple[int, int, int]) -> str:
    im = Image.new("RGB", (540, 960), color)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    # Garante >10KB para passar validação de cache
    data = buf.getvalue()
    if len(data) < 12000:
        im2 = Image.new("RGB", (540, 960))
        pix = im2.load()
        for y in range(960):
            for x in range(540):
                pix[x, y] = ((color[0] + x) % 255, (color[1] + y) % 255, (color[2] + x + y) % 255)
        buf = io.BytesIO()
        im2.save(buf, format="PNG")
        data = buf.getvalue()
    return base64.b64encode(data).decode("ascii")


def test_story_pipeline_end_to_end_mocked_providers(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("src.story.scene_renderer.CLOUDFLARE_ACCOUNT_ID", "acc-test")
    monkeypatch.setattr("src.story.scene_renderer.CLOUDFLARE_API_TOKEN", "tok-test")

    b64_imgs = [
        _make_b64_png((30, 60, 120)),
        _make_b64_png((70, 90, 130)),
        _make_b64_png((200, 160, 80)),
    ]
    call_counter = {"n": 0}

    def fake_cf_post(url, **kwargs):
        idx = call_counter["n"] % len(b64_imgs)
        call_counter["n"] += 1
        resp = MagicMock(status_code=200)
        resp.json.return_value = {"success": True, "result": {"image": b64_imgs[idx]}}
        return resp

    def fake_tts_seg(text, output_path, voice="pt-BR-AntonioNeural", rate="+0%", pitch="+0Hz"):
        output_path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=24000:duration=1.6",
                "-c:a", "libmp3lame", "-b:a", "96k",
                str(output_path),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return output_path, [(0.0, 1.5, text)]

    script = validate_story_script(
        {
            "title": "Teste Tempestade",
            "reference": "Mc 4,35-41",
            "mode": "story",
            "characters": ["jesus", "discipulos"],
            "scenes": [
                {"n": 1, "narration": "Jesus entrou no barco ao entardecer.", "location": "mar_galileia_barco_pesca", "visual_en": "wooden boat at dusk", "seconds": 3},
                {"n": 2, "narration": "O vento forte sacudiu o mar.", "location": "mar_galileia_barco_pesca", "visual_en": "stormy waves on lake", "seconds": 3},
                {"n": 3, "narration": "Silêncio e paz voltaram sobre as águas.", "location": "mar_galileia_barco_pesca", "visual_en": "calm moonlight lake", "shot_type": "close", "characters": ["jesus"], "seconds": 3},
            ],
        }
    )

    out_dir = tmp_path / "story_out"
    cache_dir = tmp_path / "story_cache"

    with (
        patch("src.story.scene_renderer.requests.post", side_effect=fake_cf_post),
        patch("src.story.story_builder._generate_narration_segment", side_effect=fake_tts_seg),
        patch("src.story.story_builder.select_audio_track", return_value=None),
    ):
        result = build_story_video(
            script=script,
            output_dir=out_dir,
            slug="poc_test",
            allow_network_images=True,
            allow_placeholder_fallback=False,
            enable_particles=False,
            cache_dir=cache_dir,
        )

    video_path = Path(result["video_path"])
    sheet_path = Path(result["contact_sheet_path"])
    meta_path = Path(result["metadata_path"])
    prov_file = cache_dir / "PROVENANCE.jsonl"

    assert video_path.is_file() and video_path.stat().st_size > 10000
    assert sheet_path.is_file()
    assert meta_path.is_file()
    assert prov_file.is_file()

    assert result["scene_providers"] == ["cloudflare_workers_ai"] * 3
    assert "auxílio de ia" in result["caption"].lower()
    assert "#ia" in result["caption"].lower()

    prov_rows = [json.loads(line) for line in prov_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(prov_rows) == 3
    assert all(r["provider"] == "cloudflare_workers_ai" and r["commercial_use"] is True for r in prov_rows)

    probe = json.loads(
        subprocess.check_output(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "stream=codec_type,width,height:format=duration",
                "-of", "json",
                str(video_path),
            ],
            text=True,
        )
    )
    streams = probe["streams"]
    v_streams = [s for s in streams if s["codec_type"] == "video"]
    a_streams = [s for s in streams if s["codec_type"] == "audio"]
    assert len(v_streams) == 1
    assert len(a_streams) == 1
    assert v_streams[0]["width"] == 1080
    assert v_streams[0]["height"] == 1920
    dur = float(probe["format"]["duration"])
    assert 4.5 <= dur <= 9.0


def test_default_story_style_is_3d_animated():
    from config import settings

    assert settings.STORY_STYLE == "3d_animated"


def test_story_hud_footer_excludes_ai_label_while_caption_keeps_it(tmp_path: Path):
    from PIL import ImageDraw
    from src.story.story_builder import _generate_story_hud_overlays

    drawn_texts: list[str] = []
    orig_text = ImageDraw.ImageDraw.text

    def spy_text(self, xy, text, *args, **kwargs):
        drawn_texts.append(str(text))
        return orig_text(self, xy, text, *args, **kwargs)

    with patch.object(ImageDraw.ImageDraw, "text", spy_text):
        intro_p, footer_p = _generate_story_hud_overlays(
            title="A Tempestade Acalmada",
            reference="Mc 4,35-41",
            mode="story",
            disclosure_label="Ilustração gerada por IA",
            output_dir=tmp_path / "hud_clean",
        )

    assert intro_p.is_file() and footer_p.is_file()
    joined = " | ".join(drawn_texts).lower()
    assert "gerada por ia" not in joined
    assert "reconstrução artística" not in joined
    assert "mc 4,35-41" in joined
    assert "@biblia.reels" in joined


def test_render_scene_image_never_caches_placeholder_and_raises_on_quota(tmp_path: Path, monkeypatch):
    import hashlib
    import pytest
    from src.story.scene_renderer import render_scene_image

    monkeypatch.setattr("src.story.scene_renderer.CLOUDFLARE_ACCOUNT_ID", "acc-test")
    monkeypatch.setattr("src.story.scene_renderer.CLOUDFLARE_API_TOKEN", "tok-test")
    monkeypatch.setattr("src.story.scene_renderer.HUGGINGFACE_API_TOKEN", "")

    prompt = "3D animated Sea of Galilee"
    cache_key = "test_key"
    digest = hashlib.md5(f"{cache_key}_{prompt}".encode("utf-8")).hexdigest()[:16]
    legacy_png = tmp_path / f"scene_01_{digest}.png"
    legacy_png.write_bytes(b"x" * 20000)

    cf_429 = MagicMock(status_code=429, text='{"errors":[{"message":"used up your daily free allocation"}]}')
    with patch("src.story.scene_renderer.requests.post", return_value=cf_429):
        with pytest.raises(RuntimeError, match="Cloudflare HTTP 429"):
            render_scene_image(
                prompt=prompt,
                cache_key=cache_key,
                cache_dir=tmp_path,
                allow_network=True,
                allow_placeholder_fallback=False,
                scene_number=1,
            )

    # Modo offline com placeholder usa prefixo placeholder_ e não scene_
    p_path, provider = render_scene_image(
        prompt=prompt,
        cache_key=cache_key,
        cache_dir=tmp_path,
        allow_network=False,
        allow_placeholder_fallback=True,
        scene_number=1,
    )
    assert provider == "local_placeholder"
    assert p_path.name.startswith("placeholder_01_")
