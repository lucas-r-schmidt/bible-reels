"""
src/story/places.py
-------------------
Gerencia o banco curado de locais históricos bíblicos (data/places/places.json),
infere o local correspondente a uma passagem bíblica e verifica/sanitiza anacronismos.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

from config.settings import ROOT_DIR

DEFAULT_PLACES_FILE = ROOT_DIR / "data" / "places" / "places.json"

GLOBAL_ANACHRONISM_TERMS: tuple[str, ...] = (
    "concrete",
    "asphalt",
    "electric",
    "electricity",
    "lightbulb",
    "neon",
    "fluorescent",
    "glass window",
    "glass windows",
    "skyscraper",
    "car",
    "cars",
    "truck",
    "motorcycle",
    "airplane",
    "plastic",
    "wristwatch",
    "smartwatch",
    "eyeglasses",
    "sunglasses",
    "jeans",
    "t-shirt",
    "sneakers",
    "zipper",
    "smartphone",
    "cellphone",
    "camera",
    "modern",
    "steel beam",
    "power line",
    "power lines",
    "dome of the rock",
    "concreto",
    "asfalto",
    "lâmpada elétrica",
    "lampada eletrica",
    "eletricidade",
    "plástico",
    "plastico",
    "relógio",
    "relogio",
    "óculos",
    "oculos",
    "tênis",
    "tenis",
    "celular",
    "vidro moderno",
    "arranha-céu",
    "arranha-ceu",
)

_PLACE_KEYWORD_MAP: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("mar_galileia_barco_pesca", ("mc 4,35", "mc 4:35", "mt 8,23", "lc 8,22", "tempestade", "barco", "mar da galileia", "galileia", "pescador", "redes", "lago")),
    ("cafarnaum_vila_pescadores", ("cafarnaum", "capernaum", "paralítico", "telhado", "casa de pedro")),
    ("jerusalem_templo_herodes", ("templo", "jerusalém", "jerusalem", "santuário", "sinédrio", "pátio")),
    ("belem_gruta_pastores", ("belém", "belem", "manjedoura", "pastores", "nascimento", "estábulo")),
    ("nazare_aldeia_carpinteiro", ("nazaré", "nazare", "carpinteiro", "oficina", "anunciação")),
    ("rio_jordao_deserto_judeia", ("jordão", "jordao", "batismo", "joão batista", "betânia")),
    ("monte_das_oliveiras_getsemani", ("getsêmani", "getsemani", "oliveiras", "agonia", "horto")),
    ("deserto_sinai_exodo", ("sinai", "êxodo", "exodo", "moisés", "moises", "deserto", "tenda", "maná")),
    ("babilonia_exilio", ("babilônia", "babilonia", "exílio", "daniel", "eufrates", "nabucodonosor")),
    ("jerico_estrada_judeia", ("jericó", "jerico", "bom samaritano", "zaqueu")),
)


def load_places(places_file: Path | None = None) -> dict[str, dict[str, Any]]:
    """Carrega locais históricos indexados pelo campo `id`."""
    target = places_file or DEFAULT_PLACES_FILE
    if not target.is_file():
        return {}
    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        return {}
    return {item["id"]: item for item in raw if isinstance(item, dict) and item.get("id")}


def get_place(place_id: str, places_file: Path | None = None) -> dict[str, Any] | None:
    """Busca um local histórico específico por `id`."""
    return load_places(places_file=places_file).get((place_id or "").strip())


def infer_place_for_passage(
    reference: str,
    text: str = "",
    places_file: Path | None = None,
) -> dict[str, Any] | None:
    """Seleciona o local histórico mais adequado a partir da referência e do texto."""
    places = load_places(places_file=places_file)
    if not places:
        return None
    haystack = f"{reference or ''} {text or ''}".lower()
    for place_id, keywords in _PLACE_KEYWORD_MAP:
        if place_id in places and any(kw in haystack for kw in keywords):
            return places[place_id]
    return places.get("mar_galileia_barco_pesca") or next(iter(places.values()))


def _compile_term_pattern(term: str) -> re.Pattern[str]:
    escaped = re.escape(term.strip())
    return re.compile(rf"(?<!\w){escaped}(?!\w)", re.IGNORECASE)


def check_anachronisms(prompt: str, place: dict[str, Any] | None = None) -> list[str]:
    """Retorna lista ordenada dos termos anacrônicos detectados em `prompt`."""
    if not prompt or not prompt.strip():
        return []

    terms: list[str] = list(GLOBAL_ANACHRONISM_TERMS)
    if place:
        for t in place.get("forbidden_anachronisms") or []:
            if isinstance(t, str) and t.strip():
                terms.append(t.strip())

    # Remove cláusulas negativas antes da checagem para não acusar "no concrete" como violação
    cleaned_for_scan = re.sub(
        r"\b(?:no|without|avoid|sem)\s+[a-z0-9\s\-]{1,40}(?=,|;|\.|$)",
        " ",
        prompt,
        flags=re.IGNORECASE,
    )

    found: list[str] = []
    seen_lower: set[str] = set()
    for term in terms:
        low = term.lower()
        if low in seen_lower:
            continue
        if _compile_term_pattern(term).search(cleaned_for_scan):
            found.append(term)
            seen_lower.add(low)
    return found


def sanitize_historical_prompt(prompt: str, place: dict[str, Any] | None = None) -> tuple[str, list[str]]:
    """
    Detecta e remove anacronismos de `prompt`, injetando contexto do local histórico
    e restrições negativas anti-anacronismo.
    """
    detected = check_anachronisms(prompt, place=place)
    sanitized = (prompt or "").strip()

    for term in detected:
        sanitized = _compile_term_pattern(term).sub("", sanitized)

    # Limpa pontuações duplicadas deixadas pela remoção
    sanitized = re.sub(r"\s{2,}", " ", sanitized)
    sanitized = re.sub(r"\s*,\s*,+", ", ", sanitized)
    sanitized = sanitized.strip(" ,;")

    parts: list[str] = []
    if sanitized:
        parts.append(sanitized)
    if place and place.get("prompt_base_en"):
        base_en = str(place["prompt_base_en"]).strip()
        if base_en.lower() not in sanitized.lower():
            parts.append(base_en)

    negative_clause = (
        "historically grounded 1st-century Near East setting, "
        "no modern clothing, no concrete, no glass windows, no electric lights, no text, no watermark"
    )
    if "no concrete" not in sanitized.lower():
        parts.append(negative_clause)

    return ", ".join(p for p in parts if p), detected
