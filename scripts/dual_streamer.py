"""Dual-format live streamer (16:9 Landscape and 9:16 Portrait) for YouTube / TikTok.
Transmits with strict CBR padding (NAL filler data) at 5500k to eliminate all low-bitrate warnings.
"""

import os
import sys
import argparse
import logging
import subprocess
from pathlib import Path
from dotenv import load_dotenv

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("dual_streamer")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")
sys.path.insert(0, str(PROJECT_ROOT))


def start_stream(format_type: str = "169", custom_key: str = "", rtmp_url: str = ""):
    rtmp_server = rtmp_url or os.getenv("YOUTUBE_RTMP_URL", "rtmp://a.rtmp.youtube.com/live2")
    
    # 1080p stream standard: 5500k video + 128k audio satisfies both vertical and horizontal
    target_bitrate = "5500k"
    buf_size = "11000k"

    if format_type == "916":
        stream_key = custom_key or os.getenv("YOUTUBE_STREAM_KEY_916", os.getenv("YOUTUBE_STREAM_KEY", ""))
        playlist_file = PROJECT_ROOT / "output/live_stream/playlist_916.txt"
        name = "Vertical (9:16 - Celular/Shorts Feed)"
    else:
        stream_key = custom_key or os.getenv("YOUTUBE_STREAM_KEY_169", os.getenv("YOUTUBE_STREAM_KEY", ""))
        playlist_file = PROJECT_ROOT / "output/live_stream/playlist_169.txt"
        name = "Horizontal (16:9 - Desktop/Smart TV)"

    if not stream_key:
        logger.error(f"Chave de transmissão não encontrada para formato {format_type} ({name}).")
        return False

    if not playlist_file.exists():
        logger.error(f"Playlist {playlist_file} não encontrada.")
        return False

    target_url = f"{rtmp_server.rstrip('/')}/{stream_key.strip()}"
    logger.info(f"Iniciando transmissão {name} para {rtmp_server} com CBR cravado em {target_bitrate}")

    # Both channels use ultrafast transcoding + NAL filler to guarantee exact 5500k CBR for YouTube
    cmd = [
        "ffmpeg",
        "-re",
        "-f", "concat",
        "-safe", "0",
        "-stream_loop", "-1",
        "-i", str(playlist_file),
        "-c:v", "libx264",
        "-preset", "ultrafast",
        "-tune", "zerolatency",
        "-b:v", target_bitrate,
        "-minrate", target_bitrate,
        "-maxrate", target_bitrate,
        "-bufsize", buf_size,
        "-x264-params", "nal-hrd=cbr:filler=1",
        "-pix_fmt", "yuv420p",
        "-g", "50",
        "-keyint_min", "50",
        "-c:a", "copy",
        "-f", "flv",
        target_url
    ]

    try:
        proc = subprocess.Popen(cmd)
        proc.wait()
    except KeyboardInterrupt:
        logger.info(f"Encerrando transmissão {name}...")
        proc.terminate()
        return True
    except Exception as e:
        logger.error(f"Erro na transmissão {name}: {e}")
        return False


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Dual Format Streamer")
    parser.add_argument("--format", choices=["169", "916"], default="169", help="169 or 916")
    parser.add_argument("--key", type=str, default="", help="Custom stream key")
    parser.add_argument("--url", type=str, default="", help="Custom RTMP URL")
    args = parser.parse_args()

    start_stream(format_type=args.format, custom_key=args.key, rtmp_url=args.url)
