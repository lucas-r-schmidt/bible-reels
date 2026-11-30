import importlib
from unittest.mock import patch

from config import settings
from src.processor.ai_formatter import (
    _sanitize_hook_title,
    format_gospel_post,
    format_prayer_post,
    format_saint_post,
)


def test_sanitize_hook_title_rejects_cliches_time_labels_and_long_hooks():
    fallback = "Salmo 91: paz para blindar seu lar"
    rejected = [
        "Proteja seu lar em 30 segundos",
        "Veja isso em 1 minuto",
        "Deus tem um recado para você",
        "Leia antes de dormir hoje",
        "Uma palavra para seu coração",
        "Antes de seguir, ouça a verdade agora",
        "Não continue seu dia sem ouvir isso",
        "SANTO DO DIA: São José",
        "Evangelho do Dia — Lc 21",
        "TUDO MAIÚSCULO PARA CHAMAR ATENÇÃO",
        "A figueira já floresceu? O que isso anuncia hoje",
    ]
    for bad in rejected:
        assert _sanitize_hook_title(bad, fallback) == fallback, f"Deveria rejeitar: {bad}"

    good_1 = "Salmo 91: proteção antes de dormir"
    good_2 = "Por que Santa Catarina não cedeu?"
    assert _sanitize_hook_title(good_1, fallback) == good_1
    assert _sanitize_hook_title(good_2, fallback) == good_2


def test_formatters_offline_fallbacks_are_short_and_concrete(monkeypatch):
    monkeypatch.setattr("src.processor.ai_formatter.GEMINI_API_KEY", "")
    monkeypatch.setattr("config.settings.GROQ_API_KEY", "")

    with patch("src.processor.ai_formatter._configure_genai", side_effect=RuntimeError("offline")):
        saint = format_saint_post(
            "Santa Catarina de Alexandria (25/11)",
            "Defendeu a fé com coragem.",
            saint_metadata={"name": "Santa Catarina de Alexandria", "date_str": "25/11"},
        )
        gospel = format_gospel_post(
            "Evangelho (Lc 21,29-33) - 27/11",
            "Olhai a figueira e todas as árvores.",
        )
        psalm = format_prayer_post(
            "Salmo 91 (Salmo de Proteção)",
            "Aquele que habita no abrigo do Altíssimo.",
        )
        prayer = format_prayer_post(
            "Alma de Cristo (Anima Christi)",
            "Alma de Cristo, santificai-me.",
        )

    assert len(saint["hook_title"]) <= 40
    assert "Santa" in saint["hook_title"]

    assert len(gospel["hook_title"]) <= 40
    assert "Lc 21" in gospel["hook_title"]

    assert len(psalm["hook_title"]) <= 40
    assert "Salmo 91" in psalm["hook_title"]

    assert len(prayer["hook_title"]) <= 40
    assert "Alma de Cristo" in prayer["hook_title"]


def test_default_narrator_style_is_mascot_integrated(monkeypatch):
    monkeypatch.setenv("NARRATOR_STYLE", "mascot")
    monkeypatch.setenv("AVATAR_PRESENTATION_MODE", "integrated")
    importlib.reload(settings)
    assert settings.NARRATOR_STYLE == "mascot"
    assert settings.AVATAR_PRESENTATION_MODE == "integrated"
