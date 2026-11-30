"""Build Full Dual-Format Broadcast Episodes (16:9 Desktop/TV and 9:16 Mobile/Shorts).
Generates both aspect ratios for each devotional block and builds independent playlists.
"""

import sys
import logging
import subprocess
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("build_dual_broadcast")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

FONT_PATH = str((PROJECT_ROOT / "data/fonts/Montserrat-Bold.ttf").resolve()).replace("\\", "/")
FONT_ESCAPED = FONT_PATH.replace(":", "\\:")


def get_audio_duration(audio_path: Path) -> float:
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(audio_path)
    ]
    try:
        return float(subprocess.check_output(cmd, text=True).strip())
    except Exception:
        return 60.0


def render_block(image_path: Path, audio_path: Path, out_916: Path, out_169: Path, top_text: str, bottom_text: str, zoom_in: bool = True):
    duration = get_audio_duration(audio_path)
    fps = 25
    total_frames = int(duration * fps)

    if zoom_in:
        zoom_expr = "min(zoom+0.00025,1.14)"
    else:
        zoom_expr = "max(1.14-on*0.00025,1.0)"

    top_clean = top_text.replace("'", "").replace(":", " -")
    btm_clean = bottom_text.replace("'", "").replace(":", " -")

    # 1. Render 9:16 (Vertical)
    if not (out_916.exists() and out_916.stat().st_size > 500000):
        vf_916 = (
            f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
            f"zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={total_frames}:s=1080x1920:fps={fps},"
            f"drawtext=fontfile='{FONT_ESCAPED}':text='{top_clean}':fontcolor=white:fontsize=36:x=(w-text_w)/2:y=100:box=1:boxcolor=black@0.7:boxborderw=14,"
            f"drawtext=fontfile='{FONT_ESCAPED}':text='{btm_clean}':fontcolor=white:fontsize=32:x=(w-text_w)/2:y=1780:box=1:boxcolor=black@0.7:boxborderw=14,"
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
        logger.info(f"Renderizando 9:16: {out_916.name} ({duration:.1f}s)...")
        subprocess.run(cmd_916, check=True)

    # 2. Render 16:9 (Horizontal)
    if not (out_169.exists() and out_169.stat().st_size > 500000):
        filter_169 = (
            "[0:v]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,boxblur=25:5[bg];"
            "[0:v]scale=-1:1080[fg];"
            "[bg][fg]overlay=(W-w)/2:0[v];"
            f"[v]drawtext=fontfile='{FONT_ESCAPED}':text='{top_clean}':fontcolor=white:fontsize=38:x=(w-text_w)/2:y=60:box=1:boxcolor=black@0.7:boxborderw=14,"
            f"drawtext=fontfile='{FONT_ESCAPED}':text='{btm_clean}':fontcolor=white:fontsize=34:x=(w-text_w)/2:y=990:box=1:boxcolor=black@0.7:boxborderw=14,"
            "format=yuv420p[outv]"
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
            "-b:v", "6000k", "-minrate", "6000k", "-maxrate", "6000k", "-bufsize", "12000k",
            "-pix_fmt", "yuv420p",
            "-g", "50", "-keyint_min", "50",
            "-c:a", "aac", "-ac", "2", "-ar", "44100", "-b:a", "128k",
            str(out_169)
        ]
        logger.info(f"Renderizando 16:9: {out_169.name} ({duration:.1f}s)...")
        subprocess.run(cmd_169, check=True)


def build_dual_broadcast():
    base_916 = PROJECT_ROOT / "output/live_stream/broadcast_916"
    base_169 = PROJECT_ROOT / "output/live_stream/broadcast_169"
    base_916.mkdir(parents=True, exist_ok=True)
    base_169.mkdir(parents=True, exist_ok=True)

    episodes = [
        # 1. Aparecida - Oração
        (
            PROJECT_ROOT / "output/carousels/carousel_0031_Nossa_Senhora_Aparecida/scenes/scene_01.png",
            PROJECT_ROOT / "output/carousels/carousel_0031_Nossa_Senhora_Aparecida/carousel_audio.mp3",
            "bloco_01_aparecida.mp4",
            "AO VIVO | Consagracao a Nossa Senhora Aparecida",
            "Deixe o nome da sua familia nos comentarios 🙏",
            True
        ),
        # 2. Canto Gregoriano - Meditação
        (
            PROJECT_ROOT / "output/carousels/carousel_0033_Nossa_Senhora_Aparecida/scenes/scene_01.png",
            PROJECT_ROOT / "data/audio_copyrighted_backup/canto_gregoriano.mp3",
            "bloco_02_gregoriano.mp4",
            "AO VIVO | Meditacao e Paz com Nossa Senhora",
            "Escreva seu Amem para receber esta bencao 🙏",
            False
        ),
        # 3. Fátima - Oração
        (
            PROJECT_ROOT / "output/carousels/carousel_0032_Nossa_Senhora_de_F_tima/scenes/scene_01.png",
            PROJECT_ROOT / "output/carousels/carousel_0032_Nossa_Senhora_de_F_tima/carousel_audio.mp3",
            "bloco_03_fatima.mp4",
            "AO VIVO | Oracao a Nossa Senhora de Fatima",
            "Peca sua graca e protecao divina nos comentarios 🙏",
            True
        ),
        # 4. Violoncelo de Bach - Recolhimento
        (
            PROJECT_ROOT / "output/carousels/carousel_0034_Nossa_Senhora_de_F_tima/scenes/scene_01.png",
            PROJECT_ROOT / "data/audio_copyrighted_backup/violoncelo_devocional_bach.mp3",
            "bloco_04_bach.mp4",
            "AO VIVO | Momento de Graca e Recolhimento",
            "Deus esta ouvindo sua oracao neste momento 🙏",
            False
        ),
        # 5. Jesus Misericordioso - Salmo
        (
            PROJECT_ROOT / "output/carousels/verse_0031/scenes/scene_01.png",
            PROJECT_ROOT / "data/audio_copyrighted_backup/orquestral_canon_pachelbel.mp3",
            "bloco_05_jesus_salmo.mp4",
            "AO VIVO | Salmo de Protecao e Refugio Divino",
            "Escreva 'Jesus, eu confio em Vos' nos comentarios 🙏",
            True
        ),
    ]

    list_916, list_169 = [], []
    for img, aud, name, top, btm, z_in in episodes:
        f_916 = base_916 / name
        f_169 = base_169 / name
        render_block(img, aud, f_916, f_169, top, btm, z_in)
        list_916.append(f_916)
        list_169.append(f_169)

    # Build playlists
    p_916 = PROJECT_ROOT / "output/live_stream/playlist_916.txt"
    p_169 = PROJECT_ROOT / "output/live_stream/playlist_169.txt"

    lines_916, lines_169 = [], []
    for _ in range(30):
        for f in list_916:
            lines_916.append(f"file '{str(f.resolve()).replace('\\', '/')}'")
        for f in list_169:
            lines_169.append(f"file '{str(f.resolve()).replace('\\', '/')}'")

    p_916.write_text("\n".join(lines_916), encoding="utf-8")
    p_169.write_text("\n".join(lines_169), encoding="utf-8")
    logger.info("Playlists 9:16 e 16:9 criadas com sucesso!")


if __name__ == "__main__":
    build_dual_broadcast()
