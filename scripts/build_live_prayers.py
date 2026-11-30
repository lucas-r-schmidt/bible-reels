"""Build Full Devotional Live Videos with on-screen prayers, text and sacred audio.
Combines narrated prayer slide videos (complete with text and spoken prayer)
with meditative sacred instrumental music in a continuous 1080x1920 broadcast.
"""

import sys
import logging
import subprocess
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("build_live_prayers")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))


def build_concatenated_prayer_video(carousel_dir: Path, output_mp4: Path) -> bool:
    """Concatenates all 4 video slides of a carousel into a single continuous full prayer video."""
    video_slides = sorted(list((carousel_dir / "video_slides").glob("slide_*.mp4")))
    if not video_slides:
        return False

    temp_list = output_mp4.parent / f"list_{output_mp4.stem}.txt"
    lines = [f"file '{str(s.resolve()).replace('\\', '/')}'" for s in video_slides]
    temp_list.write_text("\n".join(lines), encoding="utf-8")

    # Re-encode to uniform 1080x1920 25fps Stereo 44.1kHz
    cmd = [
        "ffmpeg",
        "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", str(temp_list),
        "-vf", "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=black",
        "-r", "25",
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-profile:v", "main",
        "-level", "4.1",
        "-b:v", "4500k",
        "-maxrate", "5000k",
        "-bufsize", "9000k",
        "-pix_fmt", "yuv420p",
        "-g", "50",
        "-keyint_min", "50",
        "-sc_threshold", "0",
        "-c:a", "aac",
        "-ac", "2",
        "-ar", "44100",
        "-b:a", "128k",
        str(output_mp4),
    ]

    try:
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if temp_list.exists():
            temp_list.unlink()
        return True
    except subprocess.CalledProcessError as e:
        logger.error(f"Erro ao concatenar oracao {carousel_dir.name}: {e}")
        return False


def build_live_channel():
    """Builds the complete prayer + meditation live broadcast clips."""
    live_dir = PROJECT_ROOT / "output/live_stream/broadcast"
    live_dir.mkdir(parents=True, exist_ok=True)

    # 1. Narrated Prayers with full on-screen texts
    carousels = [
        (PROJECT_ROOT / "output/carousels/carousel_0031_Nossa_Senhora_Aparecida", "oracao_01_aparecida.mp4"),
        (PROJECT_ROOT / "output/carousels/carousel_0032_Nossa_Senhora_de_F_tima", "oracao_02_fatima.mp4"),
        (PROJECT_ROOT / "output/carousels/carousel_0042_Santo_Ant_nio_de_Sant_Anna_Gal", "oracao_03_frei_galvao.mp4"),
        (PROJECT_ROOT / "output/carousels/carousel_0046_Santa_Catarina_de_Alexandria", "oracao_04_santa_catarina.mp4"),
    ]

    final_playlist_files = []

    for c_dir, out_name in carousels:
        out_file = live_dir / out_name
        logger.info(f"Gerando bloco de oração lida na tela: {out_name}...")
        ok = build_concatenated_prayer_video(c_dir, out_file)
        if ok:
            final_playlist_files.append(out_file)

    # Write unified playlist alternating prayers with on-screen text
    playlist_path = PROJECT_ROOT / "output/live_stream/live_video_playlist.txt"
    lines = []
    for _ in range(30):
        for f in final_playlist_files:
            clean_p = str(f.resolve()).replace("\\", "/")
            lines.append(f"file '{clean_p}'")

    playlist_path.write_text("\n".join(lines), encoding="utf-8")
    logger.info(f"Playlist devocional com orações na tela montada em: {playlist_path}")
    return playlist_path


if __name__ == "__main__":
    build_live_channel()
