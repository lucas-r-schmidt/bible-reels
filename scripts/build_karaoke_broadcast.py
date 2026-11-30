"""Renders devotional live broadcast with word-by-word karaoke ASS subtitles.
Removes bulky black boxes, fixes emojis, and adds beautiful golden typography + karaoke sync.
Outputs both 9:16 and 16:9 formats.
"""

import sys
import logging
import subprocess
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("build_karaoke_broadcast")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.media_gen.tts import format_ass_time, split_sentence_into_subtitles

FONTS_DIR = PROJECT_ROOT / "data/fonts"


def build_ass_subtitles(
    sentences_timing: list[tuple[float, float, str]],
    output_ass: Path,
    is_169: bool = False
) -> Path:
    """Builds styled ASS Karaoke subtitles without solid black bars."""
    res_x = 1920 if is_169 else 1080
    res_y = 1080 if is_169 else 1920
    font_size = 40 if is_169 else 52
    # Place safely above playback controls (vertical margin 260 on 9:16, 120 on 16:9)
    margin_v = 110 if is_169 else 280

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {res_x}
PlayResY: {res_y}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: DevotionalKaraoke,Montserrat,{font_size},&H0032CDFF,&H00FFFFFF,&H000A0A10,&H80000000,-1,0,0,0,100,100,0,0,1,3.5,1.5,2,70,70,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: list[str] = []
    for s_start, s_dur, text in sentences_timing:
        clean_s = (text or "").strip()
        if not clean_s:
            continue
        max_words = 8 if is_169 else 6
        chunks = split_sentence_into_subtitles(clean_s, max_words=max_words, max_chars=40)
        if not chunks:
            continue

        words = clean_s.split()
        total_sentence_chars = max(1, sum(len(w) for w in words))
        c_start = s_start

        for chunk in chunks:
            chunk_chars = sum(len(w) for w in chunk)
            c_dur = max(0.3, s_dur * (chunk_chars / total_sentence_chars))
            c_end = c_start + c_dur

            total_cs = max(10, int(round(c_dur * 100)))
            w_cs_list: list[int] = []
            for w in chunk:
                w_cs = max(10, int(round((len(w) / max(1, chunk_chars)) * total_cs)))
                w_cs_list.append(w_cs)
            diff = total_cs - sum(w_cs_list)
            if w_cs_list:
                w_cs_list[-1] = max(10, w_cs_list[-1] + diff)

            k_text = " ".join(f"{{\\k{cs}}}{w}" for w, cs in zip(chunk, w_cs_list))
            events.append(
                f"Dialogue: 0,{format_ass_time(c_start)},{format_ass_time(c_end)},DevotionalKaraoke,,0,0,0,,{k_text}"
            )
            c_start = c_end

    output_ass.parent.mkdir(parents=True, exist_ok=True)
    output_ass.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return output_ass


def get_audio_duration(audio_path: Path) -> float:
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(audio_path)
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, check=True)
        return float(res.stdout.strip())
    except Exception:
        return 60.0


def render_karaoke_block(
    image_path: Path,
    audio_path: Path,
    out_916: Path,
    out_169: Path,
    sentences_timing: list[tuple[float, float, str]],
    badge_title: str,
    zoom_in: bool = True
):
    duration = get_audio_duration(audio_path)
    fps = 25
    total_frames = int(duration * fps)

    if zoom_in:
        zoom_expr = "min(zoom+0.00025,1.14)"
    else:
        zoom_expr = "max(1.14-on*0.00025,1.0)"

    ass_916 = out_916.with_suffix(".916.ass")
    ass_169 = out_169.with_suffix(".169.ass")

    build_ass_subtitles(sentences_timing, ass_916, is_169=False)
    build_ass_subtitles(sentences_timing, ass_169, is_169=True)

    ass_916_esc = str(ass_916.resolve()).replace("\\", "/").replace(":", r"\:")
    ass_169_esc = str(ass_169.resolve()).replace("\\", "/").replace(":", r"\:")
    fonts_esc = str(FONTS_DIR.resolve()).replace("\\", "/").replace(":", r"\:")

    # 1. Render 9:16 (Vertical)
    vf_916 = (
        f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
        f"zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={total_frames}:s=1080x1920:fps={fps},"
        f"subtitles='{ass_916_esc}':fontsdir='{fonts_esc}',"
        f"format=yuv420p"
    )
    cmd_916 = [
        "ffmpeg", "-y",
        "-loop", "1", "-i", str(image_path),
        "-i", str(audio_path),
        "-vf", vf_916,
        "-t", str(duration), "-r", "25",
        "-c:v", "libx264", "-preset", "veryfast",
        "-profile:v", "main", "-level", "4.1",
        "-b:v", "4500k", "-minrate", "4500k", "-maxrate", "4500k", "-bufsize", "9000k",
        "-pix_fmt", "yuv420p",
        "-g", "50", "-keyint_min", "50",
        "-c:a", "aac", "-ac", "2", "-ar", "44100", "-b:a", "128k",
        str(out_916)
    ]
    logger.info(f"Renderizando 9:16 Karaokê: {out_916.name} ({duration:.1f}s)...")
    subprocess.run(cmd_916, check=True)

    # 2. Render 16:9 (Horizontal com blur nas laterais + Karaokê)
    filter_169 = (
        f"[0:v]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,boxblur=25:5[bg];"
        f"[0:v]scale=-1:1080:force_original_aspect_ratio=decrease[fg];"
        f"[bg][fg]overlay=(W-w)/2:(H-h)/2[merged];"
        f"[merged]zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={total_frames}:s=1920x1080:fps={fps}[zoomed];"
        f"[zoomed]subtitles='{ass_169_esc}':fontsdir='{fonts_esc}',format=yuv420p[outv]"
    )
    cmd_169 = [
        "ffmpeg", "-y",
        "-loop", "1", "-i", str(image_path),
        "-i", str(audio_path),
        "-filter_complex", filter_169,
        "-map", "[outv]", "-map", "1:a",
        "-t", str(duration), "-r", "25",
        "-c:v", "libx264", "-preset", "veryfast",
        "-profile:v", "main", "-level", "4.1",
        "-b:v", "4500k", "-minrate", "4500k", "-maxrate", "4500k", "-bufsize", "9000k",
        "-pix_fmt", "yuv420p",
        "-g", "50", "-keyint_min", "50",
        "-c:a", "aac", "-ac", "2", "-ar", "44100", "-b:a", "128k",
        str(out_169)
    ]
    logger.info(f"Renderizando 16:9 Karaokê: {out_169.name} ({duration:.1f}s)...")
    subprocess.run(cmd_169, check=True)


def build_all():
    base_916 = PROJECT_ROOT / "output/live_stream/broadcast_916"
    base_169 = PROJECT_ROOT / "output/live_stream/broadcast_169"
    base_916.mkdir(parents=True, exist_ok=True)
    base_169.mkdir(parents=True, exist_ok=True)

    # 1. Aparecida (Oração Consagração com Karaokê)
    aparecida_timing = [
        (1.0, 7.5, "Ó Maria Santíssima, pelos merecimentos de Nosso Senhor Jesus Cristo,"),
        (8.5, 7.0, "pela vossa querida imagem de Aparecida, espalhais inúmeros benefícios sobre todo o Brasil."),
        (16.0, 8.0, "Eu, embora indigno de pertencer ao número dos vossos servos, mas cheio do desejo de participar dos benefícios de vossa misericórdia,"),
        (24.5, 8.0, "prostrado a vossos pés, consagro-vos o meu entendimento, para que sempre pense no amor que mereceis;"),
        (33.0, 7.5, "consagro-vos a minha língua, para que sempre vos louve e propague a vossa devoção."),
    ]

    # 2. São Bento (Canto Gregoriano - Meditação / Contemplação)
    bento_timing = [
        (2.0, 15.0, "A Cruz Sagrada seja a minha Luz."),
        (18.0, 15.0, "Não seja o dragão meu guia."),
        (35.0, 18.0, "Retira-te, satanás!"),
        (55.0, 20.0, "Nunca me aconselhes coisas vãs."),
        (78.0, 25.0, "É mau o que tu me ofereces, bebe tu mesmo o teu veneno!"),
        (105.0, 30.0, "Paz e Bênção sob a proteção de São Bento."),
        (140.0, 45.0, "Momento de Oração e Silêncio Interior."),
    ]

    # 3. Fátima (Oração de Fátima com Karaokê)
    fatima_timing = [
        (1.0, 8.0, "Ó meu Jesus, perdoai-nos e livrai-nos do fogo do inferno,"),
        (9.5, 8.5, "levai as almas todas para o Céu e socorrei principalmente as que mais precisarem."),
        (18.5, 8.0, "Nossa Senhora de Fátima, Rainha do Santo Rosário, rogai por nós."),
        (27.0, 12.0, "Coração Imaculado de Maria, sede a nossa salvação."),
    ]

    # 4. São Judas Tadeu & Bach (Momento de Intercessão)
    judas_timing = [
        (2.0, 12.0, "São Judas Tadeu, glorioso apóstolo e fiel servo de Jesus,"),
        (15.0, 16.0, "a Igreja vos honra e invoca universalmente como patrono dos casos desesperados."),
        (33.0, 18.0, "Rogai por mim que sou tão necessitado."),
        (53.0, 20.0, "Fazei uso do privilégio particular que vos foi concedido,"),
        (75.0, 25.0, "de trazer socorro rápido e visível onde o socorro é quase impossível."),
        (102.0, 35.0, "Vinde em meu auxílio nesta grande necessidade."),
    ]

    # 5. Frei Galvão (Cura e Bênção)
    galvao_timing = [
        (1.0, 8.5, "Santíssima Trindade, Pai, Filho e Espírito Santo, eu vos adoro e vos dou graças"),
        (10.0, 9.0, "pelos dons concedidos a Santo Antônio de Sant'Anna Galvão."),
        (19.5, 9.5, "Fazei que, a seu exemplo, vivamos na caridade, na pureza e na oração."),
        (29.5, 10.0, "Por sua intercessão, alcançai-nos a graça da cura e da paz espiritual."),
    ]

    episodes = [
        (
            PROJECT_ROOT / "data/saints/images/10-12.jpg",
            PROJECT_ROOT / "output/carousels/carousel_0031_Nossa_Senhora_Aparecida/carousel_audio.mp3",
            "bloco_01_aparecida.mp4",
            aparecida_timing,
            "Nossa Senhora Aparecida",
            True
        ),
        (
            PROJECT_ROOT / "data/saints/images/s_o_bento.jpg",
            PROJECT_ROOT / "data/audio_copyrighted_backup/canto_gregoriano.mp3",
            "bloco_02_gregoriano.mp4",
            bento_timing,
            "São Bento - Canto Gregoriano",
            False
        ),
        (
            PROJECT_ROOT / "data/saints/images/nossa_senhora_de_fatima.jpg",
            PROJECT_ROOT / "output/carousels/carousel_0032_Nossa_Senhora_de_F_tima/carousel_audio.mp3",
            "bloco_03_fatima.mp4",
            fatima_timing,
            "Nossa Senhora de Fátima",
            True
        ),
        (
            PROJECT_ROOT / "data/saints/images/10-28.jpg",
            PROJECT_ROOT / "data/audio_copyrighted_backup/cordas_bach_air.mp3",
            "bloco_04_bach.mp4",
            judas_timing,
            "São Judas Tadeu - Bach",
            False
        ),
        (
            PROJECT_ROOT / "data/saints/images/santo_ant_nio_de_sant_anna_galv_o.jpg",
            PROJECT_ROOT / "output/carousels/carousel_0042_Santo_Ant_nio_de_Sant_Anna_Gal/carousel_audio.mp3",
            "bloco_05_jesus_salmo.mp4",
            galvao_timing,
            "Santo Antônio de Sant'Anna Galvão",
            True
        ),
    ]

    for img, audio, filename, timing, title, zin in episodes:
        out_916 = base_916 / filename
        out_169 = base_169 / filename
        render_karaoke_block(img, audio, out_916, out_169, timing, title, zoom_in=zin)

    # Recreate playlist files
    playlist_916 = PROJECT_ROOT / "output/live_stream/playlist_916.txt"
    playlist_169 = PROJECT_ROOT / "output/live_stream/playlist_169.txt"

    lines_916 = [f"file '{str((base_916 / ep[2]).resolve()).replace('\\', '/')}'" for ep in episodes]
    lines_169 = [f"file '{str((base_169 / ep[2]).resolve()).replace('\\', '/')}'" for ep in episodes]

    playlist_916.write_text("\n".join(lines_916), encoding="utf-8")
    playlist_169.write_text("\n".join(lines_169), encoding="utf-8")
    logger.info("Playlists 9:16 e 16:9 com Karaokê concluídas com sucesso!")


if __name__ == "__main__":
    build_all()
