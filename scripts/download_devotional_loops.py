"""Download free CC0 / royalty-free devotional video loops (candles, sanctuary light).
Source: Wikimedia Commons / open public domain church candle & altar video loops.
"""

import sys
import ssl
import logging
import urllib.request
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("download_video_loops")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

ASSETS_DIR = PROJECT_ROOT / "data/assets/video_loops"
ASSETS_DIR.mkdir(parents=True, exist_ok=True)

# SSL context with relaxed verification for external CDN media downloads
SSL_CTX = ssl.create_default_context()
SSL_CTX.check_hostname = False
SSL_CTX.verify_mode = ssl.CERT_NONE


def download_video(url: str, output_path: Path):
    if output_path.exists() and output_path.stat().st_size > 500000:
        logger.info(f"Loop de vídeo já existe: {output_path.name}")
        return True

    logger.info(f"Baixando vídeo de alta qualidade: {output_path.name}...")
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, context=SSL_CTX, timeout=30) as resp, open(output_path, "wb") as out:
            out.write(resp.read())
        logger.info(f"Download concluído: {output_path.name} ({output_path.stat().st_size // 1024} KB)")
        return True
    except Exception as e:
        logger.error(f"Erro ao baixar {url}: {e}")
        return False


def main():
    # Public domain / CC0 high quality candle and church atmosphere loops from Wikimedia Commons
    loops = [
        # Candle in church / cathedral lighting loop
        (
            "https://upload.wikimedia.org/wikipedia/commons/transcoded/f/fd/Candle_in_the_dark.webm/Candle_in_the_dark.webm.720p.vp9.webm",
            ASSETS_DIR / "candle_single_dark.webm"
        ),
        # Church candles burning loop
        (
            "https://upload.wikimedia.org/wikipedia/commons/transcoded/1/1d/Church_candles.webm/Church_candles.webm.720p.vp9.webm",
            ASSETS_DIR / "church_candles.webm"
        ),
        # Burning candle flame close-up
        (
            "https://upload.wikimedia.org/wikipedia/commons/transcoded/a/a2/Candle_flame.webm/Candle_flame.webm.720p.vp9.webm",
            ASSETS_DIR / "candle_flame.webm"
        )
    ]

    for url, out_path in loops:
        download_video(url, out_path)


if __name__ == "__main__":
    main()
