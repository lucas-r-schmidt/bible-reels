"""
scripts/audit_licenses.py
-------------------------
Audita os arquivos de áudio em data/audio/ contra data/audio/LICENSES.json
e garante que não há referências a faixas protegidas em AUDIO_THEME_MAP.
Retorna código de saída 1 em caso de não conformidade.
"""
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.media_gen.video_builder import AUDIO_THEME_MAP

AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".ogg"}
REQUIRED_FIELDS = ("filename", "title", "author", "source_url", "license", "commercial_use", "verified_at")


def audit_audio_directory(audio_dir: Path) -> list[str]:
    """Retorna lista de violações encontradas no diretório de áudio."""
    errors: list[str] = []
    if not audio_dir.is_dir():
        return [f"Diretório de áudio inexistente: {audio_dir}"]

    licenses_path = audio_dir / "LICENSES.json"
    if not licenses_path.is_file():
        return [f"Arquivo obrigatório ausente: {licenses_path}"]

    try:
        data = json.loads(licenses_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"LICENSES.json inválido: {exc}"]

    tracks = data.get("tracks")
    if not isinstance(tracks, list):
        return ["LICENSES.json deve conter uma lista 'tracks'."]

    registered: dict[str, dict] = {}
    for idx, entry in enumerate(tracks):
        if not isinstance(entry, dict):
            errors.append(f"Entrada tracks[{idx}] inválida (não é objeto).")
            continue
        fname = str(entry.get("filename", "")).strip()
        if not fname:
            errors.append(f"Entrada tracks[{idx}] sem 'filename'.")
            continue
        for field in REQUIRED_FIELDS:
            val = entry.get(field)
            if val is None or (isinstance(val, str) and not val.strip()):
                errors.append(f"{fname}: campo obrigatório ausente '{field}'.")
        if entry.get("commercial_use") is not True:
            errors.append(f"{fname}: 'commercial_use' deve ser true.")
        lic = str(entry.get("license", "")).lower()
        if any(bad in lic for bad in ("unknown", "desconhecid", "unverified")):
            errors.append(f"{fname}: licença inválida '{entry.get('license')}'.")
        registered[fname] = entry

    for p in audio_dir.iterdir():
        if p.is_file() and p.suffix.lower() in AUDIO_EXTS:
            if p.name not in registered:
                errors.append(f"Áudio sem licença registrada em LICENSES.json: {p.name}")

    return errors


def audit_theme_map() -> list[str]:
    """Garante ausência de faixas worship_* ou categoria 'worship' em AUDIO_THEME_MAP."""
    errors: list[str] = []
    if "worship" in AUDIO_THEME_MAP:
        errors.append("Categoria 'worship' não permitida em AUDIO_THEME_MAP.")
    for theme, names in AUDIO_THEME_MAP.items():
        for name in names:
            if name.startswith("worship_"):
                errors.append(f"Faixa protegida referenciada em AUDIO_THEME_MAP['{theme}']: {name}")
    return errors


def main() -> int:
    audio_dir = ROOT_DIR / "data" / "audio"
    errors = audit_audio_directory(audio_dir) + audit_theme_map()
    if errors:
        for err in errors:
            print(f"[FALHA] {err}")
        return 1
    print("[OK] Auditoria de licenças de áudio aprovada.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
