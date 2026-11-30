import json
from unittest.mock import MagicMock, patch

import pytest

from src.story.character_sheet import apply_character_consistency
from src.story.script_writer import (
    generate_story_script,
    get_curated_poc_script,
    validate_story_script,
)


def test_curated_poc_script_mc_4_35_41_valid():
    script = get_curated_poc_script("mc_4_35_41", mode="story")
    assert script.reference == "Mc 4,35-41"
    assert len(script.scenes) == 6
    assert 30 <= script.total_seconds <= 180
    assert any(s.shot_type == "close" and "jesus" in s.characters for s in script.scenes)


def test_validate_story_script_rejects_invalid_inputs():
    with pytest.raises(ValueError, match="Quantidade de cenas inválida"):
        validate_story_script(
            {
                "title": "Curto demais",
                "reference": "Mc 1,1",
                "scenes": [
                    {"n": 1, "narration": "Só uma cena.", "visual_en": "boat"},
                ],
            }
        )

    with pytest.raises(ValueError, match="narration"):
        validate_story_script(
            {
                "title": "Sem fala",
                "reference": "Mc 1,1",
                "scenes": [
                    {"n": 1, "narration": "", "visual_en": "boat"},
                    {"n": 2, "narration": "Ok", "visual_en": "sea"},
                    {"n": 3, "narration": "Ok", "visual_en": "sky"},
                ],
            }
        )

    with pytest.raises(ValueError, match="excede limite"):
        validate_story_script(
            {
                "title": "Longo demais",
                "reference": "Mc 1,1",
                "scenes": [
                    {"n": i, "narration": f"Cena {i}", "visual_en": "boat", "seconds": 20}
                    for i in range(1, 11)
                ],
            },
            max_scenes=12,
        )


def test_jesus_representation_policies():
    # Opção 3 aprovada (hybrid): close evita rosto frontal e foca costas/mãos/luz
    close_prompt = apply_character_consistency(
        "Stormy boat scene", characters=["jesus"], shot_type="close", jesus_policy="hybrid"
    )
    assert "behind" in close_prompt.lower() or "outstretched hands" in close_prompt.lower()
    assert "no frontal facial close-up" in close_prompt.lower()

    wide_prompt = apply_character_consistency(
        "Calm shore scene", characters=["jesus", "discipulos"], shot_type="wide", jesus_policy="hybrid"
    )
    assert "mid-to-wide distance" in wide_prompt.lower()

    no_face_prompt = apply_character_consistency(
        "Walking by the lake", characters=["jesus"], shot_type="wide", jesus_policy="no_face"
    )
    assert "face never visible" in no_face_prompt.lower()


def test_generate_story_script_parses_mocked_llm_fenced_json(monkeypatch):
    monkeypatch.setattr("src.story.script_writer.GROQ_API_KEY", "fake-groq-key")
    payload = {
        "title": "O Bom Samaritano",
        "reference": "Lc 10,30-37",
        "mode": "story",
        "period": "Judeia, séc. I d.C.",
        "hook_title": "Quem é o nosso próximo?",
        "characters": ["jesus"],
        "scenes": [
            {"n": 1, "narration": "Um viajante descia de Jerusalém a Jericó.", "location": "jerico_estrada_judeia", "visual_en": "rocky road in Judea", "seconds": 7},
            {"n": 2, "narration": "Um samaritano parou com compaixão para ajudar.", "location": "jerico_estrada_judeia", "visual_en": "traveler helping wounded man", "seconds": 8},
            {"n": 3, "narration": "Jesus ensinou: vai e faze o mesmo.", "location": "jerico_estrada_judeia", "visual_en": "warm sunlit canyon road", "shot_type": "close", "characters": ["jesus"], "seconds": 8},
        ],
    }
    fake_resp = MagicMock(status_code=200)
    fake_resp.json.return_value = {
        "choices": [{"message": {"content": f"```json\n{json.dumps(payload)}\n```"}}]
    }

    with patch("src.story.script_writer.requests.post", return_value=fake_resp):
        script = generate_story_script("Lc 10,30-37", allow_network=True)

    assert script.title == "O Bom Samaritano"
    assert len(script.scenes) == 3
    assert script.scenes[0].location == "jerico_estrada_judeia"


def test_build_scene_prompt_3d_animated_respects_hybrid_without_2d_conflict():
    from src.story.places import get_place
    from src.story.scene_renderer import build_scene_prompt

    script = get_curated_poc_script("mc_4_35_41", mode="story")
    place = get_place("mar_galileia_barco_pesca")

    wide_prompt, _ = build_scene_prompt(script.scenes[0], style="3d_animated", place=place, jesus_policy="hybrid")
    assert "3d animated" in wide_prompt.lower()
    assert "2d storybook" not in wide_prompt.lower()

    close_prompt, _ = build_scene_prompt(script.scenes[4], style="3d_animated", place=place, jesus_policy="hybrid")
    assert "3d animated" in close_prompt.lower()
    assert "no frontal facial close-up" in close_prompt.lower()
