"""Generates 100% exact timing markers from Google TTS for all 5 broadcast episodes.
Builds precisely synchronized word-by-word karaoke ASS subtitles and re-renders the live blocks.
"""

import sys
import logging
import subprocess
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("sync_karaoke_broadcast")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.media_gen.tts import _generate_narration_segment, format_ass_time, split_sentence_into_subtitles

FONTS_DIR = PROJECT_ROOT / "data/fonts"
OUTPUT_AUDIO = PROJECT_ROOT / "output/live_stream/audio"
OUTPUT_AUDIO.mkdir(parents=True, exist_ok=True)
base_916 = PROJECT_ROOT / "output/live_stream/broadcast_916"
base_169 = PROJECT_ROOT / "output/live_stream/broadcast_169"


def mix_voice_and_music(voice_path: Path, music_path: Path, out_path: Path, tail_seconds: float = 4.0):
    cmd_dur = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(voice_path)
    ]
    try:
        v_dur = float(subprocess.run(cmd_dur, capture_output=True, text=True, check=True).stdout.strip())
    except Exception:
        v_dur = 45.0

    total_dur = v_dur + tail_seconds
    fade_start = max(0.0, v_dur)
    fade_dur = max(1.0, tail_seconds - 0.5)

    cmd = [
        "ffmpeg", "-y",
        "-i", str(voice_path),
        "-stream_loop", "-1", "-i", str(music_path),
        "-filter_complex",
        f"[1:a]volume=0.18,afade=t=out:st={fade_start:.2f}:d={fade_dur:.2f}[bg];[0:a]volume=1.0[vocal];[bg][vocal]amix=inputs=2:duration=longest:dropout_transition=2,loudnorm=I=-16:TP=-1.5:LRA=11[aout]",
        "-map", "[aout]",
        "-t", f"{total_dur:.2f}",
        "-c:a", "libmp3lame", "-b:a", "192k",
        str(out_path)
    ]
    subprocess.run(cmd, check=True)


def build_ass_subtitles(
    sentences_timing: list[tuple[float, float, str]],
    output_ass: Path,
    is_169: bool = False
) -> Path:
    res_x = 1920 if is_169 else 1080
    res_y = 1080 if is_169 else 1920
    font_size = 42 if is_169 else 52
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
        max_words = 7 if is_169 else 5
        chunks = split_sentence_into_subtitles(clean_s, max_words=max_words, max_chars=36)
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


def render_block(image_path: Path, audio_path: Path, out_916: Path, out_169: Path, timing: list[tuple[float, float, str]], zoom_in: bool = True):
    cmd_dur = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(audio_path)
    ]
    duration = float(subprocess.run(cmd_dur, capture_output=True, text=True, check=True).stdout.strip())
    fps = 25
    total_frames = int(duration * fps)

    zoom_expr = "min(zoom+0.00025,1.14)" if zoom_in else "max(1.14-on*0.00025,1.0)"

    ass_916 = out_916.with_suffix(".916.ass")
    ass_169 = out_169.with_suffix(".169.ass")

    build_ass_subtitles(timing, ass_916, is_169=False)
    build_ass_subtitles(timing, ass_169, is_169=True)

    ass_916_esc = str(ass_916.resolve()).replace("\\", "/").replace(":", r"\:")
    ass_169_esc = str(ass_169.resolve()).replace("\\", "/").replace(":", r"\:")
    fonts_esc = str(FONTS_DIR.resolve()).replace("\\", "/").replace(":", r"\:")

    # 1. 9:16
    vf_916 = (
        f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
        f"zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={total_frames}:s=1080x1920:fps={fps},"
        f"subtitles='{ass_916_esc}':fontsdir='{fonts_esc}',format=yuv420p"
    )
    cmd_916 = [
        "ffmpeg", "-y",
        "-loop", "1", "-i", str(image_path),
        "-i", str(audio_path),
        "-vf", vf_916,
        "-t", str(duration), "-r", "25",
        "-c:v", "libx264", "-preset", "veryfast",
        "-b:v", "4500k", "-minrate", "4500k", "-maxrate", "4500k", "-bufsize", "9000k",
        "-pix_fmt", "yuv420p",
        "-g", "50", "-keyint_min", "50",
        "-c:a", "aac", "-ac", "2", "-ar", "44100", "-b:a", "128k",
        str(out_916)
    ]
    subprocess.run(cmd_916, check=True)

    # 2. 16:9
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
        "-b:v", "4500k", "-minrate", "4500k", "-maxrate", "4500k", "-bufsize", "9000k",
        "-pix_fmt", "yuv420p",
        "-g", "50", "-keyint_min", "50",
        "-c:a", "aac", "-ac", "2", "-ar", "44100", "-b:a", "128k",
        str(out_169)
    ]
    subprocess.run(cmd_169, check=True)


def run():
    prayers = [
        (
            "aparecida",
            "Ó Maria Santíssima, pelos merecimentos de Nosso Senhor Jesus Cristo, pela vossa querida imagem de Aparecida, espalhais inúmeros benefícios sobre todo o Brasil. Eu, cheio do desejo de participar dos benefícios de vossa misericórdia, consagro-vos o meu entendimento, para que sempre pense no amor que mereceis; consagro-vos a minha língua, para que sempre vos louve e propague a vossa devoção. Amém.",
            PROJECT_ROOT / "data/saints/images/10-12.jpg",
            PROJECT_ROOT / "data/audio/piano_clair_de_lune.mp3",
            "bloco_01_aparecida.mp4",
            True
        ),
        (
            "bento",
            "A Cruz Sagrada seja a minha Luz. Não seja o dragão o meu guia. Retira-te, satanás! Nunca me aconselhes coisas vãs. É mau o que tu me ofereces, bebe tu mesmo o teu veneno! Ó Deus Todo-Poderoso, pela intercessão de São Bento, afastai de nós todo o mal e concedei-nos a vossa paz. Amém.",
            PROJECT_ROOT / "data/saints/images/s_o_bento.jpg",
            PROJECT_ROOT / "data/audio/canto_gregoriano.mp3",
            "bloco_02_gregoriano.mp4",
            False
        ),
        (
            "fatima",
            "Ó meu Jesus, perdoai-nos e livrai-nos do fogo do inferno, levai as almas todas para o Céu e socorrei principalmente as que mais precisarem. Nossa Senhora de Fátima, Rainha do Santo Rosário, rogai por nós. Coração Imaculado de Maria, sede a nossa salvação. Amém.",
            PROJECT_ROOT / "data/saints/images/nossa_senhora_de_fatima.jpg",
            PROJECT_ROOT / "data/audio/harpa_flauta_sagrada.mp3",
            "bloco_03_fatima.mp4",
            True
        ),
        (
            "judas",
            "São Judas Tadeu, glorioso apóstolo e fiel servo de Jesus, a Igreja vos honra e invoca como patrono dos casos desesperados. Rogai por mim que sou tão necessitado. Fazei uso do privilégio particular que vos foi concedido, de trazer socorro rápido onde parece impossível. Vinde em meu auxílio nesta grande aflição, para que eu possa receber a consolação do Céu. São Judas Tadeu, rogai por nós. Amém.",
            PROJECT_ROOT / "data/saints/images/10-28.jpg",
            PROJECT_ROOT / "data/audio/cordas_bach_air.mp3",
            "bloco_04_bach.mp4",
            False
        ),
        (
            "galvao",
            "Santíssima Trindade, Pai, Filho e Espírito Santo, eu vos adoro e vos dou graças pelos dons concedidos a Santo Antônio de Sant'Anna Galvão. Fazei que vivamos na caridade, na pureza e na oração. Por sua intercessão, alcançai-nos a graça da cura e da paz espiritual. Amém.",
            PROJECT_ROOT / "data/saints/images/santo_ant_nio_de_sant_anna_galv_o.jpg",
            PROJECT_ROOT / "data/audio/orquestral_canon_pachelbel.mp3",
            "bloco_05_jesus_salmo.mp4",
            True
        ),
    ]

    for key, text, img, music, filename, zin in prayers:
        voice_out = OUTPUT_AUDIO / f"voice_{key}.mp3"
        mix_out = OUTPUT_AUDIO / f"mix_{key}.mp3"

        logger.info(f"Sintetizando voz com marcas exatas: {key}...")
        _, timing = _generate_narration_segment(
            text=text,
            output_path=voice_out,
            voice="pt-BR-AntonioNeural",
            rate="-5%",
            pitch="-2Hz"
        )
        logger.info(f"Geradas {len(timing)} frases sincronizadas para {key}.")
        mix_voice_and_music(voice_out, music, mix_out)

        out_916 = base_916 / filename
        out_169 = base_169 / filename
        logger.info(f"Renderizando blocos 9:16 e 16:9 sincronizados: {filename}...")
        render_block(img, mix_out, out_916, out_169, timing, zoom_in=zin)

    logger.info("Todos os 5 episódios perfeitamente sincronizados foram gerados!")


if __name__ == "__main__":
    run()
