from datetime import date
from pathlib import Path
import sqlite3
import subprocess
from unittest.mock import patch

from config.posting_schedule import resolve_weekly_story_mode
from main import run_story_pipeline
from src.story.places import load_places
from src.story.script_writer import STORY_CATALOG, pick_next_place_entry, pick_next_story_entry


def test_weekly_story_schedule_all_weekdays():
    # 2026-11-23 é segunda-feira (weekday=0)
    expected = {
        date(2026, 11, 23): None,     # seg
        date(2026, 11, 24): "story",  # ter
        date(2026, 11, 25): None,     # qua
        date(2026, 11, 26): "story",  # qui
        date(2026, 11, 27): None,     # sex
        date(2026, 11, 28): "story",  # sáb
        date(2026, 11, 29): "place",  # dom
    }
    for d, exp in expected.items():
        assert resolve_weekly_story_mode(d) == exp


def test_story_and_place_catalog_rotation():
    first = pick_next_story_entry([])
    assert first["key"] == STORY_CATALOG[0]["key"]

    second = pick_next_story_entry([first["reference"]])
    assert second["key"] == STORY_CATALOG[1]["key"]

    all_refs = [e["reference"] for e in STORY_CATALOG]
    recycled = pick_next_story_entry(all_refs)
    assert recycled["key"] == STORY_CATALOG[0]["key"]

    places = list(load_places().values())
    p1 = pick_next_place_entry([])
    assert p1["id"] == places[0]["id"]
    p2 = pick_next_place_entry([p1["name"]])
    assert p2["id"] == places[1]["id"]
    p_recycled = pick_next_place_entry([p["id"] for p in places])
    assert p_recycled["id"] == places[0]["id"]


def _fake_tts_seg(text, output_path, voice="pt-BR-AntonioNeural", rate="+0%", pitch="+0Hz"):
    output_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=24000:duration=1.2",
            "-c:a", "libmp3lame", "-b:a", "96k",
            str(output_path),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return output_path, [(0.0, 1.1, text)]


def test_run_story_pipeline_creates_draft_without_auto_dispatch(tmp_path: Path):
    db_file = tmp_path / "test_stories.db"
    out_root = tmp_path / "stories_out"

    with (
        patch("src.story.story_builder._generate_narration_segment", side_effect=_fake_tts_seg),
        patch("src.story.story_builder.select_audio_track", return_value=None),
    ):
        pid_story = run_story_pipeline(
            mode="story",
            passage="mc_4_35_41",
            make_video=False,
            dispatch=False,
            allow_network=False,
            db_path=db_file,
            output_root=out_root,
        )
        pid_place = run_story_pipeline(
            mode="place",
            place_id="mar_galileia_barco_pesca",
            make_video=False,
            dispatch=False,
            allow_network=False,
            db_path=db_file,
            output_root=out_root,
        )

    assert pid_story is not None and pid_story >= 1
    assert pid_place is not None and pid_place > pid_story

    conn = sqlite3.connect(str(db_file))
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """SELECT p.id, p.status, p.video_path, p.image_path, p.caption, v.source, v.translation
               FROM posts p JOIN verses v ON v.id = p.verse_id ORDER BY p.id"""
        ).fetchall()
        assert len(rows) == 2

        r_story, r_place = dict(rows[0]), dict(rows[1])
        assert r_story["source"] == "story"
        assert r_story["translation"] == "Story 3d_animated"
        assert r_story["status"] == "created"
        assert Path(r_story["video_path"]).is_file()
        assert Path(r_story["image_path"]).is_file()
        assert "#ia" in r_story["caption"].lower()
        assert "auxílio de ia" in r_story["caption"].lower()

        assert r_place["source"] == "place"
        assert r_place["status"] == "created"
        assert Path(r_place["video_path"]).is_file()
        assert Path(r_place["image_path"]).is_file()

        q_count = conn.execute("SELECT COUNT(*) FROM queue").fetchone()[0]
        assert q_count == 0
    finally:
        conn.close()


def test_run_story_pipeline_network_quota_failure_cleans_orphan_post(tmp_path: Path, monkeypatch):
    import pytest

    monkeypatch.setattr("src.story.scene_renderer.CLOUDFLARE_ACCOUNT_ID", "acc-test")
    monkeypatch.setattr("src.story.scene_renderer.CLOUDFLARE_API_TOKEN", "tok-test")
    monkeypatch.setattr("src.story.scene_renderer.HUGGINGFACE_API_TOKEN", "")

    db_file = tmp_path / "test_fail.db"
    out_root = tmp_path / "stories_fail"

    from unittest.mock import MagicMock
    cf_429 = MagicMock(status_code=429, text="quota exceeded")
    with patch("src.story.scene_renderer.requests.post", return_value=cf_429):
        with pytest.raises(RuntimeError, match="Cloudflare HTTP 429"):
            run_story_pipeline(
                mode="story",
                passage="mc_4_35_41",
                make_video=False,
                dispatch=False,
                allow_network=True,
                db_path=db_file,
                output_root=out_root,
            )

    conn = sqlite3.connect(str(db_file))
    try:
        assert conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0] == 0
    finally:
        conn.close()
