"""Live Streamer module with rotating playlist of devotional music, prayers, and sacred artwork.
Streams continuously to YouTube / TikTok RTMP.
"""

import os
import sys
import time
import random
import logging
import subprocess
from pathlib import Path
from dotenv import load_dotenv

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("live_streamer")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")
sys.path.insert(0, str(PROJECT_ROOT))


def build_playlist_file(output_txt: Path, repeat_count: int = 10) -> bool:
    """Builds an FFmpeg concat playlist alternating between sacred music and narrated prayers."""
    music_dir = PROJECT_ROOT / "data/audio_copyrighted_backup"
    music_tracks = list(music_dir.glob("*.mp3"))

    prayer_tracks = list((PROJECT_ROOT / "output/carousels").glob("*/carousel_audio.mp3"))

    if not music_tracks and not prayer_tracks:
        logger.error("Nenhuma faixa de áudio encontrada para montar playlist.")
        return False

    lines = []
    # Interleave: 2 instrumental/sacred songs -> 1 prayer -> repeat
    for _ in range(repeat_count):
        shuffled_music = list(music_tracks)
        random.shuffle(shuffled_music)
        shuffled_prayers = list(prayer_tracks)
        random.shuffle(shuffled_prayers)

        p_idx = 0
        for i, track in enumerate(shuffled_music):
            # Format path for ffmpeg concat (escape backslashes)
            clean_track = str(track.resolve()).replace("\\", "/")
            lines.append(f"file '{clean_track}'")

            # Every 2 songs, insert a prayer if available
            if (i + 1) % 2 == 0 and shuffled_prayers:
                prayer = shuffled_prayers[p_idx % len(shuffled_prayers)]
                clean_prayer = str(prayer.resolve()).replace("\\", "/")
                lines.append(f"file '{clean_prayer}'")
                p_idx += 1

    output_txt.write_text("\n".join(lines), encoding="utf-8")
    logger.info(f"Playlist de áudio gerada com {len(lines)} faixas em: {output_txt}")
    return True


def build_image_slideshow_file(output_txt: Path, duration_per_image: int = 45, repeat_count: int = 15) -> bool:
    """Builds an FFmpeg concat playlist for clean sacred scenes slideshow."""
    scene_images = list((PROJECT_ROOT / "output/carousels").glob("*/scenes/scene_*.png"))

    if not scene_images:
        # Fallback to single Aparecida scene
        fallback = PROJECT_ROOT / "output/carousels/carousel_0031_Nossa_Senhora_Aparecida/scenes/scene_01.png"
        scene_images = [fallback]

    # Filter unique files and shuffle
    unique_scenes = list(set(scene_images))
    random.shuffle(unique_scenes)

    lines = []
    for _ in range(repeat_count):
        for img in unique_scenes:
            clean_img = str(img.resolve()).replace("\\", "/")
            lines.append(f"file '{clean_img}'")
            lines.append(f"duration {duration_per_image}")
    
    # Last file entry without duration as required by FFmpeg concat demuxer
    if unique_scenes:
        clean_last = str(unique_scenes[0].resolve()).replace("\\", "/")
        lines.append(f"file '{clean_last}'")

    output_txt.write_text("\n".join(lines), encoding="utf-8")
    logger.info(f"Slideshow de imagens gerado com {len(unique_scenes)} cenas sagradas em: {output_txt}")
    return True


def start_live_stream(
    rtmp_url: str = None,
    stream_key: str = None,
):
    """Starts continuous RTMP stream with alternating audio playlist and rotating sacred art."""
    rtmp_server = rtmp_url or os.getenv("YOUTUBE_RTMP_URL", "rtmp://a.rtmp.youtube.com/live2")
    key = stream_key or os.getenv("YOUTUBE_STREAM_KEY", "")

    if not key:
        logger.error("Chave de transmissão (YOUTUBE_STREAM_KEY) não informada.")
        return False

    full_target = f"{rtmp_server.rstrip('/')}/{key.strip()}"

    # Build dynamic concat playlists in temp dir
    cache_dir = PROJECT_ROOT / "output/live_stream"
    cache_dir.mkdir(parents=True, exist_ok=True)

    audio_playlist = cache_dir / "audio_playlist.txt"
    image_playlist = cache_dir / "image_playlist.txt"

    build_playlist_file(audio_playlist)
    build_image_slideshow_file(image_playlist, duration_per_image=40)

    logger.info(f"Iniciando transmissão contínua para RTMP: {rtmp_server} (Stream Key configurada)")

    # Load synced animated video segments playlist
    live_video_playlist = cache_dir / "live_video_playlist.txt"
    if not live_video_playlist.exists() or live_video_playlist.stat().st_size == 0:
        logger.info("Playlist de vídeo animado não encontrada. Gerando agora...")
        from scripts.build_live_segments import build_all_live_segments
        live_video_playlist = build_all_live_segments()

    # Stream using FFmpeg with strict Constant Bitrate (CBR) padding
    # Forces 4500k bitrate so YouTube never drops warning on static text scenes
    cmd = [
        "ffmpeg",
        "-re",
        "-f", "concat",
        "-safe", "0",
        "-stream_loop", "-1",
        "-i", str(live_video_playlist),
        "-c:v", "libx264",
        "-preset", "ultrafast",
        "-b:v", "4500k",
        "-minrate", "4500k",
        "-maxrate", "4500k",
        "-bufsize", "9000k",
        "-pix_fmt", "yuv420p",
        "-g", "50",
        "-keyint_min", "50",
        "-c:a", "copy",
        "-f", "flv",
        full_target
    ]

    logger.info("Executando loop de transmissão ao vivo... (Ctrl+C para encerrar)")
    try:
        proc = subprocess.Popen(cmd)
        proc.wait()
    except KeyboardInterrupt:
        logger.info("Encerrando transmissão...")
        proc.terminate()
        return True
    except Exception as e:
        logger.error(f"Erro na transmissão: {e}")
        return False


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="YouTube/TikTok Live Streamer")
    parser.add_argument("--key", type=str, default="", help="Stream Key")
    parser.add_argument("--url", type=str, default="rtmp://a.rtmp.youtube.com/live2", help="RTMP Server URL")
    args = parser.parse_args()

    start_live_stream(rtmp_url=args.url, stream_key=args.key)
