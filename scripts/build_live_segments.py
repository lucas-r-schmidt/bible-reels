"""Dynamic Live Video Segments Generator.
Builds Ken Burns animated video segments paired exactly with devotional audio tracks.
"""

import sys
import json
import logging
import subprocess
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("live_segments")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))


def get_audio_duration(audio_path: Path) -> float:
    """Returns duration in seconds using ffprobe."""
    cmd = [
        "ffprobe",
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(audio_path),
    ]
    try:
        res = subprocess.check_output(cmd, text=True).strip()
        return float(res)
    except Exception as e:
        logger.warning(f"Erro ao obter duracao de {audio_path}: {e}")
        return 60.0


def render_animated_segment(
    image_path: Path,
    audio_path: Path,
    output_mp4: Path,
    zoom_in: bool = True,
    overlay_text: str = ""
) -> bool:
    """Renders a single video clip with Ken Burns motion and exact audio sync."""
    if output_mp4.exists() and output_mp4.stat().st_size > 100000:
        logger.info(f"Segmento ja existe, reaproveitando: {output_mp4.name}")
        return True

    duration = get_audio_duration(audio_path)
    fps = 25
    total_frames = int(duration * fps)

    # Ken Burns filter: gentle zoom in or zoom out
    if zoom_in:
        zoom_expr = "min(zoom+0.0003,1.18)"
    else:
        zoom_expr = "max(1.18-on*0.0003,1.0)"

    vf_chain = (
        f"scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,"
        f"zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={total_frames}:s=1080x1920:fps={fps},"
        f"format=yuv420p"
    )

    cmd = [
        "ffmpeg",
        "-y",
        "-loop", "1",
        "-i", str(image_path),
        "-i", str(audio_path),
        "-vf", vf_chain,
        "-t", str(duration),
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-profile:v", "main",
        "-level", "4.1",
        "-b:v", "4800k",
        "-maxrate", "5500k",
        "-bufsize", "10000k",
        "-pix_fmt", "yuv420p",
        "-g", "50",
        "-keyint_min", "50",
        "-sc_threshold", "0",
        "-c:a", "aac",
        "-b:a", "128k",
        "-ar", "44100",
        "-shortest",
        str(output_mp4),
    ]

    logger.info(f"Renderizando clipe devocional: {output_mp4.name} ({duration:.1f}s)...")
    try:
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except subprocess.CalledProcessError as e:
        logger.error(f"Erro ao renderizar segmento {output_mp4}: {e}")
        return False


def build_all_live_segments():
    """Generates animated clips matching devotional prayers and sacred songs."""
    segments_dir = PROJECT_ROOT / "output/live_stream/segments"
    segments_dir.mkdir(parents=True, exist_ok=True)

    # Pairs mapping: (Image, Audio, Title)
    pairs = [
        # 1. Nossa Senhora Aparecida
        (
            PROJECT_ROOT / "output/carousels/carousel_0031_Nossa_Senhora_Aparecida/scenes/scene_01.png",
            PROJECT_ROOT / "output/carousels/carousel_0031_Nossa_Senhora_Aparecida/carousel_audio.mp3",
            "Consagracao a Nossa Senhora Aparecida",
            True
        ),
        # 2. Canto Gregoriano com Vela/Aparecida
        (
            PROJECT_ROOT / "output/carousels/carousel_0031_Nossa_Senhora_Aparecida/scenes/scene_02.png",
            PROJECT_ROOT / "data/audio_copyrighted_backup/canto_gregoriano.mp3",
            "Cantos Gregorianos de Meditacao",
            False
        ),
        # 3. Nossa Senhora de Fatima
        (
            PROJECT_ROOT / "output/carousels/carousel_0032_Nossa_Senhora_de_F_tima/scenes/scene_01.png",
            PROJECT_ROOT / "output/carousels/carousel_0032_Nossa_Senhora_de_F_tima/carousel_audio.mp3",
            "Oracao a Nossa Senhora de Fatima",
            True
        ),
        # 4. Violoncelo de Bach
        (
            PROJECT_ROOT / "output/carousels/carousel_0032_Nossa_Senhora_de_F_tima/scenes/scene_02.png",
            PROJECT_ROOT / "data/audio_copyrighted_backup/violoncelo_devocional_bach.mp3",
            "Paz Interior e Recolhimento",
            False
        ),
        # 5. Santo Antonio de Sant'Anna Galvao
        (
            PROJECT_ROOT / "output/carousels/carousel_0042_Santo_Ant_nio_de_Sant_Anna_Gal/scenes/scene_01.png",
            PROJECT_ROOT / "output/carousels/carousel_0042_Santo_Ant_nio_de_Sant_Anna_Gal/carousel_audio.mp3",
            "Oracao a Frei Galvao",
            True
        ),
        # 6. Harpa e Flauta Sagrada
        (
            PROJECT_ROOT / "output/carousels/carousel_0042_Santo_Ant_nio_de_Sant_Anna_Gal/scenes/scene_02.png",
            PROJECT_ROOT / "data/audio_copyrighted_backup/harpa_flauta_sagrada.mp3",
            "Harmonia Divina",
            False
        ),
        # 7. Santa Catarina de Alexandria
        (
            PROJECT_ROOT / "output/carousels/carousel_0046_Santa_Catarina_de_Alexandria/scenes/scene_01.png",
            PROJECT_ROOT / "output/carousels/carousel_0046_Santa_Catarina_de_Alexandria/carousel_audio.mp3",
            "Oracao a Santa Catarina de Alexandria",
            True
        ),
        # 8. Pachelbel Canon em D
        (
            PROJECT_ROOT / "output/carousels/carousel_0046_Santa_Catarina_de_Alexandria/scenes/scene_02.png",
            PROJECT_ROOT / "data/audio_copyrighted_backup/orquestral_canon_pachelbel.mp3",
            "Louvor Solene",
            False
        ),
    ]

    segment_files = []
    for idx, (img, aud, title, zoom) in enumerate(pairs, 1):
        if not img.exists() or not aud.exists():
            continue
        out_clip = segments_dir / f"clip_{idx:02d}.mp4"
        ok = render_animated_segment(img, aud, out_clip, zoom_in=zoom, overlay_text=title)
        if ok:
            segment_files.append(out_clip)

    # Write video playlist file for continuous streaming
    playlist_txt = segments_dir.parent / "live_video_playlist.txt"
    lines = []
    for _ in range(20):  # Repeat cycle
        for clip in segment_files:
            clean_path = str(clip.resolve()).replace("\\", "/")
            lines.append(f"file '{clean_path}'")

    playlist_txt.write_text("\n".join(lines), encoding="utf-8")
    logger.info(f"Playlist de vídeo contínuo montada com {len(segment_files)} blocos animados: {playlist_txt}")
    return playlist_txt


if __name__ == "__main__":
    build_all_live_segments()
