import json
from pathlib import Path

from scripts.audit_licenses import audit_audio_directory, audit_theme_map
from src.media_gen.video_builder import (
    AUDIO_THEME_MAP,
    get_available_audio_tracks,
    select_audio_track,
)


def test_no_worship_tracks_in_theme_map():
    assert "worship" not in AUDIO_THEME_MAP
    assert audit_theme_map() == []


def test_unlicensed_audio_files_are_ignored(tmp_path: Path):
    (tmp_path / "unlicensed.mp3").write_bytes(b"fake-mp3")
    (tmp_path / "LICENSES.json").write_text(json.dumps({"tracks": []}), encoding="utf-8")

    assert get_available_audio_tracks(audio_dir=tmp_path) == []
    assert select_audio_track("gospel", audio_dir=tmp_path) is None


def test_non_commercial_audio_is_ignored(tmp_path: Path):
    (tmp_path / "nc_track.mp3").write_bytes(b"fake-mp3")
    manifest = {
        "tracks": [
            {
                "filename": "nc_track.mp3",
                "title": "NC Track",
                "author": "Artist",
                "source_url": "https://example.com/nc",
                "license": "CC BY-NC 4.0",
                "commercial_use": False,
                "verified_at": "2026-11-11",
            }
        ]
    }
    (tmp_path / "LICENSES.json").write_text(json.dumps(manifest), encoding="utf-8")

    assert get_available_audio_tracks(audio_dir=tmp_path) == []
    assert audit_audio_directory(tmp_path) != []


def test_licensed_commercial_audio_is_allowed(tmp_path: Path):
    track_path = tmp_path / "piano_cc0.mp3"
    track_path.write_bytes(b"fake-mp3")
    manifest = {
        "tracks": [
            {
                "filename": "piano_cc0.mp3",
                "title": "Peaceful Piano",
                "author": "Composer",
                "source_url": "https://example.com/cc0",
                "license": "CC0 1.0",
                "commercial_use": True,
                "verified_at": "2026-11-11",
            }
        ]
    }
    (tmp_path / "LICENSES.json").write_text(json.dumps(manifest), encoding="utf-8")

    tracks = get_available_audio_tracks(audio_dir=tmp_path)
    assert tracks == [track_path]
    assert select_audio_track("prayer", audio_dir=tmp_path) == track_path
    assert audit_audio_directory(tmp_path) == []


def test_audit_fails_on_unregistered_mp3(tmp_path: Path):
    (tmp_path / "rogue.mp3").write_bytes(b"fake-mp3")
    (tmp_path / "LICENSES.json").write_text(json.dumps({"tracks": []}), encoding="utf-8")

    errors = audit_audio_directory(tmp_path)
    assert any("rogue.mp3" in e for e in errors)
