"""config/settings.py — Loader de configuracao centralizado."""
import os
from pathlib import Path
from dotenv import load_dotenv

ROOT_DIR: Path = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL: str = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
BIBLE_API_URL: str = os.getenv("BIBLE_API_URL", "https://api.getbible.net/v2")
BIBLE_API_KEY: str = os.getenv("BIBLE_API_KEY", "")
BIBLE_TRANSLATION: str = os.getenv("BIBLE_TRANSLATION", "livre")
LITURGY_TEXT_COPY: bool = os.getenv("LITURGY_TEXT_COPY", "false").lower() in ("true", "1", "yes")
LITURGY_OFFICIAL_URL: str = os.getenv("LITURGY_OFFICIAL_URL", "https://liturgiadiaria.edicoescnbb.com.br")
CONTENT_LANGUAGE: str = os.getenv("CONTENT_LANGUAGE", "pt-BR")
POSTS_PER_RUN: int = int(os.getenv("POSTS_PER_RUN", "5"))
DB_PATH: Path = ROOT_DIR / os.getenv("DB_PATH", "data/db/bible_reels.db")
OUTPUT_IMAGES: Path = ROOT_DIR / os.getenv("OUTPUT_IMAGES_PATH", "output/images")
OUTPUT_VIDEOS: Path = ROOT_DIR / os.getenv("OUTPUT_VIDEOS_PATH", "output/videos")
OUTPUT_QUEUE: Path = ROOT_DIR / os.getenv("OUTPUT_QUEUE_PATH", "output/queue")
FONTS_PATH: Path = ROOT_DIR / os.getenv("FONTS_PATH", "data/fonts")
AUDIO_PATH: Path = ROOT_DIR / os.getenv("AUDIO_PATH", "data/audio")
CANVAS_WIDTH: int = int(os.getenv("CANVAS_WIDTH", "1080"))
CANVAS_HEIGHT: int = int(os.getenv("CANVAS_HEIGHT", "1920"))
VIDEO_DURATION: int = int(os.getenv("VIDEO_DURATION", "15"))
VIDEO_DURATION_VERSE: int = int(os.getenv("VIDEO_DURATION_VERSE", "14"))
VIDEO_DURATION_SAINT: int = int(os.getenv("VIDEO_DURATION_SAINT", "68"))
ENABLE_AUDIO_CTA: bool = os.getenv("ENABLE_AUDIO_CTA", "true").lower() in ("true", "1", "yes")
CTA_VERSE_TEXT: str = os.getenv(
    "CTA_VERSE_TEXT",
    "Qual palavra mais falou ao seu coração hoje? Comente abaixo, compartilhe com quem você ama e siga o perfil para a bênção diária."
)
CTA_SAINT_TEXT: str = os.getenv(
    "CTA_SAINT_TEXT",
    "Peça a intercessão deste Santo escrevendo sua intenção nos comentários, e siga nosso perfil para conhecer o Santo de cada dia."
)
INSTAGRAM_ACCESS_TOKEN: str = os.getenv("INSTAGRAM_ACCESS_TOKEN", "")
INSTAGRAM_ACCOUNT_ID: str = os.getenv("INSTAGRAM_ACCOUNT_ID", "")
INSTAGRAM_USERNAME: str = os.getenv("INSTAGRAM_USERNAME", "")
INSTAGRAM_PASSWORD: str = os.getenv("INSTAGRAM_PASSWORD", "")
INSTAGRAM_SESSIONID: str = os.getenv("INSTAGRAM_SESSIONID", "")
TIKTOK_SESSION_ID: str = os.getenv("TIKTOK_SESSION_ID", "").strip()
TIKTOK_ACCESS_TOKEN: str = os.getenv("TIKTOK_ACCESS_TOKEN", "")
TIKTOK_CLIENT_KEY: str = os.getenv("TIKTOK_CLIENT_KEY", "")
KWAI_ACCESS_TOKEN: str = os.getenv("KWAI_ACCESS_TOKEN", "")
WEBHOOK_URL: str = os.getenv("WEBHOOK_URL", "")
WEBHOOK_SECRET: str = os.getenv("WEBHOOK_SECRET", "")
PUBLIC_BASE_URL: str = os.getenv("PUBLIC_BASE_URL", "")
CLOUDINARY_URL: str = os.getenv("CLOUDINARY_URL", "")
POSTPROXY_API_KEY: str = os.getenv("POSTPROXY_API_KEY", "")
POSTPROXY_BASE_URL: str = os.getenv("POSTPROXY_BASE_URL", "https://api.postproxy.dev/api")
POSTPROXY_PROFILE_IDS: list[str] = [p.strip() for p in os.getenv("POSTPROXY_PROFILE_IDS", "").split(",") if p.strip()]
DEFAULT_PUBLISHER: str = os.getenv("DEFAULT_PUBLISHER", "webhook")
LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
LOG_FILE: Path = ROOT_DIR / os.getenv("LOG_FILE", "logs/bible_reels.log")

BUFFER_GATEWAY_URL: str = os.getenv('BUFFER_GATEWAY_URL', 'http://localhost:8090').rstrip('/')
BUFFER_GATEWAY_API_KEY: str = os.getenv('BUFFER_GATEWAY_API_KEY', 'gateway_secret_token_123')
BUFFER_GATEWAY_PROFILE: str = os.getenv('BUFFER_GATEWAY_PROFILE', 'bible-reels')
BUFFER_GATEWAY_PROFILE_GOSPEL: str = os.getenv('BUFFER_GATEWAY_PROFILE_GOSPEL', 'palavraegraca-tv')

# Multi-canal Buffer & YouTube Live Gospel
BUFFER_GOSPEL_CHANNEL_IDS: list[str] = [c.strip() for c in os.getenv("BUFFER_GOSPEL_CHANNEL_IDS", "").split(",") if c.strip()]
YOUTUBE_GOSPEL_STREAM_KEY_169: str = os.getenv("YOUTUBE_GOSPEL_STREAM_KEY_169", os.getenv("YOUTUBE_GOSPEL_STREAM_KEY", "")).strip()
YOUTUBE_GOSPEL_STREAM_KEY_916: str = os.getenv("YOUTUBE_GOSPEL_STREAM_KEY_916", "").strip()

# Provedores de Imagem FLUX (Cascata: Cloudflare -> HuggingFace -> Pollinations -> Wikimedia/Pexels -> Unsplash)
CLOUDFLARE_ACCOUNT_ID: str = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
CLOUDFLARE_API_TOKEN: str = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
HUGGINGFACE_API_TOKEN: str = os.getenv("HUGGINGFACE_API_TOKEN", os.getenv("HF_TOKEN", "")).strip()
PEXELS_API_KEY: str = os.getenv("PEXELS_API_KEY", "").strip()
PIXABAY_API_KEY: str = os.getenv("PIXABAY_API_KEY", "").strip()

ENABLE_CAROUSEL: bool = os.getenv("ENABLE_CAROUSEL", "false").lower() in ("true", "1", "yes")

# Integracao com VideoFlow
VIDEOFLOW_URL: str = os.getenv('VIDEOFLOW_URL', 'http://localhost:8000').rstrip('/')
VIDEOFLOW_API_TOKEN: str = os.getenv('VIDEOFLOW_API_TOKEN', '').strip()

# Moderação e LGPD (comentários)
COMMENT_RETENTION_DAYS: int = int(os.getenv("COMMENT_RETENTION_DAYS", "180"))
COMMENT_CRISIS_AUTO_REPLY: bool = os.getenv("COMMENT_CRISIS_AUTO_REPLY", "false").lower() in ("true", "1", "yes")

# Transparência de IA e provedor TTS
AI_CONTENT_DISCLOSURE: bool = os.getenv("AI_CONTENT_DISCLOSURE", "true").lower() in ("true", "1", "yes")
TTS_PROVIDER: str = os.getenv("TTS_PROVIDER", "edge_tts").strip().lower()
GOOGLE_TTS_API_KEY: str = os.getenv("GOOGLE_TTS_API_KEY", "").strip()
GOOGLE_TTS_VOICE_TYPE: str = os.getenv("GOOGLE_TTS_VOICE_TYPE", "neural2").strip().lower()
NARRATOR_STYLE: str = os.getenv("NARRATOR_STYLE", "mascot").strip().lower()

# Animação em tela cheia (Híbrido: HF ZeroGPU I2V + 2.5D Vivo CPU)
ENABLE_FULL_SCENE_ANIMATION: bool = os.getenv("ENABLE_FULL_SCENE_ANIMATION", "true").lower() in ("true", "1", "yes")
ENABLE_AI_I2V: bool = os.getenv("ENABLE_AI_I2V", "true").lower() in ("true", "1", "yes")
AI_I2V_MAX_CLIPS_PER_VIDEO: int = int(os.getenv("AI_I2V_MAX_CLIPS_PER_VIDEO", "3"))
AI_I2V_TIMEOUT_SEC: int = int(os.getenv("AI_I2V_TIMEOUT_SEC", "95"))
AVATAR_PRESENTATION_MODE: str = os.getenv("AVATAR_PRESENTATION_MODE", "integrated").strip().lower()

# Histórias Bíblicas Animadas & Reconstrução Histórica de Locais
STORY_STYLE: str = os.getenv("STORY_STYLE", "3d_animated").strip().lower()
STORY_IMAGE_PROVIDER: str = os.getenv("STORY_IMAGE_PROVIDER", "cloudflare").strip().lower()
STORY_MAX_SCENES: int = int(os.getenv("STORY_MAX_SCENES", "6"))
STORY_SECONDS_PER_SCENE: int = int(os.getenv("STORY_SECONDS_PER_SCENE", "8"))
STORY_JESUS_POLICY: str = os.getenv("STORY_JESUS_POLICY", "hybrid").strip().lower()
GEMINI_KIDS_API_KEY: str = os.getenv("GEMINI_KIDS_API_KEY", "").strip()

# Estúdio Musical Infantil (Presets Híbridos com trava de custo)
KIDS_DEFAULT_PRESET: str = os.getenv("KIDS_DEFAULT_PRESET", "hybrid_standard").strip().lower()
ALLOW_PAID_VIDEO_API: bool = os.getenv("ALLOW_PAID_VIDEO_API", "false").lower() in ("true", "1", "yes")
KIDS_PROJECTS_DIR: Path = ROOT_DIR / "data" / "kids_projects"
USD_TO_BRL_ESTIMATE: float = float(os.getenv("USD_TO_BRL_ESTIMATE", "5.80"))
