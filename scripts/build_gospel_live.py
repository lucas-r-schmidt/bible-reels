"""
scripts/build_gospel_live.py
-----------------------------
Gera os blocos devocionais e especiais para a Live 24/7 do Canal Evangélico / Gospel.
Cria versões em 16:9 (Horizontal / TV) e 9:16 (Vertical / Mobile/Shorts).
Cada bloco dura exatamente o tempo da fala narrada + 4 segundos de fade-out musical suave.
"""
import sys
import logging
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("build_gospel_live")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.media_gen.tts import _generate_narration_segment
from scripts.sync_karaoke_broadcast import mix_voice_and_music, render_block

LIVE_GOSPEL_DIR = PROJECT_ROOT / "output" / "live_stream_gospel"
BROADCAST_169 = LIVE_GOSPEL_DIR / "broadcast_169"
BROADCAST_916 = LIVE_GOSPEL_DIR / "broadcast_916"
HOURS_169 = LIVE_GOSPEL_DIR / "canonical_hours" / "169"
HOURS_916 = LIVE_GOSPEL_DIR / "canonical_hours" / "916"

for d in (BROADCAST_169, BROADCAST_916, HOURS_169, HOURS_916):
    d.mkdir(parents=True, exist_ok=True)

AUDIO_DIR = PROJECT_ROOT / "data" / "audio"
TEMP_AUDIO = LIVE_GOSPEL_DIR / "temp_audio"
TEMP_AUDIO.mkdir(parents=True, exist_ok=True)

# Imagens fotográficas reais e puramente da natureza/Bíblia para o Canal Gospel (zero iconografia/estátuas)
GOSPEL_BG_DIR = PROJECT_ROOT / "data" / "backgrounds" / "cache"
DEFAULT_IMG = GOSPEL_BG_DIR / "gospel_nature_1.jpg"

BLOCK_BACKGROUNDS = {
    "bloco_01_salmo91": GOSPEL_BG_DIR / "gospel_landscape_clean.jpg",
    "bloco_02_salmo23": GOSPEL_BG_DIR / "gospel_nature_2.jpg",
    "bloco_03_isaias41": GOSPEL_BG_DIR / "gospel_nature_1.jpg",
    "bloco_04_salmo121": GOSPEL_BG_DIR / "gospel_nature_3.jpg",
    "bloco_05_familia": GOSPEL_BG_DIR / "gospel_bible_macro.jpg",
    "bloco_06_castelo_forte": GOSPEL_BG_DIR / "gospel_nature_2.jpg",
    "bloco_07_spurgeon_confianca": GOSPEL_BG_DIR / "gospel_landscape_clean.jpg",
}

GOSPEL_BROADCAST_BLOCKS = [
    {
        "key": "bloco_01_salmo91",
        "title": "Salmo 91 — Proteção e Refúgio",
        "text": (
            "Aquele que habita no esconderijo do Altíssimo, à sombra do Onipotente descansará. "
            "Direi do Senhor: Ele é o meu Deus, o meu refúgio, a minha fortaleza, e nele confiarei. "
            "Porque ele te livrará do laço do passarinheiro, e da peste perniciosa. "
            "Ele te cobrirá com as suas penas, e debaixo das suas asas te confiarás. "
            "Nenhum mal te sucederá, nem praga alguma chegará à tua tenda. Amém."
        ),
        "music": AUDIO_DIR / "piano_clair_de_lune.mp3",
        "zoom": True,
    },
    {
        "key": "bloco_02_salmo23",
        "title": "Salmo 23 — O Senhor é o meu Pastor",
        "text": (
            "O Senhor é o meu pastor, nada me faltará. "
            "Deitar-me faz em verdes pastos, guia-me mansamente a águas tranquilas. "
            "Refrigera a minha alma; guia-me pelas veredas da justiça, por amor do seu nome. "
            "Ainda que eu andasse pelo vale da sombra da morte, não temeria mal algum, porque tu estás comigo. "
            "Certamente que a bondade e a misericórdia me seguirão todos os dias da minha vida. Amém."
        ),
        "music": AUDIO_DIR / "cordas_bach_air.mp3",
        "zoom": False,
    },
    {
        "key": "bloco_03_isaias41",
        "title": "Isaías 41:10 — Força contra o Medo",
        "text": (
            "Não temas, porque eu sou contigo; não te assombres, porque eu sou o teu Deus; "
            "eu te fortaleço, e te ajudo, e te sustento com a destra da minha justiça. "
            "Eis que envergonhados e confundidos serão todos os que se indignaram contra ti. "
            "Porque eu, o Senhor teu Deus, te tomo pela tua mão direita, e te digo: Não temas, eu te ajudo. Amém."
        ),
        "music": AUDIO_DIR / "piano_nocturne.mp3",
        "zoom": True,
    },
    {
        "key": "bloco_04_salmo121",
        "title": "Salmo 121 — O Socorro que vem do Senhor",
        "text": (
            "Elevo os meus olhos para os montes, de onde vem o meu socorro? "
            "O meu socorro vem do Senhor que fez o céu e a terra. "
            "Não deixará vacilar o teu pé; aquele que te guarda não tosquenejará. "
            "O Senhor é quem te guarda; o Senhor é a tua sombra à tua direita. "
            "O Senhor guardará a tua entrada e a tua saída, desde agora e para sempre. Amém."
        ),
        "music": AUDIO_DIR / "orquestral_canon_pachelbel.mp3",
        "zoom": False,
    },
    {
        "key": "bloco_05_familia",
        "title": "Bênção do Lar e da Família",
        "text": (
            "Eu e a minha casa serviremos ao Senhor. "
            "Bem-aventurado aquele que teme ao Senhor e anda nos seus caminhos. "
            "A tua mulher será como a videira frutífera aos lados da tua casa; "
            "os teus filhos como plantas de oliveira à roda da tua mesa. "
            "Que a paz de Deus reine em tua família hoje e para sempre. Amém."
        ),
        "music": AUDIO_DIR / "violoncelo_devocional_bach.mp3",
        "zoom": True,
    },
    {
        "key": "bloco_06_castelo_forte",
        "title": "Castelo Forte — Salmo 46 e Refúgio Inabalável",
        "text": (
            "Castelo forte é nosso Deus, refúgio e fortaleza, socorro bem presente nas maiores tribulações. "
            "Ainda que a terra se mude e os montes se transportem para o meio dos mares, não temeremos. "
            "O Senhor dos Exércitos está conosco; o Deus de Jacó é o nosso refúgio seguro. "
            "Aquietai-vos e sabei que Ele é Deus. Descansa a tua alma, porque o Senhor cuida de ti. Amém."
        ),
        "music": AUDIO_DIR / "orquestral_canon_pachelbel.mp3",
        "zoom": False,
    },
    {
        "key": "bloco_07_spurgeon_confianca",
        "title": "Confiança e Paz na Promessa de Deus",
        "text": (
            "Não olhe para a força dos seus problemas; olhe para a fidelidade daquele que prometeu. "
            "A graça de Deus basta para cada minuto do dia de hoje. "
            "A ansiedade não esvazia o amanhã de suas tristezas, apenas esvazia o hoje de suas forças. "
            "Entrega o teu caminho ao Senhor, confia nele, e o mais Ele fará. Amém."
        ),
        "music": AUDIO_DIR / "harpa_flauta_sagrada.mp3",
        "zoom": True,
    },
]

# Blocos de Horários Especiais da Live Gospel (06:00, 12:00, 21:00)
GOSPEL_SPECIAL_HOURS = [
    {
        "slot": "hour_06",
        "title": "06:00 — Café com Deus e Consagração da Manhã",
        "text": (
            "06:00. Café com Deus e Consagração da Manhã. "
            "Faze-me ouvir a tua benignidade pela manhã, pois em ti confio; "
            "faze-me saber o caminho que devo seguir, porque a ti levanto a minha alma. "
            "Ensina-me a fazer a tua vontade, pois és o meu Deus; o teu Espírito é bom; "
            "guie-me por terra plana. Senhor Jesus, abençoa o nosso dia, a nossa família e o nosso trabalho. Amém."
        ),
        "music": AUDIO_DIR / "orquestral_canon_pachelbel.mp3",
        "zoom": True,
    },
    {
        "slot": "hour_12",
        "title": "12:00 — Meio-Dia de Fé e Renovação de Forças",
        "text": (
            "12:00. Pílula de Fé do Meio-Dia. "
            "Não andeis ansiosos por coisa alguma; antes, em tudo, sejam os vossos pedidos conhecidos diante de Deus pela oração e súplica, com ação de graças. "
            "E a paz de Deus, que excede todo o entendimento, guardará os vossos corações e os vossos sentimentos em Cristo Jesus. "
            "Os que esperam no Senhor renovarão as suas forças; subirão com asas como águias. Amém."
        ),
        "music": AUDIO_DIR / "piano_nocturne.mp3",
        "zoom": False,
    },
    {
        "slot": "hour_21",
        "title": "21:00 — Oração da Noite e Descanso em Deus",
        "text": (
            "21:00. Oração da Noite e Salmo de Paz. "
            "Em paz também me deitarei e dormirei, porque só tu, Senhor, me fazes habitar em segurança. "
            "Aquele que habita no esconderijo do Altíssimo, à sombra do Onipotente descansará. "
            "Entrego este dia em tuas mãos, Senhor Jesus. Perdoa as nossas faltas, acalma a nossa mente e concede-nos uma noite de descanso e paz. Amém."
        ),
        "music": AUDIO_DIR / "piano_clair_de_lune.mp3",
        "zoom": True,
    },
]


def build_all():
    logger.info("=== Construindo Blocos da Live 24/7 Gospel ===")

    # 1. Constrói os 5 blocos da playlist contínua
    for b in GOSPEL_BROADCAST_BLOCKS:
        key = b["key"]
        v_out = TEMP_AUDIO / f"voice_{key}.mp3"
        m_out = TEMP_AUDIO / f"mix_{key}.mp3"

        logger.info(f"Sintetizando voz para: {b['title']}...")
        _, timing = _generate_narration_segment(
            text=b["text"],
            output_path=v_out,
            voice="pt-BR-AntonioNeural",
            rate="-4%",
            pitch="-2Hz"
        )
        mix_voice_and_music(v_out, b["music"], m_out, tail_seconds=4.0)

        out_916 = BROADCAST_916 / f"{key}.mp4"
        out_169 = BROADCAST_169 / f"{key}.mp4"
        bg_for_block = BLOCK_BACKGROUNDS.get(key, DEFAULT_IMG)
        logger.info(f"Renderizando {key}.mp4 (16:9 e 9:16) com fundo {bg_for_block.name}...")
        render_block(bg_for_block, m_out, out_916, out_169, timing, zoom_in=b["zoom"])

    # 2. Constrói os 3 blocos de horários especiais (hour_06, hour_12, hour_21)
    for h in GOSPEL_SPECIAL_HOURS:
        slot = h["slot"]
        v_out = TEMP_AUDIO / f"voice_{slot}.mp3"
        m_out = TEMP_AUDIO / f"mix_{slot}.mp3"

        logger.info(f"Sintetizando voz para horário especial: {h['title']}...")
        _, timing = _generate_narration_segment(
            text=h["text"],
            output_path=v_out,
            voice="pt-BR-AntonioNeural",
            rate="-4%",
            pitch="-2Hz"
        )
        mix_voice_and_music(v_out, h["music"], m_out, tail_seconds=4.0)

        out_916 = HOURS_916 / f"{slot}.mp4"
        out_169 = HOURS_169 / f"{slot}.mp4"
        logger.info(f"Renderizando horário especial {slot}.mp4 (16:9 e 9:16)...")
        render_block(DEFAULT_IMG, m_out, out_916, out_169, timing, zoom_in=h["zoom"])

    # 3. Cria arquivos de playlist.txt para concat/streamer
    for fmt_name, b_dir in (("169", BROADCAST_169), ("916", BROADCAST_916)):
        p_file = LIVE_GOSPEL_DIR / f"playlist_{fmt_name}.txt"
        lines = []
        for b in GOSPEL_BROADCAST_BLOCKS:
            fpath = b_dir / f"{b['key']}.mp4"
            lines.append(f"file '{fpath.resolve()}'")
        p_file.write_text("\n".join(lines), encoding="utf-8")
        logger.info(f"Playlist gerada: {p_file}")

    logger.info("✅ Todos os blocos da Live Gospel 24/7 foram construídos com sucesso!")


if __name__ == "__main__":
    build_all()
