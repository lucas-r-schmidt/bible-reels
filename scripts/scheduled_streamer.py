"""
scripts/scheduled_streamer.py
-----------------------------
Transmissor 24/7 de alta estabilidade para YouTube Live (16:9 e 9:16).
Usa arquitetura de Pipe Contínuo (Feeder MPEG-TS -> Receiver RTMP):
- Conexão RTMP com o YouTube permanece aberta ininterruptamente (sem quedas de stream).
- Injeta automaticamente os 5 Horários Canônicos (06:00, 12:00, 15:00, 18:00, 21:00).
- Usa -c:v copy e -c:a copy em ambos os processos, garantindo consumo de CPU < 1%.
"""

import os
import sys
import time
import signal
import argparse
import logging
import datetime
import subprocess
from pathlib import Path
from dotenv import load_dotenv

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("scheduled_streamer")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")
sys.path.insert(0, str(PROJECT_ROOT))

CANONICAL_HOURS_MAP = {
    6: "hour_06",
    12: "hour_12",
    15: "hour_15",
    18: "hour_18",
    21: "hour_21",
}

GOSPEL_HOURS_MAP = {
    6: "hour_06",
    12: "hour_12",
    21: "hour_21",
}


def load_playlist_items(format_type: str, niche: str = "catholic") -> list[Path]:
    fmt_dir = "169" if format_type == "169" else "916"
    subfolder = "live_stream_gospel" if niche == "gospel" else "live_stream"
    playlist_path = PROJECT_ROOT / "output" / subfolder / f"playlist_{fmt_dir}.txt"
    items: list[Path] = []
    if playlist_path.exists():
        for line in playlist_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("file "):
                raw_path = line.replace("file ", "").strip("'\"")
                p = Path(raw_path)
                if p.exists() and p.stat().st_size > 50000:
                    items.append(p)
    if not items:
        broadcast_dir = PROJECT_ROOT / "output" / subfolder / f"broadcast_{fmt_dir}"
        items = sorted([p for p in broadcast_dir.glob("*.mp4") if p.stat().st_size > 50000])
    return items


def run_stream_loop(format_type: str = "169", custom_key: str = "", rtmp_url: str = "", niche: str = "catholic"):
    rtmp_server = rtmp_url or os.getenv("YOUTUBE_RTMP_URL", "rtmp://a.rtmp.youtube.com/live2")
    fmt_dir = "169" if format_type == "169" else "916"
    subfolder = "live_stream_gospel" if niche == "gospel" else "live_stream"
    hours_map = GOSPEL_HOURS_MAP if niche == "gospel" else CANONICAL_HOURS_MAP

    if niche == "gospel":
        if format_type == "916":
            stream_key = custom_key or os.getenv("YOUTUBE_GOSPEL_STREAM_KEY_916", os.getenv("YOUTUBE_GOSPEL_STREAM_KEY", ""))
            name = "Gospel Vertical (9:16 - Mobile/Shorts)"
        else:
            stream_key = custom_key or os.getenv("YOUTUBE_GOSPEL_STREAM_KEY_169", os.getenv("YOUTUBE_GOSPEL_STREAM_KEY", ""))
            name = "Gospel Horizontal (16:9 - Desktop/TV)"
    else:
        if format_type == "916":
            stream_key = custom_key or os.getenv("YOUTUBE_STREAM_KEY_916", os.getenv("YOUTUBE_STREAM_KEY", ""))
            name = "Católico Vertical (9:16 - Mobile/Shorts)"
        else:
            stream_key = custom_key or os.getenv("YOUTUBE_STREAM_KEY_169", os.getenv("YOUTUBE_STREAM_KEY", ""))
            name = "Católico Horizontal (16:9 - Desktop/TV)"

    if not stream_key:
        logger.error(f"Chave de transmissão não configurada para {name}.")
        return False

    target_url = f"{rtmp_server.rstrip('/')}/{stream_key.strip()}"
    canonical_base = PROJECT_ROOT / "output" / subfolder / "canonical_hours" / fmt_dir
    logger.info(f"Iniciando Transmissor Contínuo para {name} [{niche.upper()}] -> {rtmp_server}")

    played_canonical: dict[tuple[datetime.date, int], bool] = {}
    playlist_index = 0

    while True:
        playlist_items = load_playlist_items(format_type, niche=niche)
        if not playlist_items:
            logger.error(f"Nenhum bloco de vídeo encontrado para {name}. Aguardando 10s...")
            time.sleep(10)
            continue

        master_cmd = [
            "ffmpeg", "-y",
            "-re",
            "-f", "mpegts",
            "-i", "pipe:0",
            "-c:v", "copy",
            "-c:a", "copy",
            "-f", "flv",
            target_url
        ]

        logger.info(f"🚀 Conectando receptor RTMP ao YouTube para {name}...")
        try:
            master_proc = subprocess.Popen(master_cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except Exception as exc:
            logger.error(f"Falha ao iniciar processo RTMP: {exc}. Retentando em 5s...")
            time.sleep(5)
            continue

        current_feeder: subprocess.Popen | None = None

        def _cleanup(signum, frame):
            logger.info(f"Encerrando streamer {name} com segurança...")
            if current_feeder and current_feeder.poll() is None:
                current_feeder.terminate()
            if master_proc and master_proc.poll() is None:
                master_proc.terminate()
            sys.exit(0)

        signal.signal(signal.SIGINT, _cleanup)
        signal.signal(signal.SIGTERM, _cleanup)

        while master_proc.poll() is None:
            now = datetime.datetime.now()
            video_to_play: Path | None = None

            # 1. Verifica se deve injetar Horário Canônico
            if now.hour in CANONICAL_HOURS_MAP:
                slot_key = (now.date(), now.hour)
                if not played_canonical.get(slot_key):
                    slot_name = CANONICAL_HOURS_MAP[now.hour]
                    candidate = canonical_base / f"{slot_name}.mp4"
                    if candidate.exists() and candidate.stat().st_size > 500000:
                        video_to_play = candidate
                        played_canonical[slot_key] = True
                        logger.info(f"🔔 [HORÁRIO CANÔNICO] Injetando {slot_name}.mp4 das {now.hour:02d}:00 para {name}!")

            # 2. Caso contrário, pega o próximo da rotação atemporal
            if not video_to_play:
                video_to_play = playlist_items[playlist_index % len(playlist_items)]
                playlist_index += 1

            logger.info(f"▶️ [{name}] Transmitindo bloco: {video_to_play.name}")
            feeder_cmd = [
                "ffmpeg", "-y",
                "-i", str(video_to_play),
                "-c:v", "copy",
                "-c:a", "copy",
                "-f", "mpegts",
                "-"
            ]

            try:
                current_feeder = subprocess.Popen(
                    feeder_cmd,
                    stdout=master_proc.stdin,
                    stderr=subprocess.DEVNULL
                )
                current_feeder.wait()
            except BrokenPipeError:
                logger.warning(f"Pipe quebrado no feeder para {name} (RTMP desconectou).")
                break
            except Exception as exc:
                logger.error(f"Erro no feeder {name}: {exc}")
                break

        logger.warning(f"Receptor RTMP para {name} desconectou. Reconectando em 3s...")
        time.sleep(3)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Zero CPU Continuous Streamer")
    parser.add_argument("--format", choices=["169", "916"], default="169", help="169 or 916")
    parser.add_argument("--niche", choices=["catholic", "gospel"], default="catholic", help="Nicho: catholic ou gospel")
    parser.add_argument("--key", type=str, default="", help="Stream key")
    parser.add_argument("--url", type=str, default="", help="RTMP url")
    args = parser.parse_args()

    run_stream_loop(format_type=args.format, custom_key=args.key, rtmp_url=args.url, niche=args.niche)
