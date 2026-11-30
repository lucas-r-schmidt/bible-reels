"""Builds audio and visual blocks for the 5 Canonical Liturgical Hours:
- 06:00: Angelus da Manha & Laudes
- 12:00: Angelus do Meio-Dia & Santo do Dia
- 15:00: Hora da Misericordia (Terco da Misericordia)
- 18:00: Hora da Ave-Maria & Fim de Expediente
- 21:00: Completas & Salmo 91 (Protecao da Noite)
"""

import sys
import logging
import subprocess
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("build_canonical_hours")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.media_gen.tts import _generate_narration_segment
from scripts.sync_karaoke_broadcast import mix_voice_and_music, render_block

OUTPUT_HOURS = PROJECT_ROOT / "output/live_stream/canonical_hours"
OUTPUT_HOURS.mkdir(parents=True, exist_ok=True)
base_916 = PROJECT_ROOT / "output/live_stream/canonical_hours/916"
base_169 = PROJECT_ROOT / "output/live_stream/canonical_hours/169"
base_916.mkdir(parents=True, exist_ok=True)
base_169.mkdir(parents=True, exist_ok=True)

CANONICAL_SLOTS = [
    # 1. 06:00 - Ângelus da Manhã & Laudes
    {
        "slot": "hour_06",
        "title": "06:00 — Angelus da Manha e Consagracao do Dia",
        "badge": "06:00 | ANGELUS DA MANHA",
        "text": (
            "O Anjo do Senhor anunciou a Maria, e Ela concebeu do Espírito Santo. "
            "Eis aqui a serva do Senhor, faça-se em mim segundo a vossa palavra. "
            "E o Verbo se fez carne e habitou entre nós. "
            "Rogai por nós, Santa Mãe de Deus, para que sejamos dignos das promessas de Cristo. "
            "Derramai, ó Deus, a vossa graça em nossos corações para que este novo dia seja de paz e bênção. Amém."
        ),
        "music": PROJECT_ROOT / "data/audio/harpa_flauta_sagrada.mp3",
        "image": PROJECT_ROOT / "data/saints/images/10-12.jpg",
        "zoom": True,
    },
    # 2. 12:00 - Ângelus do Meio-Dia & Meio do Dia
    {
        "slot": "hour_12",
        "title": "12:00 — Angelus do Meio-Dia e Bencao do Alimento",
        "badge": "12:00 | ANGELUS DO MEIO-DIA",
        "text": (
            "Ao meio-dia elevamos a nossa alma a Deus em oração. "
            "O Anjo do Senhor anunciou a Maria e o Verbo divino habitou entre nós. "
            "Abençoai, Senhor, o nosso trabalho, as nossas famílias e o pão de cada dia sobre a nossa mesa. "
            "Sob a vossa proteção nos acolhemos neste dia. Amém."
        ),
        "music": PROJECT_ROOT / "data/audio/piano_clair_de_lune.mp3",
        "image": PROJECT_ROOT / "data/saints/images/nossa_senhora_de_fatima.jpg",
        "zoom": False,
    },
    # 3. 15:00 - Hora da Misericórdia (Divina Misericórdia)
    {
        "slot": "hour_15",
        "title": "15:00 — Hora da Divina Misericordia",
        "badge": "15:00 | HORA DA MISERICORDIA",
        "text": (
            "Às três horas da tarde, expirastes, Jesus, e uma fonte de vida brotou para as almas. "
            "Ó Sangue e Água que jorrastes do Coração de Jesus como fonte de misericórdia para nós, eu confio em Vós. "
            "Deus Santo, Deus Forte, Deus Imortal, tende piedade de nós e do mundo inteiro. "
            "Jesus, eu confio em Vós."
        ),
        "music": PROJECT_ROOT / "data/audio/cordas_bach_air.mp3",
        "image": PROJECT_ROOT / "data/saints/images/10-28.jpg",
        "zoom": True,
    },
    # 4. 18:00 - Hora da Ave-Maria (Vésperas)
    {
        "slot": "hour_18",
        "title": "18:00 — Hora da Ave-Maria e Agradecimento do Dia",
        "badge": "18:00 | HORA DA AVE-MARIA",
        "text": (
            "Às seis horas da tarde, as badaladas dos sinos nos convidam à oração. "
            "Ave Maria, cheia de graça, o Senhor é convosco, bendita sois vós entre as mulheres "
            "e bendito é o fruto do vosso ventre, Jesus. "
            "Santa Maria, Mãe de Deus, rogai por nós pecadores, agora e na hora de nossa morte. "
            "Obrigado, Senhor, por todo o trabalho e bênçãos deste dia. Amém."
        ),
        "music": PROJECT_ROOT / "data/audio/canto_gregoriano.mp3",
        "image": PROJECT_ROOT / "data/saints/images/s_o_bento.jpg",
        "zoom": False,
    },
    # 5. 21:00 - Completas & Salmo 91 (Proteção do Lar e Descanso)
    {
        "slot": "hour_21",
        "title": "21:00 — Completas e Salmo 91 de Protecao da Noite",
        "badge": "21:00 | ORACAO DA NOITE",
        "text": (
            "Aquele que habita no esconderijo do Altíssimo, à sombra do Onipotente descansará. "
            "Direi do Senhor: Ele é o meu Deus, o meu refúgio, a minha fortaleza, e nele confiarei. "
            "Ele te cobrirá com as suas penas, e debaixo das suas asas estarás seguro. "
            "Não terás medo dos terrores da noite. "
            "Aos seus anjos dará ordens a teu respeito, para te guardarem em todos os teus caminhos. "
            "Dorme em paz a tua família nesta noite. Amém."
        ),
        "music": PROJECT_ROOT / "data/audio/piano_nocturne.mp3",
        "image": PROJECT_ROOT / "data/saints/images/santo_ant_nio_de_sant_anna_galv_o.jpg",
        "zoom": True,
    },
]


def build_all_canonical_hours():
    for item in CANONICAL_SLOTS:
        slot = item["slot"]
        voice_mp3 = OUTPUT_HOURS / f"voice_{slot}.mp3"
        mix_mp3 = OUTPUT_HOURS / f"mix_{slot}.mp3"
        out_916 = base_916 / f"{slot}.mp4"
        out_169 = base_169 / f"{slot}.mp4"

        logger.info(f"Sintetizando voz para horário {slot} ({item['title']})...")
        _, timing = _generate_narration_segment(
            text=item["text"],
            output_path=voice_mp3,
            voice="pt-BR-AntonioNeural",
            rate="-5%",
            pitch="-2Hz"
        )

        logger.info(f"Mixando música para horário {slot}...")
        mix_voice_and_music(voice_mp3, item["music"], mix_mp3)

        logger.info(f"Renderizando vídeos 9:16 e 16:9 para horário {slot}...")
        render_block(item["image"], mix_mp3, out_916, out_169, timing, zoom_in=item["zoom"])

    logger.info("Todos os 5 horários canônicos foram renderizados com sucesso!")


if __name__ == "__main__":
    build_all_canonical_hours()
