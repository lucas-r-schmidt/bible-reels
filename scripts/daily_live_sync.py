"""
scripts/daily_live_sync.py
--------------------------
Garante que o Evangelho do Dia e o Santo do Dia da Live 24/7 sejam estritamente
da data corrente (hoje).
Executado 30 minutos antes de cada bloco canônico:
  - 05:30 -> Gera hour_06.mp4 (Laudes + Evangelho de Hoje) em 16:9 e 9:16
  - 11:30 -> Gera hour_12.mp4 (Ângelus + Santo de Hoje) em 16:9 e 9:16
"""

import sys
import json
import logging
import argparse
from datetime import date, datetime
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("daily_live_sync")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.collector.liturgy import collect_gospel_of_day
from src.collector.saints import get_saint_for_date, get_saint_image
from src.processor.db_manager import DBManager
from src.media_gen.tts import _generate_narration_segment
from scripts.sync_karaoke_broadcast import mix_voice_and_music, render_block

DB_PATH = PROJECT_ROOT / "data" / "db" / "bible_reels.db"

CANONICAL_DIR = PROJECT_ROOT / "output" / "live_stream" / "canonical_hours"
CANONICAL_DIR.mkdir(parents=True, exist_ok=True)
DIR_169 = CANONICAL_DIR / "169"
DIR_916 = CANONICAL_DIR / "916"
DIR_169.mkdir(parents=True, exist_ok=True)
DIR_916.mkdir(parents=True, exist_ok=True)


def sync_today_gospel(target_date: date | None = None, force: bool = False) -> bool:
    t_date = target_date or date.today()
    iso_date = t_date.isoformat()
    meta_path = CANONICAL_DIR / "gospel_metadata.json"

    if not force and meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if meta.get("date") == iso_date:
                logger.info(f"Evangelho da Live para {iso_date} já está gerado e atualizado.")
                return True
        except Exception:
            pass

    logger.info(f"Coletando Evangelho oficial CNBB para {t_date.strftime('%d/%m/%Y')}...")
    db = DBManager(DB_PATH)
    try:
        gospel = collect_gospel_of_day(db, target_date=t_date)
    finally:
        db.close()
    if not gospel or not gospel.get("text"):
        logger.warning(f"Não foi possível obter o Evangelho para {t_date}; mantendo fallback.")
        return False

    ref = gospel.get("reference", "Evangelho do Dia")
    text = gospel.get("text", "").strip()

    # Monta introdução litúrgica solene e oração matinal
    script_text = (
        f"06:00. Oração da Manhã e Liturgia Diária. "
        f"O Anjo do Senhor anunciou a Maria, e Ela concebeu do Espírito Santo. "
        f"Proclamação do Evangelho de Jesus Cristo segundo {ref}. "
        f"{text} "
        f"Palavra da Salvação. Glória a Vós, Senhor. "
        f"Abençoai, Deus Pai, o trabalho e a caminhada de nossos irmãos neste dia. Amém."
    )

    voice_path = CANONICAL_DIR / "temp_voice_gospel.mp3"
    mix_path = CANONICAL_DIR / "temp_mix_gospel.mp3"
    music_path = PROJECT_ROOT / "data" / "audio" / "violoncelo_devocional_bach.mp3"
    if not music_path.exists():
        music_path = PROJECT_ROOT / "data" / "audio" / "harpa_flauta_sagrada.mp3"

    # Imagem sagrada para o Evangelho
    img_path = PROJECT_ROOT / "data" / "saints" / "images" / "10-28.jpg"
    if not img_path.exists():
        candidates = list((PROJECT_ROOT / "data" / "saints" / "images").glob("*.jpg"))
        img_path = candidates[0] if candidates else PROJECT_ROOT / "data" / "saints" / "images" / "nossa_senhora_de_fatima.jpg"

    logger.info("Sintetizando narração oficial para Evangelho da Live...")
    _, timing = _generate_narration_segment(
        text=script_text,
        output_path=voice_path,
        voice="pt-BR-AntonioNeural",
        rate="-5%",
        pitch="-2Hz"
    )

    logger.info("Mixando voz e trilha clássica...")
    mix_voice_and_music(voice_path, music_path, mix_path)

    out_916 = DIR_916 / "hour_06.mp4"
    out_169 = DIR_169 / "hour_06.mp4"

    logger.info("Renderizando hour_06.mp4 (16:9 e 9:16) com arte sacra e karaokê...")
    render_block(img_path, mix_path, out_916, out_169, timing, zoom_in=True)

    meta_path.write_text(json.dumps({
        "date": iso_date,
        "reference": ref,
        "rendered_at": datetime.now().isoformat()
    }, indent=2, ensure_ascii=False), encoding="utf-8")

    logger.info(f"✅ Bloco das 06:00 da Live sincronizado para {iso_date} ({ref})!")
    return True


def sync_today_saint(target_date: date | None = None, force: bool = False) -> bool:
    t_date = target_date or date.today()
    iso_date = t_date.isoformat()
    meta_path = CANONICAL_DIR / "saint_metadata.json"

    if not force and meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if meta.get("date") == iso_date:
                logger.info(f"Santo do Dia da Live para {iso_date} já está gerado e atualizado.")
                return True
        except Exception:
            pass

    logger.info(f"Coletando Santo do Dia oficial para {t_date.strftime('%d/%m/%Y')}...")
    saint = get_saint_for_date(t_date)
    if not saint or not saint.get("name"):
        logger.warning(f"Não foi possível obter o Santo do Dia para {t_date}; mantendo fallback.")
        return False

    name = saint.get("name")
    quote = saint.get("quote", "")
    history = saint.get("history", "")
    prayer = saint.get("prayer", "")

    # Se a história for longa, extrai o primeiro parágrafo
    summary = history.split("\n\n")[0] if history else ""
    if len(summary) > 400:
        summary = summary[:400] + "..."

    script_text = (
        f"12:00. Oração do Ângelus e Memória de {name}. "
        f"O Anjo do Senhor anunciou a Maria e o Verbo divino habitou entre nós. "
        f"Hoje a Igreja celebra {name}. "
        f"{summary} "
        f"{prayer if prayer else 'Rogai por nós a Deus para que sejamos protegidos e abençoados.'} "
        f"Abençoai, Senhor, o nosso trabalho e o pão de cada dia sobre a nossa mesa. Amém."
    )

    voice_path = CANONICAL_DIR / "temp_voice_saint.mp3"
    mix_path = CANONICAL_DIR / "temp_mix_saint.mp3"
    music_path = PROJECT_ROOT / "data" / "audio" / "piano_clair_de_lune.mp3"
    if not music_path.exists():
        music_path = PROJECT_ROOT / "data" / "audio" / "cordas_bach_air.mp3"

    img_path = get_saint_image(name)
    if not img_path or not Path(img_path).exists():
        img_path = PROJECT_ROOT / "data" / "saints" / "images" / "nossa_senhora_de_fatima.jpg"

    logger.info(f"Sintetizando narração oficial para {name}...")
    _, timing = _generate_narration_segment(
        text=script_text,
        output_path=voice_path,
        voice="pt-BR-AntonioNeural",
        rate="-5%",
        pitch="-2Hz"
    )

    logger.info("Mixando voz e trilha clássica...")
    mix_voice_and_music(voice_path, music_path, mix_path)

    out_916 = DIR_916 / "hour_12.mp4"
    out_169 = DIR_169 / "hour_12.mp4"

    logger.info("Renderizando hour_12.mp4 (16:9 e 9:16) com arte sacra e karaokê...")
    render_block(Path(img_path), mix_path, out_916, out_169, timing, zoom_in=False)

    meta_path.write_text(json.dumps({
        "date": iso_date,
        "name": name,
        "rendered_at": datetime.now().isoformat()
    }, indent=2, ensure_ascii=False), encoding="utf-8")

    logger.info(f"✅ Bloco das 12:00 da Live sincronizado para {iso_date} ({name})!")
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Live 24/7 Canonical Synchronizer")
    parser.add_argument("--type", choices=["gospel", "saint", "all"], default="all")
    parser.add_argument("--force", action="store_true", help="Força regeração mesmo se já existir")
    args = parser.parse_args()

    today = date.today()
    if args.type in ("gospel", "all"):
        sync_today_gospel(today, force=args.force)
    if args.type in ("saint", "all"):
        sync_today_saint(today, force=args.force)
