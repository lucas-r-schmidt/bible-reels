"""Build Dual Format Pilot (9:16 Vertical + 16:9 Horizontal with blurred ambient background).
Combines clean sacred art with gentle Ken Burns motion, live banners, and solemn prayer narration.
"""

import sys
import logging
import subprocess
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("build_dual_pilot")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

FONT_PATH = str((PROJECT_ROOT / "data/fonts/Montserrat-Bold.ttf").resolve()).replace("\\", "/")
FONT_ESCAPED = FONT_PATH.replace(":", "\\:")


def render_dual_format_pilot():
    out_dir = PROJECT_ROOT / "output/live_stream/pilot"
    out_dir.mkdir(parents=True, exist_ok=True)

    img = PROJECT_ROOT / "output/carousels/carousel_0031_Nossa_Senhora_Aparecida/scenes/scene_01.png"
    aud = PROJECT_ROOT / "output/carousels/carousel_0031_Nossa_Senhora_Aparecida/carousel_audio.mp3"

    out_916 = out_dir / "pilot_aparecida_916.mp4"
    out_169 = out_dir / "pilot_aparecida_169.mp4"

    top_text = "AO VIVO | Consagracao a Nossa Senhora Aparecida"
    bottom_text = "Deixe o nome da sua familia nos comentarios 🙏"

    # 1. Render 9:16 (Vertical)
    vf_916 = (
        f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
        f"zoompan=z='min(zoom+0.0003,1.15)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1026:s=1080x1920:fps=25,"
        f"drawtext=fontfile='{FONT_ESCAPED}':text='{top_text}':fontcolor=white:fontsize=36:x=(w-text_w)/2:y=100:box=1:boxcolor=black@0.7:boxborderw=14,"
        f"drawtext=fontfile='{FONT_ESCAPED}':text='{bottom_text}':fontcolor=white:fontsize=32:x=(w-text_w)/2:y=1780:box=1:boxcolor=black@0.7:boxborderw=14,"
        f"format=yuv420p"
    )

    cmd_916 = [
        "ffmpeg", "-y",
        "-loop", "1", "-i", str(img),
        "-i", str(aud),
        "-vf", vf_916,
        "-t", "41.04", "-r", "25",
        "-c:v", "libx264", "-preset", "veryfast",
        "-profile:v", "main", "-level", "4.1",
        "-b:v", "4500k", "-minrate", "4500k", "-maxrate", "4500k", "-bufsize", "9000k",
        "-pix_fmt", "yuv420p",
        "-g", "50", "-keyint_min", "50",
        "-c:a", "aac", "-ac", "2", "-ar", "44100", "-b:a", "128k",
        str(out_916)
    ]

    logger.info("Renderizando piloto 9:16 (Vertical)...")
    subprocess.run(cmd_916, check=True)

    # 2. Render 16:9 (Horizontal)
    # Uses blurred ambient background + centered sacred art + live top/bottom banners
    # No black bars on desktop/TV!
    filter_complex_169 = (
        "[0:v]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,boxblur=25:5[bg];"
        "[0:v]scale=-1:1080[fg];"
        "[bg][fg]overlay=(W-w)/2:0[v];"
        f"[v]drawtext=fontfile='{FONT_ESCAPED}':text='{top_text}':fontcolor=white:fontsize=38:x=(w-text_w)/2:y=60:box=1:boxcolor=black@0.7:boxborderw=14,"
        f"drawtext=fontfile='{FONT_ESCAPED}':text='{bottom_text}':fontcolor=white:fontsize=34:x=(w-text_w)/2:y=990:box=1:boxcolor=black@0.7:boxborderw=14,"
        "format=yuv420p[outv]"
    )

    cmd_169 = [
        "ffmpeg", "-y",
        "-loop", "1", "-i", str(img),
        "-i", str(aud),
        "-filter_complex", filter_complex_169,
        "-map", "[outv]", "-map", "1:a",
        "-t", "41.04", "-r", "25",
        "-c:v", "libx264", "-preset", "veryfast",
        "-profile:v", "main", "-level", "4.1",
        "-b:v", "6000k", "-minrate", "6000k", "-maxrate", "6000k", "-bufsize", "12000k",
        "-pix_fmt", "yuv420p",
        "-g", "50", "-keyint_min", "50",
        "-c:a", "aac", "-ac", "2", "-ar", "44100", "-b:a", "128k",
        str(out_169)
    ]

    logger.info("Renderizando piloto 16:9 (Horizontal com laterais preenchidas)...")
    subprocess.run(cmd_169, check=True)

    logger.info("Pilotos 9:16 e 16:9 concluidos com sucesso!")
    return out_916, out_169


if __name__ == "__main__":
    render_dual_format_pilot()
