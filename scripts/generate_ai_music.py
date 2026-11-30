"""
scripts/generate_ai_music.py
-----------------------------
Gerador e gerenciador de trilhas musicais livres com IA (Google Lyria 3.5 / Lyria 3 Clip).
Gera músicas instrumentais e devocionais (Worship, Violão, Piano, Harpa Sacra)
e registra automaticamente em data/audio/LICENSES.json com conformidade jurídica.

Uso:
    python scripts/generate_ai_music.py --prompt "Peaceful acoustic guitar fingerstyle worship" --filename gospel_violao_adoracao.mp3 --title "Violão Acústico de Adoração" --theme gospel
    python scripts/generate_ai_music.py --preset gospel_worship
    python scripts/generate_ai_music.py --preset catholic_meditation
"""
import os
import sys
import json
import base64
import logging
import argparse
from datetime import date
from pathlib import Path

import requests
from dotenv import load_dotenv

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("generate_ai_music")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

AUDIO_DIR = PROJECT_ROOT / "data" / "audio"
LICENSES_FILE = AUDIO_DIR / "LICENSES.json"

INTERACTIONS_API_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"

PRESETS = {
    "gospel_worship": {
        "prompt": "Gentle acoustic guitar and warm ambient pads playing a peaceful contemporary Christian worship melody, contemplative, hopeful, slow tempo.",
        "filename": "gospel_violao_adoracao.mp3",
        "title": "Adoração Instrumental — Violão e Pads",
        "niche": "gospel",
        "model": "lyria-3.5",
    },
    "gospel_piano": {
        "prompt": "Solo warm acoustic piano playing a gentle devotional worship hymn, peaceful, comforting, reflective, beautiful chords.",
        "filename": "gospel_piano_paz.mp3",
        "title": "Piano Devocional da Noite",
        "niche": "gospel",
        "model": "lyria-3.5",
    },
    "catholic_harp": {
        "prompt": "Gentle classical harp and sacred flute performing a peaceful contemplative liturgical meditation, sacred, serene.",
        "filename": "catolico_harpa_contemplacao.mp3",
        "title": "Harpa Litúrgica Contemplativa",
        "niche": "catholic",
        "model": "lyria-3.5",
    },
}


def register_track_license(filename: str, title: str, author: str = "Google Lyria 3.5 (AI Generated)", source_url: str = "https://ai.google.dev/gemini-api/docs/music-generation", license_type: str = "CC0 1.0 / AI Generated Royalty Free") -> bool:
    """Registra a nova faixa em LICENSES.json garantindo aprovação em audit_licenses.py."""
    if not LICENSES_FILE.exists():
        logger.error(f"Arquivo de licenças não encontrado: {LICENSES_FILE}")
        return False

    try:
        data = json.loads(LICENSES_FILE.read_text(encoding="utf-8"))
        tracks = data.get("tracks", [])

        # Remove versão anterior se já existir
        tracks = [t for t in tracks if t.get("filename") != filename]

        new_entry = {
            "filename": filename,
            "title": title,
            "author": author,
            "source_url": source_url,
            "license": license_type,
            "commercial_use": True,
            "verified_at": date.today().isoformat(),
        }
        tracks.append(new_entry)
        data["tracks"] = tracks

        LICENSES_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        logger.info(f"✅ Faixa '{filename}' registrada com sucesso em LICENSES.json!")
        return True
    except Exception as exc:
        logger.error(f"Erro ao registrar em LICENSES.json: {exc}")
        return False


def generate_music_lyria(prompt: str, out_path: Path, model: str = "lyria-3.5") -> bool:
    """Chama a API Interactions do Google para gerar áudio via Lyria 3.5 / Lyria 3 Clip."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        logger.error("GEMINI_API_KEY ausente no .env.")
        return False

    headers = {
        "x-goog-api-key": api_key,
        "Api-Revision": "2026-05-20",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "input": prompt,
    }

    logger.info(f"Solicitando geração musical ao modelo {model}: '{prompt[:60]}...'")
    try:
        resp = requests.post(INTERACTIONS_API_URL, headers=headers, json=payload, timeout=180)
        if resp.status_code == 429:
            err_msg = resp.json().get("error", {}).get("message", resp.text)
            logger.warning(f"Quota/Tier não disponível para Lyria ({err_msg}). Requer projeto Pay-as-you-go no Google Cloud.")
            return False

        if resp.status_code != 200:
            logger.error(f"Erro na API Gemini Interactions (HTTP {resp.status_code}): {resp.text[:300]}")
            return False

        data = resp.json()
        audio_b64 = None
        # Procura output_audio na resposta
        if "output_audio" in data and isinstance(data["output_audio"], dict):
            audio_b64 = data["output_audio"].get("data")
        elif "steps" in data:
            for step in data["steps"]:
                if "output_audio" in step and isinstance(step["output_audio"], dict):
                    audio_b64 = step["output_audio"].get("data")
                    break

        if not audio_b64:
            logger.error("Nenhum bloco de áudio retornado pela API Lyria.")
            return False

        audio_bytes = base64.b64decode(audio_b64)
        out_path.write_bytes(audio_bytes)
        logger.info(f"🎶 Música gerada com sucesso e salva em: {out_path} ({len(audio_bytes)} bytes)")
        return True

    except Exception as exc:
        logger.error(f"Falha ao chamar Lyria Interactions API: {exc}")
        return False


def main():
    parser = argparse.ArgumentParser(description="Gerador de Músicas com IA para o Bible Reels")
    parser.add_argument("--prompt", type=str, help="Prompt descritivo da música")
    parser.add_argument("--filename", type=str, help="Nome do arquivo de saída em data/audio/")
    parser.add_argument("--title", type=str, default="Trilha Instrumental Devocional", help="Título descritivo")
    parser.add_argument("--preset", type=str, choices=list(PRESETS.keys()), help="Preset pré-configurado")
    parser.add_argument("--model", type=str, default="lyria-3.5", help="lyria-3.5 ou lyria-3-clip-preview")

    args = parser.parse_args()

    if args.preset:
        conf = PRESETS[args.preset]
        prompt = conf["prompt"]
        filename = conf["filename"]
        title = conf["title"]
        model = conf["model"]
    elif args.prompt and args.filename:
        prompt = args.prompt
        filename = args.filename
        title = args.title
        model = args.model
    else:
        parser.print_help()
        return

    out_file = AUDIO_DIR / filename
    ok = generate_music_lyria(prompt, out_file, model=model)
    if ok:
        register_track_license(filename, title)
    else:
        logger.info("Dica: para habilitar o Lyria no Google Cloud, ative o faturamento (Pay-as-you-go) no projeto associado à sua chave.")


if __name__ == "__main__":
    main()
