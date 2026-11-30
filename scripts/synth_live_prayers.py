"""Synthesizes TTS narration and ASS subtitles for Saint Benedict and Saint Jude.
Mixes narration with background music (ducking) and saves complete broadcast blocks.
"""

import sys
import logging
import subprocess
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("synth_prayers")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.media_gen.tts import _generate_narration_segment

OUTPUT_AUDIO = PROJECT_ROOT / "output/live_stream/audio"
OUTPUT_AUDIO.mkdir(parents=True, exist_ok=True)

TEXT_BENTO = (
    "A Cruz Sagrada seja a minha Luz. "
    "Não seja o dragão o meu guia. "
    "Retira-te, satanás! "
    "Nunca me aconselhes coisas vãs. "
    "É mau o que tu me ofereces, bebe tu mesmo o teu veneno! "
    "Ó Deus Todo-Poderoso, pela intercessão de São Bento, "
    "afastai de nós todo o mal e concedei-nos a vossa paz."
)

TEXT_JUDAS = (
    "São Judas Tadeu, glorioso apóstolo e fiel servo de Jesus, "
    "a Igreja vos honra e invoca como patrono dos casos desesperados. "
    "Rogai por mim que sou tão necessitado. "
    "Fazei uso do privilégio particular que vos foi concedido, "
    "de trazer socorro rápido onde parece impossível. "
    "Vinde em meu auxílio nesta grande aflição, "
    "para que eu possa receber a consolação do Céu. "
    "São Judas Tadeu, rogai por nós e por todos os que vos invocam. Amém."
)


def mix_voice_and_music(voice_path: Path, music_path: Path, out_path: Path):
    cmd = [
        "ffmpeg", "-y",
        "-i", str(voice_path),
        "-i", str(music_path),
        "-filter_complex",
        "[1:a]volume=0.20[bg];[0:a]volume=1.0[vocal];[bg][vocal]amix=inputs=2:duration=first:dropout_transition=2,loudnorm=I=-16:TP=-1.5:LRA=11[aout]",
        "-map", "[aout]",
        "-c:a", "libmp3lame", "-b:a", "192k",
        str(out_path)
    ]
    subprocess.run(cmd, check=True)
    logger.info(f"Áudio mixado criado: {out_path.name}")


def run():
    voice_bento = OUTPUT_AUDIO / "voice_bento.mp3"
    voice_judas = OUTPUT_AUDIO / "voice_judas.mp3"

    logger.info("Sintetizando voz de São Bento...")
    _generate_narration_segment(
        text=TEXT_BENTO,
        output_path=voice_bento,
        voice="pt-BR-AntonioNeural",
        rate="-5%",
        pitch="-2Hz"
    )

    logger.info("Sintetizando voz de São Judas Tadeu...")
    _generate_narration_segment(
        text=TEXT_JUDAS,
        output_path=voice_judas,
        voice="pt-BR-AntonioNeural",
        rate="-5%",
        pitch="-2Hz"
    )

    music_bento = PROJECT_ROOT / "data/audio_copyrighted_backup/canto_gregoriano.mp3"
    music_judas = PROJECT_ROOT / "data/audio_copyrighted_backup/cordas_bach_air.mp3"

    mix_bento = OUTPUT_AUDIO / "mix_bento.mp3"
    mix_judas = OUTPUT_AUDIO / "mix_judas.mp3"

    mix_voice_and_music(voice_bento, music_bento, mix_bento)
    mix_voice_and_music(voice_judas, music_judas, mix_judas)
    logger.info("Mixagens concluídas com sucesso!")


if __name__ == "__main__":
    run()
