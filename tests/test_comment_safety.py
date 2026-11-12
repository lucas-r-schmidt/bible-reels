import inspect
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.community import comment_ai
from src.processor.db_manager import DBManager


def test_crisis_comment_never_calls_gemini_and_marks_needs_human():
    with (
        patch("src.community.comment_ai.COMMENT_CRISIS_AUTO_REPLY", False),
        patch("src.community.comment_ai.GEMINI_API_KEY", "fake-key"),
    ):
        res = comment_ai.analyze_and_generate_reply("Joao", "Não aguento mais, quero me matar")
        assert res["sentiment"] == "crisis"
        assert res["should_reply"] is False
        assert res["needs_human"] is True
        assert res["reply_text"] == ""


def test_crisis_comment_with_auto_reply_returns_cvv_188():
    with patch("src.community.comment_ai.COMMENT_CRISIS_AUTO_REPLY", True):
        res = comment_ai.analyze_and_generate_reply("Maria", "Tenho vontade de morrer")
        assert res["sentiment"] == "crisis"
        assert res["should_reply"] is True
        assert res["needs_human"] is True
        assert "188" in res["reply_text"]
        assert "resposta automática" in res["reply_text"].lower()


def test_restricted_medical_advice_is_blocked():
    res = comment_ai.analyze_and_generate_reply("Ana", "Posso parar de tomar meu remedio hoje?")
    assert res["sentiment"] == "restricted_advice"
    assert res["should_reply"] is False
    assert res["needs_human"] is True


def test_prompt_has_no_impersonation_or_prophecy():
    src = inspect.getsource(comment_ai.analyze_and_generate_reply)
    low = src.lower()
    assert "criador e administrador" not in low
    assert "profetize" not in low
    assert "garanta que está orando" not in low
    assert "assistente automatizado" in low


def test_gemini_reply_always_discloses_automation():
    fake_model = MagicMock()
    fake_model.generate_content.return_value = MagicMock(
        text='{"sentiment": "amem", "should_reply": true, "reply_text": "Deus abençoe seu dia!"}'
    )
    fake_genai = MagicMock()
    fake_genai.GenerativeModel.return_value = fake_model

    with (
        patch("src.community.comment_ai.GEMINI_API_KEY", "fake-key"),
        patch.dict("sys.modules", {"google.generativeai": fake_genai}),
    ):
        res = comment_ai.analyze_and_generate_reply("Pedro", "Amém!")
        assert res["should_reply"] is True
        assert "resposta automática" in res["reply_text"].lower()


def test_db_purge_old_comments_anonymizes_expired_only(tmp_path: Path):
    db = DBManager(tmp_path / "test.db")
    try:
        db.log_comment_interaction(
            platform="youtube",
            comment_id="old-1",
            comment_text="Ore pela minha família",
            author_name="Maria",
            status="replied",
        )
        db.conn.execute(
            "UPDATE comment_interactions SET created_at = datetime('now', '-200 days') WHERE comment_id = 'old-1'"
        )
        db.log_comment_interaction(
            platform="youtube",
            comment_id="new-1",
            comment_text="Amém!",
            author_name="José",
            status="replied",
        )
        db.conn.commit()

        purged = db.purge_old_comments(days=180)
        assert purged == 1

        old_row = db.conn.execute("SELECT author_name, comment_text FROM comment_interactions WHERE comment_id = 'old-1'").fetchone()
        new_row = db.conn.execute("SELECT author_name, comment_text FROM comment_interactions WHERE comment_id = 'new-1'").fetchone()
        assert old_row["author_name"] == ""
        assert old_row["comment_text"] == "[anonimizado]"
        assert new_row["author_name"] == "José"
        assert new_row["comment_text"] == "Amém!"
    finally:
        db.close()
