from pathlib import Path
import pytest

from src.web import auth


def test_no_hardcoded_personal_email_in_source():
    for root in (Path("src"), Path("config")):
        for path in root.rglob("*"):
            if path.is_file() and path.suffix in (".py", ".js", ".html") and path.name not in ("privacy.html", "terms.html"):
                content = path.read_text(encoding="utf-8", errors="ignore")
                assert "lucas.r.schmidt@gmail.com" not in content, f"E-mail pessoal hardcoded em {path}"


def test_init_auth_db_requires_admin_email(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(auth, "DB_PATH", tmp_path / "auth.db")
    monkeypatch.setattr(auth, "ADMIN_EMAIL", "")
    monkeypatch.delenv("ADMIN_EMAIL", raising=False)

    with pytest.raises(RuntimeError, match="ADMIN_EMAIL"):
        auth.init_auth_db()
