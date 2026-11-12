import json
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.collector.bible_api import TRANSLATION_MAP, fetch_verse, parse_reference
from src.collector.liturgy import fetch_liturgy_of_day
from src.processor.ai_formatter import append_source_attribution


def test_bbl_removed_from_translations():
    assert "bbl" not in TRANSLATION_MAP
    assert "livre" in TRANSLATION_MAP
    assert "almeida" in TRANSLATION_MAP


def test_parse_reference_standard_and_liturgical():
    parsed = parse_reference("João 3:16")
    assert parsed == (43, "João", [(3, [16])])

    parsed_lit = parse_reference("Jo 3,16-18")
    assert parsed_lit == (43, "João", [(3, [16, 17, 18])])

    parsed_psalm = parse_reference("Sl 23(22),1-3a.5")
    assert parsed_psalm == (19, "Salmos", [(23, [1, 2, 3, 5])])

    parsed_cor = parse_reference("1 Coríntios 13:4-6")
    assert parsed_cor == (46, "1 Coríntios", [(13, [4, 5, 6])])


def test_fetch_verse_getbible_with_attribution():
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = {
        "translation": "Bíblia Livre",
        "verses": [
            {"verse": 16, "text": "Porque Deus amou ao mundo de tal maneira."},
            {"verse": 17, "text": "Porque Deus não enviou seu Filho ao mundo."},
        ],
    }
    with patch("src.collector.bible_api.requests.get", return_value=mock_resp) as m_get:
        res = fetch_verse("Jo 3,16", translation="livre")
        assert res is not None
        assert res["text"] == "Porque Deus amou ao mundo de tal maneira."
        assert res["translation"] == "livre"
        assert "Bíblia Livre" in res["attribution"]
        assert "api.getbible.net/v2/livre/43/3.json" in m_get.call_args[0][0]


def test_liturgy_does_not_copy_cancaonova_text_when_flag_disabled():
    cal_html = '<a href="https://liturgia.cancaonova.com/liturgia/teste/?sDia=11&sMes=11">11</a>'
    page_html = """
    <html><body>
      <h1 class="entry-title">Quarta-feira da 32ª Semana</h1>
      <div id="liturgia-2">
        <p>Responsório Sl 23(22),1-3</p>
        <p>- TEXTO_SALMO_PROTEGIDO_CNBB</p>
      </div>
      <div id="liturgia-4">
        <p>Evangelho (Jo 3,16-17)</p>
        <p>— Proclamação do Evangelho de Jesus Cristo segundo João.</p>
        <p>TEXTO_EVANGELHO_PROTEGIDO_CNBB</p>
        <p>— Palavra da Salvação.</p>
      </div>
      <div id="liturgia-5"></div>
    </body></html>
    """
    r_cal = MagicMock(ok=True, text=cal_html)
    r_page = MagicMock(ok=True, text=page_html)

    def fake_fetch_verse(ref):
        return {
            "reference": ref,
            "text": f"Texto aberto para {ref}",
            "translation": "livre",
            "attribution": "Bíblia Livre (CC BY 3.0 BR)",
        }

    with (
        patch("src.collector.liturgy.LITURGY_TEXT_COPY", False),
        patch("src.collector.liturgy.requests.post", return_value=r_cal),
        patch("src.collector.liturgy.requests.get", return_value=r_page),
        patch("src.collector.liturgy.fetch_verse", side_effect=fake_fetch_verse),
    ):
        res = fetch_liturgy_of_day(date(2026, 11, 11))
        assert res is not None
        assert "TEXTO_EVANGELHO_PROTEGIDO_CNBB" not in res["gospel"]["text"]
        assert "TEXTO_SALMO_PROTEGIDO_CNBB" not in res["psalm"]["text"]
        assert res["gospel"]["text"] == "Texto aberto para Jo 3,16-17"
        assert res["psalm"]["text"] == "Texto aberto para Sl 23(22),1-3"
        assert "edicoescnbb.com.br" in res["url"]


def test_append_source_attribution_idempotent():
    cap = append_source_attribution(
        "",
        source="bible_api",
        translation="Bíblia Livre (CC BY 3.0 BR)",
        formatted_text="Texto\n\n— João 3:16",
        hashtags=["fe", "biblia"],
    )
    assert "Bíblia Livre (CC BY 3.0 BR)" in cap
    assert "#fe" in cap
    assert append_source_attribution(cap, source="bible_api", translation="Bíblia Livre (CC BY 3.0 BR)") == cap

    gospel_cap = append_source_attribution(
        "Evangelho do Dia",
        source="gospel",
        translation="Bíblia Livre (CC BY 3.0 BR)",
    )
    assert "Bíblia Livre (CC BY 3.0 BR)" in gospel_cap
    assert "edicoescnbb.com.br" in gospel_cap


def test_all_quotes_and_saints_have_source_and_license():
    motivacional = json.loads(Path("data/quotes/motivacional.json").read_text(encoding="utf-8"))
    assert len(motivacional) > 0
    forbidden_authors = ("reinhold niebuhr", "augusto cury", "c.s. lewis", "viktor frankl", "napoleon hill", "steve maraboli", "corrie ten boom", "ayrton senna", "mary anne radmacher")
    for item in motivacional:
        assert item.get("source", "").strip(), f"Sem source em motivacional: {item}"
        assert item.get("license", "").strip(), f"Sem license em motivacional: {item}"
        assert item.get("author", "").strip().lower() not in forbidden_authors

    oracoes = json.loads(Path("data/quotes/oracoes_classicas.json").read_text(encoding="utf-8"))
    assert len(oracoes) > 0
    for item in oracoes:
        assert item.get("source", "").strip(), f"Sem source em oracoes: {item}"
        assert item.get("license", "").strip(), f"Sem license em oracoes: {item}"
        assert item.get("author", "").strip().lower() not in forbidden_authors

    saints = json.loads(Path("data/saints/saints_calendar.json").read_text(encoding="utf-8"))
    assert len(saints) > 0
    for key, item in saints.items():
        assert item.get("source", "").strip(), f"Sem source em santo {key}"
        assert item.get("license", "").strip(), f"Sem license em santo {key}"
