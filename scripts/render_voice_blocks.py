"""Updates broadcast blocks 2 (Saint Benedict) and 4 (Saint Jude) with official voice narration.
Re-renders in 9:16 and 16:9 and generates clean Karaokê ASS subtitles.
"""

import sys
import logging
import subprocess
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("update_voice_blocks")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from scripts.build_karaoke_broadcast import render_karaoke_block

base_916 = PROJECT_ROOT / "output/live_stream/broadcast_916"
base_169 = PROJECT_ROOT / "output/live_stream/broadcast_169"

# 1. São Bento (com narração Chirp3-HD-Fenrir)
bento_timing = [
    (1.0, 3.2, "A Cruz Sagrada seja a minha Luz."),
    (4.5, 3.0, "Não seja o dragão o meu guia."),
    (8.0, 2.5, "Retira-te, satanás!"),
    (11.0, 3.0, "Nunca me aconselhes coisas vãs."),
    (14.5, 4.0, "É mau o que tu me ofereces, bebe tu mesmo o teu veneno!"),
    (19.0, 6.0, "Ó Deus Todo-Poderoso, pela intercessão de São Bento, afastai de nós todo o mal e concedei-nos a vossa paz."),
]

# 2. São Judas Tadeu (com narração Chirp3-HD-Fenrir)
judas_timing = [
    (1.0, 5.0, "São Judas Tadeu, glorioso apóstolo e fiel servo de Jesus,"),
    (6.5, 6.0, "a Igreja vos honra e invoca como patrono dos casos desesperados."),
    (13.0, 4.0, "Rogai por mim que sou tão necessitado."),
    (17.5, 4.5, "Fazei uso do privilégio particular que vos foi concedido,"),
    (22.5, 4.0, "de trazer socorro rápido onde parece impossível."),
    (27.0, 4.0, "Vinde em meu auxílio nesta grande aflição,"),
    (31.5, 3.5, "para que eu possa receber a consolação do Céu."),
    (35.5, 5.0, "São Judas Tadeu, rogai por nós e por todos os que vos invocam. Amém."),
]

def run():
    img_bento = PROJECT_ROOT / "data/saints/images/s_o_bento.jpg"
    audio_bento = PROJECT_ROOT / "output/live_stream/audio/mix_bento.mp3"
    out_bento_916 = base_916 / "bloco_02_gregoriano.mp4"
    out_bento_169 = base_169 / "bloco_02_gregoriano.mp4"

    logger.info("Renderizando Bloco 2 (São Bento com voz)...")
    render_karaoke_block(img_bento, audio_bento, out_bento_916, out_bento_169, bento_timing, "São Bento", zoom_in=False)

    img_judas = PROJECT_ROOT / "data/saints/images/10-28.jpg"
    audio_judas = PROJECT_ROOT / "output/live_stream/audio/mix_judas.mp3"
    out_judas_916 = base_916 / "bloco_04_bach.mp4"
    out_judas_169 = base_169 / "bloco_04_bach.mp4"

    logger.info("Renderizando Bloco 4 (São Judas com voz)...")
    render_karaoke_block(img_judas, audio_judas, out_judas_916, out_judas_169, judas_timing, "São Judas Tadeu", zoom_in=False)
    logger.info("Blocos com voz renderizados com sucesso!")

if __name__ == "__main__":
    run()
