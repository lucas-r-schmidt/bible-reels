from src.story.places import (
    check_anachronisms,
    get_place,
    infer_place_for_passage,
    load_places,
    sanitize_historical_prompt,
)


def test_places_database_has_at_least_ten_curated_entries():
    places = load_places()
    assert len(places) >= 10
    required = {
        "id",
        "name",
        "region",
        "period",
        "archaeological_facts",
        "materials",
        "clothing",
        "flora_climate",
        "lighting",
        "prompt_base_en",
        "forbidden_anachronisms",
        "sources",
        "confidence",
    }
    for pid, entry in places.items():
        missing = required - set(entry.keys())
        assert not missing, f"Local '{pid}' sem campos: {missing}"
        assert len(entry["sources"]) >= 1
        assert len(entry["archaeological_facts"]) >= 2


def test_infer_place_for_passage_mar_galileia():
    place = infer_place_for_passage("Mc 4,35-41", "Jesus acalma a tempestade no barco no Mar da Galileia")
    assert place is not None
    assert place["id"] == "mar_galileia_barco_pesca"


def test_check_and_sanitize_anachronisms():
    temple = get_place("jerusalem_templo_herodes")
    dirty_prompt = "Pilgrims with wristwatch standing by concrete steps, glass windows and the Dome of the Rock"
    found = check_anachronisms(dirty_prompt, place=temple)
    found_low = {t.lower() for t in found}
    assert "wristwatch" in found_low
    assert "concrete" in found_low
    assert "dome of the rock" in found_low

    clean_prompt, removed = sanitize_historical_prompt(dirty_prompt, place=temple)
    assert len(removed) >= 3
    assert "no concrete" in clean_prompt.lower()
    assert temple["prompt_base_en"].lower() in clean_prompt.lower()
    # Verificar que re-checar o prompt limpo não acusa mais violações positivas
    assert check_anachronisms(clean_prompt, place=temple) == []
