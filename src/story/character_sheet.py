"""
src/story/character_sheet.py
----------------------------
Fichas visuais fixas de personagens e aplicação da política de representação de Jesus.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from config.settings import ROOT_DIR, STORY_JESUS_POLICY

DEFAULT_CHARACTERS_FILE = ROOT_DIR / "data" / "characters" / "characters.json"

_CLOSE_SHOT_TYPES = {"close", "close_up", "closeup", "dramatic", "hands"}


def load_characters(characters_file: Path | None = None) -> dict[str, dict[str, Any]]:
    """Carrega fichas de personagens indexadas por `id`."""
    target = characters_file or DEFAULT_CHARACTERS_FILE
    if not target.is_file():
        return {}
    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        return {}
    return {item["id"]: item for item in raw if isinstance(item, dict) and item.get("id")}


def _resolve_jesus_clause(jesus_sheet: dict[str, Any], shot_type: str, policy: str) -> str:
    rules = jesus_sheet.get("jesus_policy_rules") or {}
    pol = (policy or STORY_JESUS_POLICY or "hybrid").strip().lower()
    shot = (shot_type or "wide").strip().lower()

    if pol == "no_face":
        return str(
            (rules.get("no_face") or {}).get("any")
            or "Jesus seen from behind or backlit silhouette with outstretched hands, face never visible"
        )
    if pol == "visible":
        return str(
            (rules.get("visible") or {}).get("any")
            or jesus_sheet.get("visual_sheet_en", "")
        )

    # Padrão aprovado pelo usuário: Opção 3 ("hybrid")
    hybrid = rules.get("hybrid") or {}
    if shot in _CLOSE_SHOT_TYPES:
        return str(
            hybrid.get("close_or_dramatic")
            or "Jesus seen from behind or side-silhouette focusing on outstretched hands and warm golden light, no frontal facial close-up"
        )
    return str(
        hybrid.get("wide_or_medium")
        or "serene stylized figure of Jesus from a respectful mid-to-wide distance, cream wool tunic and muted blue mantle"
    )


def apply_character_consistency(
    visual_prompt_en: str,
    characters: list[str],
    shot_type: str = "wide",
    jesus_policy: str | None = None,
    characters_file: Path | None = None,
) -> str:
    """
    Aplica fichas consistentes para até 3 personagens por cena e impõe a política de Jesus.
    """
    sheets = load_characters(characters_file=characters_file)
    eff_policy = (jesus_policy or STORY_JESUS_POLICY or "hybrid").strip().lower()
    shot = (shot_type or "wide").strip().lower()

    # Limita elenco a no máximo 3 personagens para manter coerência visual na ilustração
    selected = [str(c).strip().lower() for c in (characters or []) if str(c).strip()][:3]

    clauses: list[str] = []
    if visual_prompt_en and visual_prompt_en.strip():
        clauses.append(visual_prompt_en.strip())

    for char_id in selected:
        sheet = sheets.get(char_id)
        if not sheet:
            continue
        if char_id == "jesus":
            clauses.append(_resolve_jesus_clause(sheet, shot_type=shot, policy=eff_policy))
        else:
            desc = str(sheet.get("visual_sheet_en") or "").strip()
            if desc:
                clauses.append(desc)

    return ", ".join(clauses)
