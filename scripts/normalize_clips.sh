#!/usr/bin/env bash
set -e
cd /home/ubuntu/bible-reels/output/live_stream/segments
for f in clip_*.mp4; do
    echo "Padronizando audio de $f para Stereo 44.1kHz..."
    ffmpeg -y -v error -i "$f" -c:v copy -ac 2 -ar 44100 -c:a aac -b:a 128k "tmp_$f"
    mv "tmp_$f" "$f"
done
echo "Concluido com sucesso!"
ls -lh clip_*.mp4
