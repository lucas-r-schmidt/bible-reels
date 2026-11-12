from pathlib import Path
from unittest.mock import patch

from src.processor.ai_formatter import append_ai_disclosure
from src.publisher import buffer_api


def test_append_ai_disclosure_adds_marker_once():
    out = append_ai_disclosure("Versículo do dia\n\n#fe", enabled=True)
    assert "auxílio de IA" in out
    assert "#IA" in out
    assert append_ai_disclosure(out, enabled=True) == out


def test_append_ai_disclosure_respects_disabled():
    assert append_ai_disclosure("Texto", enabled=False) == "Texto"


def test_buffer_graphql_defaults_ai_disclosure_true(monkeypatch):
    monkeypatch.delenv("BUFFER_AI_DISCLOSURE", raising=False)
    query = buffer_api._build_create_post(
        channel_id="ch-1",
        service="tiktok",
        text="Legenda",
        media_urls=["https://example.com/v.mp4"],
        is_video=True,
    )
    assert "isAiGenerated: true" in query


def test_login_tiktok_isolated_from_scripts_root():
    assert not Path("scripts/login_tiktok.py").exists()
    assert Path("scripts/dev_only/login_tiktok.py").is_file()
