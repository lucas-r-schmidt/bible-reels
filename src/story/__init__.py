"""Módulo de histórias bíblicas animadas e reconstrução histórica de locais."""

from src.story.places import check_anachronisms, get_place, infer_place_for_passage, load_places, sanitize_historical_prompt
from src.story.script_writer import (
    STORY_CATALOG,
    StoryScene,
    StoryScript,
    generate_story_script,
    get_curated_poc_script,
    pick_next_place_entry,
    pick_next_story_entry,
    validate_story_script,
)
from src.story.story_builder import build_story_video

__all__ = [
    "STORY_CATALOG",
    "StoryScene",
    "StoryScript",
    "build_story_video",
    "check_anachronisms",
    "generate_story_script",
    "get_curated_poc_script",
    "get_place",
    "infer_place_for_passage",
    "load_places",
    "pick_next_place_entry",
    "pick_next_story_entry",
    "sanitize_historical_prompt",
    "validate_story_script",
]
