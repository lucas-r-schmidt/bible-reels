"""Rebuilds broadcast with 100% clean sacred art (NO printed text on artwork).
Uses original high-res museum/sacred images and animated 3D biblical stories.
"""

import sys
import logging
import subprocess
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("build_clean_broadcast")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

FONT_PATH = "C:/Windows/Fonts/arialbd.ttf"
FONT_ESCAPED = "C\\:/Windows/Fonts/arialbd.ttf"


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


def render_clean_block(
    image_path: Path,
    audio_path: Path,
    out_916: Path,
    out_169: Path,
    top_text: str,
    bottom_text: str,
    zoom_in: bool = True
):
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
    logger.info(f"Renderizando 9:16 limpo: {out_916.name} ({duration:.1f}s)...")
    subprocess.run(cmd_916, check=True)

    # 2. Render 16:9 (Horizontal com blur nas laterais)
    filter_169 = (
        f"[0:v]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,boxblur=25:5[bg];"
        f"[0:v]scale=-1:1080:force_original_aspect_ratio=decrease[fg];"
        f"[bg][fg]overlay=(W-w)/2:(H-h)/2[merged];"
        f"[merged]zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={total_frames}:s=1920x1080:fps={fps}[zoomed];"
        f"[zoomed]drawtext=fontfile='{FONT_ESCAPED}':text='{top_clean}':fontcolor=white:fontsize=34:x=(w-text_w)/2:y=50:box=1:boxcolor=black@0.7:boxborderw=12,"
        f"drawtext=fontfile='{FONT_ESCAPED}':text='{btm_clean}':fontcolor=white:fontsize=30:x=(w-text_w)/2:y=1000:box=1:boxcolor=black@0.7:boxborderw=12,"
        f"format=yuv420p[outv]"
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
    logger.info(f"Renderizando 16:9 limpo: {out_169.name} ({duration:.1f}s)...")
    subprocess.run(cmd_169, check=True)


def build_clean_broadcast():
    base_916 = PROJECT_ROOT / "output/live_stream/broadcast_916"
    base_169 = PROJECT_ROOT / "output/live_stream/broadcast_169"
    base_916.mkdir(parents=True, exist_ok=True)
    base_169.mkdir(parents=True, exist_ok=True)

    # Clean episodes list (100% clean sacred art without burned carousel text)
    episodes = [
        # 1. Aparecida (Imagem de Arte Limpa da Basílica)
        (
            PROJECT_ROOT / "data/saints/images/10-12.jpg",
            PROJECT_ROOT / "output/carousels/carousel_0031_Nossa_Senhora_Aparecida/carousel_audio.mp3",
            "bloco_01_aparecida.mp4",
            "AO VIVO | Consagracao a Nossa Senhora Aparecida",
            "Deixe o nome da sua familia nos comentarios 🙏",
            True
        ),
        # 2. São Bento (Afresco Renascentista) + Canto Gregoriano
        (
            PROJECT_ROOT / "data/saints/images/s_o_bento.jpg",
            PROJECT_ROOT / "data/audio_copyrighted_backup/canto_gregoriano.mp3",
            "bloco_02_gregoriano.mp4",
            "AO VIVO | Meditacao e Paz - Canto Gregoriano & Sao Bento",
            "A Cruz Sagrada seja a minha Luz 🙏",
            False
        ),
        # 3. Nossa Senhora de Fátima (Imagem Sacra Limpa)
        (
            PROJECT_ROOT / "data/saints/images/nossa_senhora_de_fatima.jpg",
            PROJECT_ROOT / "output/carousels/carousel_0032_Nossa_Senhora_de_F_tima/carousel_audio.mp3",
            "bloco_03_fatima.mp4",
            "AO VIVO | Oracao de Fatima e Vocacoes",
            "Reze conosco pela paz no mundo 🙏",
            True
        ),
        # 4. São Judas Tadeu (Pintura a Óleo de Van Dyck) + J.S. Bach
        (
            PROJECT_ROOT / "data/saints/images/10-28.jpg",
            PROJECT_ROOT / "data/audio_copyrighted_backup/cordas_bach_air.mp3",
            "bloco_04_bach.mp4",
            "AO VIVO | Momento Devocional - Sao Judas Tadeu & J.S. Bach",
            "Sao Judas Tadeu, rogai por nos nas causas dificeis 🙏",
            False
        ),
        # 5. Frei Galvão (Escultura Limpa) + Frei Galvão Narração
        (
            PROJECT_ROOT / "data/saints/images/santo_ant_nio_de_sant_anna_galv_o.jpg",
            PROJECT_ROOT / "output/carousels/carousel_0042_Santo_Ant_nio_de_Sant_Anna_Gal/carousel_audio.mp3",
            "bloco_05_jesus_salmo.mp4",
            "AO VIVO | Santo Antonio de SantAnna Galvao",
            "Deixe seu pedido de cura e saude nos comentarios 🙏",
            True
        ),
    ]

    for img, audio, filename, top_t, btm_t, zin in episodes:
        out_916 = base_916 / filename
        out_169 = base_169 / filename
        render_clean_block(img, audio, out_916, out_169, top_t, btm_t, zoom_in=zin)

    # Recreate playlist files
    playlist_916 = PROJECT_ROOT / "output/live_stream/playlist_916.txt"
    playlist_169 = PROJECT_ROOT / "output/live_stream/playlist_169.txt"

    lines_916 = [f"file '{str((base_916 / ep[2]).resolve()).replace('\\', '/')}'" for ep in episodes]
    lines_169 = [f"file '{str((base_169 / ep[2]).resolve()).replace('\\', '/')}'" for ep in episodes]

    playlist_916.write_text("\n".join(lines_916), encoding="utf-8")
    playlist_169.write_text("\n".join(lines_169), encoding="utf-8")
    logger.info("Playlists 9:16 e 16:9 limpas criadas com sucesso!")


if __name__ == "__main__":
    build_clean_broadcast()
