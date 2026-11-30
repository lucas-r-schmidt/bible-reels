"""
scripts/generate_story_poc.py
-----------------------------
CLI para gerar a POC de história bíblica animada (Nível A - motion comic 2D)
ou reconstrução histórica ("Como era...") usando o pipeline `src/story/`.

Uso:
  .venv\\Scripts\\python.exe scripts/generate_story_poc.py --passage mc_4_35_41 --mode story
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from config.settings import OUTPUT_IMAGES
from src.story.script_writer import generate_story_script, get_curated_poc_script
from src.story.story_builder import build_story_video


def _probe_video(video_path: Path) -> dict:
    try:
        out = subprocess.check_output(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "stream=codec_type,codec_name,width,height:format=duration",
                "-of", "json",
                str(video_path),
            ],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=15,
        )
        return json.loads(out)
    except Exception as exc:
        return {"error": str(exc)}


def main() -> int:
    parser = argparse.ArgumentParser(description="Gera POC de história bíblica animada / local histórico.")
    parser.add_argument("--passage", default="mc_4_35_41", help="Passagem ou chave curada (ex.: mc_4_35_41)")
    parser.add_argument("--mode", choices=("story", "place"), default="story", help="story = desenho; place = Como era...")
    parser.add_argument(
        "--style",
        choices=("2d_storybook", "3d_animated", "historical_realistic"),
        default=None,
        help="Sobrescreve o estilo visual do roteiro (ex.: 3d_animated)",
    )
    parser.add_argument("--use-llm", action="store_true", help="Gera roteiro via Groq/Gemini em vez do roteiro curado")
    parser.add_argument(
        "--output-dir",
        default=str(ROOT_DIR / "output" / "stories" / "poc_mc_4_35_41"),
        help="Diretório de saída",
    )
    parser.add_argument("--no-network-images", action="store_true", help="Força placeholders locais sem chamar APIs")
    args = parser.parse_args()

    if args.use_llm:
        script = generate_story_script(reference=args.passage, mode=args.mode, allow_network=True)
    else:
        script = get_curated_poc_script(passage_key=args.passage, mode=args.mode)

    if args.style:
        script.style = args.style

    style_suffix = f"_{args.style}" if args.style else ""
    slug = f"{args.mode}_{args.passage}{style_suffix}".replace(",", "_").replace(" ", "_")
    res = build_story_video(
        script=script,
        output_dir=Path(args.output_dir),
        slug=slug,
        allow_network_images=not args.no_network_images,
        allow_placeholder_fallback=True,
        enable_particles=True,
    )

    probe = _probe_video(Path(res["video_path"]))
    print("=== POC HISTÓRIA ANIMADA CONCLUÍDA ===")
    print(f"Título:        {script.title} ({script.reference})")
    print(f"Modo:          {script.mode} | Estilo: {script.style}")
    print(f"Vídeo MP4:     {res['video_path']}")
    print(f"Contact Sheet: {res['contact_sheet_path']}")
    print(f"Metadata JSON: {res['metadata_path']}")
    print(f"Duração (s):   {res['duration_seconds']} ({len(script.scenes)} cenas)")
    print(f"Provedores:    {res['scene_providers']}")
    print(f"FFprobe:       {json.dumps(probe, ensure_ascii=False)}")
    if "local_placeholder" in res["scene_providers"]:
        print("[AVISO] Alguma cena usou fallback local_placeholder; verifique logs/permissões Cloudflare Workers AI.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
