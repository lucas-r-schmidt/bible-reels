"""Build High-Retention Live Video Clips.
Pairs animated sacred artwork (gentle Ken Burns zoom/pan) with top and bottom live engagement banners
and alternates with spoken prayers.
"""

import sys
import logging
import subprocess
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("build_high_retention_live")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

FONT_PATH = str((PROJECT_ROOT / "data/fonts/Montserrat-Bold.ttf").resolve()).replace("\\", "/")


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


def render_live_block(
    image_path: Path,
    audio_path: Path,
    output_mp4: Path,
    top_title: str = "AO VIVO | Santuario de Oracao",
    bottom_cta: str = "Deixe seu pedido de oracao nos comentarios 🙏",
    zoom_in: bool = True
) -> bool:
    """Renders a single high-retention live block."""
    duration = get_audio_duration(audio_path)
    fps = 25
    total_frames = int(duration * fps)

    if zoom_in:
        zoom_expr = "min(zoom+0.0003,1.15)"
    else:
        zoom_expr = "max(1.15-on*0.0003,1.0)"

    # Escape single quotes and colons in drawtext parameters for FFmpeg
    top_escaped = top_title.replace("'", "").replace(":", " -")
    bottom_escaped = bottom_cta.replace("'", "").replace(":", " -")
    # Windows path for fontfile needs escaped colon (e.g. S\\:/Projects/...)
    font_escaped = FONT_PATH.replace(":", "\\:")

    vf_chain = (
        f"scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,"
        f"zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={total_frames}:s=1080x1920:fps={fps},"
        f"drawtext=fontfile='{font_escaped}':text='{top_escaped}':fontcolor=white:fontsize=36:x=(w-text_w)/2:y=90:box=1:boxcolor=black@0.65:boxborderw=14,"
        f"drawtext=fontfile='{font_escaped}':text='{bottom_escaped}':fontcolor=white:fontsize=32:x=(w-text_w)/2:y=1790:box=1:boxcolor=black@0.65:boxborderw=14,"
        f"format=yuv420p"
    )

    cmd = [
        "ffmpeg", "-y",
        "-loop", "1",
        "-i", str(image_path),
        "-i", str(audio_path),
        "-vf", vf_chain,
        "-t", str(duration),
        "-r", "25",
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-profile:v", "main",
        "-level", "4.1",
        "-b:v", "4500k",
        "-minrate", "4500k",
        "-maxrate", "4500k",
        "-bufsize", "9000k",
        "-pix_fmt", "yuv420p",
        "-g", "50",
        "-keyint_min", "50",
        "-c:a", "aac",
        "-ac", "2",
        "-ar", "44100",
        "-b:a", "128k",
        str(output_mp4)
    ]

    logger.info(f"Renderizando bloco animado de alta retenção: {output_mp4.name} ({duration:.1f}s)...")
    try:
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except subprocess.CalledProcessError as e:
        logger.error(f"Erro ao renderizar {output_mp4}: {e}")
        return False


def build_retention_broadcast():
    out_dir = PROJECT_ROOT / "output/live_stream/retention_blocks"
    out_dir.mkdir(parents=True, exist_ok=True)

    blocks = [
        # 1. Nossa Senhora Aparecida - Oração
        (
            PROJECT_ROOT / "output/carousels/carousel_0031_Nossa_Senhora_Aparecida/scenes/scene_01.png",
            PROJECT_ROOT / "output/carousels/carousel_0031_Nossa_Senhora_Aparecida/carousel_audio.mp3",
            "bloco_01_aparecida_oracao.mp4",
            "AO VIVO | Consagracao a Nossa Senhora Aparecida",
            "Escreva o nome da sua familia nos comentarios 🙏",
            True
        ),
        # 2. Canto Gregoriano - Meditação
        (
            PROJECT_ROOT / "output/carousels/carousel_0031_Nossa_Senhora_Aparecida/scenes/scene_02.png",
            PROJECT_ROOT / "data/audio_copyrighted_backup/canto_gregoriano.mp3",
            "bloco_02_gregoriano_paz.mp4",
            "AO VIVO | Momento de Meditacao e Paz Interior",
            "Deixe seu Amem e receba esta bencao 🙏",
            False
        ),
        # 3. Nossa Senhora de Fátima - Oração
        (
            PROJECT_ROOT / "output/carousels/carousel_0032_Nossa_Senhora_de_F_tima/scenes/scene_01.png",
            PROJECT_ROOT / "output/carousels/carousel_0032_Nossa_Senhora_de_F_tima/carousel_audio.mp3",
            "bloco_03_fatima_oracao.mp4",
            "AO VIVO | Oracao a Nossa Senhora de Fatima",
            "Comente suas intencoes e pedidos de cura 🙏",
            True
        ),
        # 4. Violoncelo de Bach - Recolhimento
        (
            PROJECT_ROOT / "output/carousels/carousel_0032_Nossa_Senhora_de_F_tima/scenes/scene_02.png",
            PROJECT_ROOT / "data/audio_copyrighted_backup/violoncelo_devocional_bach.mp3",
            "bloco_04_violoncelo_bach.mp4",
            "AO VIVO | Corrente de Fe e Tranquilidade",
            "Deus esta cuidando de tudo. Deixe seu pedido 🙏",
            False
        ),
        # 5. Frei Galvão - Oração
        (
            PROJECT_ROOT / "output/carousels/carousel_0042_Santo_Ant_nio_de_Sant_Anna_Gal/scenes/scene_01.png",
            PROJECT_ROOT / "output/carousels/carousel_0042_Santo_Ant_nio_de_Sant_Anna_Gal/carousel_audio.mp3",
            "bloco_05_frei_galvao.mp4",
            "AO VIVO | Oracao de Cura a Frei Galvao",
            "Peca a intercessao para quem precisa de saude 🙏",
            True
        ),
        # 6. Harpa Sagrada - Louvor
        (
            PROJECT_ROOT / "output/carousels/carousel_0042_Santo_Ant_nio_de_Sant_Anna_Gal/scenes/scene_02.png",
            PROJECT_ROOT / "data/audio_copyrighted_backup/harpa_flauta_sagrada.mp3",
            "bloco_06_harpa_sagrada.mp4",
            "AO VIVO | Momento de Graca e Esperanca",
            "Escreva 'Senhor, eu confio em Vos' nos comentarios 🙏",
            False
        ),
    ]

    rendered_files = []
    for img, aud, out_name, top, btm, z_in in blocks:
        out_f = out_dir / out_name
        ok = render_live_block(img, aud, out_f, top_title=top, bottom_cta=btm, zoom_in=z_in)
        if ok:
            rendered_files.append(out_f)

    # Build continuous playlist file
    playlist_path = PROJECT_ROOT / "output/live_stream/live_video_playlist.txt"
    lines = []
    for _ in range(25):
        for f in rendered_files:
            clean_p = str(f.resolve()).replace("\\", "/")
            lines.append(f"file '{clean_p}'")

    playlist_path.write_text("\n".join(lines), encoding="utf-8")
    logger.info(f"Playlist de alta retenção montada com sucesso em: {playlist_path}")
    return playlist_path


if __name__ == "__main__":
    build_retention_broadcast()
