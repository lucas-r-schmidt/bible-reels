"""
src/media_gen/image_builder.py
------------------------------
Gera imagens verticais (9:16 - 1080x1920) prontas para Reels/TikTok/Kwai.
Cria fundo com gradiente sutil + overlay escuro + texto centralizado e quebrado.
"""
import os
from pathlib import Path
import re
import textwrap
from PIL import Image, ImageDraw, ImageFont, ImageOps

from config.settings import CANVAS_WIDTH, CANVAS_HEIGHT, OUTPUT_IMAGES, FONTS_PATH
from src.utils.logger import get_logger

log = get_logger(__name__)

_RENDER_EMOJI_RE = re.compile(r"[\U00010000-\U0010FFFF\u2600-\u27BF\uFE0F\u200D]")


def _sanitize_render_text(text: str) -> str:
    """Remove emojis e setas sem glifo nas fontes PIL/Linux e normaliza acentuações para evitar caracteres quebrados (□)."""
    if not text:
        return ""
    from src.media_gen.tts import normalize_pronunciation_and_accents
    cleaned = text.replace("\u2011", "-")
    cleaned = re.sub(r"[➔→➜➤▸►]+", ">>", cleaned)
    cleaned = _RENDER_EMOJI_RE.sub("", cleaned)
    cleaned = normalize_pronunciation_and_accents(cleaned)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in cleaned.splitlines()]
    return "\n".join(lines).strip()


def _get_font(size: int = 56, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Tenta carregar fonte do sistema (Linux e Windows) ou fallback para default."""
    candidates = [
        FONTS_PATH / ("Montserrat-Bold.ttf" if bold else "Montserrat-SemiBold.ttf"),
        FONTS_PATH / ("Roboto-Bold.ttf" if bold else "Roboto-Regular.ttf"),
        # Fontes padrão Linux Ubuntu/Debian (Oracle Cloud)
        Path("/usr/share/fonts/truetype/dejavu/" + ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")),
        Path("/usr/share/fonts/truetype/liberation/" + ("LiberationSans-Bold.ttf" if bold else "LiberationSans-Regular.ttf")),
        Path("/usr/share/fonts/truetype/freefont/" + ("FreeSansBold.ttf" if bold else "FreeSans.ttf")),
        # Fontes Windows
        Path("C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/calibrib.ttf" if bold else "C:/Windows/Fonts/calibri.ttf"),
        Path("C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf"),
    ]
    for path in candidates:
        if path.exists():
            try:
                font = ImageFont.truetype(str(path), size=size)
                try:
                    font.set_variation_by_name("Bold" if bold else "SemiBold")
                except Exception:
                    pass
                return font
            except Exception:
                continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()

def get_niche_theme(channel_niche: str | None = None) -> dict:
    """Retorna paleta de cores e parâmetros de layout para o canal Católico ou Gospel."""
    is_gospel = (channel_niche or "").lower().strip() == "gospel"
    if is_gospel:
        return {
            "is_gospel": True,
            "pill_fill": (22, 18, 16, 225),         # Grafite moderno / tom café
            "pill_outline": (245, 158, 11, 235),     # Âmbar solar contemporâneo
            "pill_text": (255, 248, 230, 255),       # Branco marfim quente
            "pill_radius": 22,                       # Pílula arredondada moderna
            "pill_border_width": 2,
            "top_fade_rgb": (18, 14, 12),            # Degradê quente sutil
            "bot_fade_rgb": (18, 14, 12),
            "ref_color": (254, 243, 199, 255),       # Marfim iluminado
            "ref_shadow": (0, 0, 0, 225),
            "wm_color": (255, 255, 255, 235),        # Branco puro nítido
            "wm_shadow": (0, 0, 0, 200),
            "divider_color": (245, 158, 11, 220),    # Linha âmbar solar
            "footer_text": "Escreva 'Amém' • Siga @PalavraeGracaTV",
            "footer_color": (255, 255, 255, 225),
            "badge_color": (245, 158, 11, 240),
            "badge_default": "PROMESSA DO DIA",
        }
    return {
        "is_gospel": False,
        "pill_fill": (15, 20, 30, 215),             # Azul marinho litúrgico
        "pill_outline": (212, 175, 55, 235),         # Ouro clássico
        "pill_text": (255, 215, 64, 255),           # Ouro litúrgico
        "pill_radius": 18,                           # Pílula tradicional
        "pill_border_width": 2,
        "top_fade_rgb": (6, 10, 18),                 # Azul marinho escuro
        "bot_fade_rgb": (6, 10, 18),
        "ref_color": (235, 210, 140, 255),           # Dourado antigo
        "ref_shadow": (0, 0, 0, 225),
        "wm_color": (215, 220, 230, 230),            # Prata / ouro pálido
        "wm_shadow": (0, 0, 0, 195),
        "divider_color": (212, 175, 55, 180),        # Linha dourada litúrgica
        "footer_text": "Escreva 'Amém' • Siga para a Palavra diária",
        "footer_color": (212, 175, 55, 220),
        "badge_color": (212, 175, 55, 240),
        "badge_default": "VERSÍCULO DO DIA",
    }


def _create_gradient_background(width: int, height: int, channel_niche: str | None = None) -> Image.Image:
    """Cria imagem vertical com degradê elegante escuro ajustado ao nicho."""
    is_gospel = (channel_niche or "").lower().strip() == "gospel"
    base = Image.new("RGBA", (width, height), (20, 16, 14, 255) if is_gospel else (15, 18, 28, 255))
    draw = ImageDraw.Draw(base)

    top_color = (28, 20, 16) if is_gospel else (18, 24, 38)
    bottom_color = (12, 10, 10) if is_gospel else (6, 8, 14)

    for y in range(height):
        ratio = y / float(height)
        r = int(top_color[0] * (1 - ratio) + bottom_color[0] * ratio)
        g = int(top_color[1] * (1 - ratio) + bottom_color[1] * ratio)
        b = int(top_color[2] * (1 - ratio) + bottom_color[2] * ratio)
        draw.line([(0, y), (width, y)], fill=(r, g, b, 255))

    return base

def generate_post_image(
    post_id: int,
    text: str,
    reference: str,
    output_path: Path | None = None,
    bg_image_path: Path | None = None,
    badge_text: str | None = None,
    channel_niche: str | None = None,
) -> Path:
    """
    Renderiza imagem 1080x1920 com texto e autor/versiculo.
    Retorna Path da imagem salva.
    """
    width = CANVAS_WIDTH
    height = CANVAS_HEIGHT
    theme = get_niche_theme(channel_niche)

    if bg_image_path and bg_image_path.exists():
        bg = Image.open(bg_image_path).convert("RGBA")
        bg = ImageOps.fit(bg, (width, height), method=Image.Resampling.LANCZOS, centering=(0.5, 0.35))
        overlay = Image.new("RGBA", (width, height), (0, 0, 0, 145))
        img = Image.alpha_composite(bg, overlay)
    else:
        img = _create_gradient_background(width, height, channel_niche=channel_niche)

    draw = ImageDraw.Draw(img)

    # Remove qualquer referência ou travessão no final do texto para evitar duplicação na imagem
    clean_text = text.strip()
    if reference:
        clean_text = re.sub(rf"(?:[\n\r\s—–-]*){re.escape(reference.strip())}[\s.]*$", "", clean_text, flags=re.IGNORECASE).strip()
        clean_text = re.sub(r"[\n\r\s—–-]+$", "", clean_text).strip()

    # Ajuste dinâmico de tamanho para tipografia nítida e impactante
    text_len = len(clean_text)
    if text_len <= 130:
        font_size = 62
        line_height = 86
        wrap_width = 24
    elif text_len <= 260:
        font_size = 54
        line_height = 76
        wrap_width = 27
    else:
        font_size = 46
        line_height = 66
        wrap_width = 30

    font_text = _get_font(size=font_size, bold=False)
    font_ref = _get_font(size=42, bold=True)
    font_badge = _get_font(size=30, bold=True)

    # Header badge
    if badge_text:
        header_badge = badge_text.strip().upper()
    elif any(k in reference.lower() for k in ("santo", "santa", "são", "sao", "senhora", "nossa senhora")):
        header_badge = "MENSAGEM DO SANTO DO DIA"
    else:
        header_badge = theme["badge_default"]

    draw.text((width // 2, 300), header_badge, font=font_badge, fill=theme["badge_color"], anchor="mm")

    # Linha divisoria sutil
    line_y = 330
    draw.line([(width // 2 - 80, line_y), (width // 2 + 80, line_y)], fill=theme["divider_color"], width=2)

    # Render texto principal
    clean_body_render = _sanitize_render_text(clean_text)
    wrapped_lines = textwrap.wrap(clean_body_render, width=wrap_width)
    total_text_height = len(wrapped_lines) * line_height

    start_y = max(400, (1320 - total_text_height) // 2)

    for i, line in enumerate(wrapped_lines):
        y = start_y + (i * line_height)
        # Sombra sutil
        draw.text((width // 2 + 2, y + 2), line, font=font_text, fill=(0, 0, 0, 200), anchor="mm")
        draw.text((width // 2, y), line, font=font_text, fill=(255, 255, 255, 255), anchor="mm")

    # Render referencia / autor
    ref_render = _sanitize_render_text(reference)
    ref_y = min(1320, start_y + total_text_height + 60)
    draw.text((width // 2 + 2, ref_y + 2), ref_render, font=font_ref, fill=theme["ref_shadow"], anchor="mm")
    draw.text((width // 2, ref_y), ref_render, font=font_ref, fill=theme["ref_color"], anchor="mm")

    # Rodapé sutil (Safe Zone inferior: quebrado para não colidir com botões laterais)
    footer_lines = textwrap.wrap(theme["footer_text"], width=28)
    font_foot = _get_font(size=25, bold=True)
    y_foot = 1365 if len(footer_lines) > 1 else 1380
    for fl in footer_lines:
        draw.text((width // 2, y_foot), fl, font=font_foot, fill=theme["footer_color"], anchor="mm")
        y_foot += 34

    OUTPUT_IMAGES.mkdir(parents=True, exist_ok=True)
    out_file = output_path or (OUTPUT_IMAGES / f"post_{post_id:04d}.png")
    img.convert("RGB").save(out_file, format="PNG", quality=95)

    log.info(f"Imagem gerada: {out_file.name}")
    return out_file


def generate_verse_scenes(
    post_id: int,
    reference: str,
    text: str,
    visual_prompt: str = "",
    hook_title: str | None = None,
    channel_niche: str | None = None,
) -> list[Path]:
    """
    Gera conjunto dinâmico de cenas 9:16 (1080x1920) para o versículo bíblico:
    - Cena 1: Gancho magnético + Texto Sagrado da Escritura (Safe Zone)
    - Cena 2: Bênção inspiradora + Chamada para 'Amém' e Compartilhamento
    - Cada cena recebe fundo cinematográfico temático diferente
    """
    from config.settings import ROOT_DIR
    from src.collector.backgrounds import get_thematic_background

    theme = get_niche_theme(channel_niche)
    is_gospel = theme["is_gospel"]

    post_dir = ROOT_DIR / "output" / "carousels" / f"verse_{post_id:04d}"
    scenes_dir = post_dir / "scenes"
    scenes_dir.mkdir(parents=True, exist_ok=True)

    clean_verse = text.split("\n\n—")[0].strip()
    if reference:
        clean_verse = re.sub(rf"(?:[\n\r\s—–-]*){re.escape(reference.strip())}[\s.]*$", "", clean_verse, flags=re.IGNORECASE).strip()
        clean_verse = re.sub(r"[\n\r\s—–-]+$", "", clean_verse).strip()

    clean_prompt = visual_prompt or (
        f"majestic modern mountain sunrise landscape for {reference}" if is_gospel else f"peaceful biblical landscape for {reference}"
    )

    full_scripture = f'"{clean_verse}"' if not clean_verse.startswith('"') else clean_verse
    scene_1_title = (hook_title or reference).upper()

    scenes_data = [
        {
            "badge": "PROMESSA DO DIA" if is_gospel else "VERSÍCULO DO DIA",
            "title": _sanitize_render_text(scene_1_title),
            "body": _sanitize_render_text(full_scripture),
            "footer": _sanitize_render_text(f"— {reference}"),
            "prompt": f"majestic sunrise over mountains, golden light, {clean_prompt}" if is_gospel else f"majestic golden sunrise over calm mountains, spiritual light, {clean_prompt}"
        },
        {
            "badge": "BÊNÇÃO & VITÓRIA" if is_gospel else "BÊNÇÃO & ORAÇÃO",
            "title": "RECEBA ESTA BÊNÇÃO",
            "body": "Que esta palavra ilumine seus caminhos, renove suas forças e traga a paz de Deus para você e toda a sua família.",
            "footer": theme["footer_text"],
            "prompt": f"serene dawn sky with warm sunlight, radiant peace and hope, {clean_prompt}"
        }
    ]

    v_w, v_h = 1080, 1920
    generated_scenes: list[Path] = []

    for idx, sc in enumerate(scenes_data, start=1):
        bg_p = get_thematic_background(
            sc["prompt"],
            reference=f"{reference}_{idx}",
            theme="verse",
            post_id=post_id,
            slide_index=idx,
            channel_niche=channel_niche,
        )
        if bg_p and bg_p.is_file():
            bg = Image.open(bg_p).convert("RGBA")
            bg = ImageOps.fit(bg, (v_w, v_h), method=Image.Resampling.LANCZOS, centering=(0.5, 0.35))
            overlay_color = (18, 14, 12, 190) if is_gospel else (8, 12, 22, 195)
            overlay = Image.new("RGBA", (v_w, v_h), overlay_color)
            img = Image.alpha_composite(bg, overlay)
        else:
            img = _create_gradient_background(v_w, v_h, channel_niche=channel_niche)

        draw = ImageDraw.Draw(img)

        # Badge decorativo vertical (Safe Zone superior: Y=300)
        font_badge = _get_font(size=28, bold=True)
        draw.text((v_w // 2, 300), sc["badge"], font=font_badge, fill=theme["badge_color"], anchor="mm")
        draw.line([(v_w // 2 - 80, 330), (v_w // 2 + 80, 330)], fill=theme["divider_color"], width=2)

        # Título do Slide (Safe Zone: Y=390, max width 22 chars)
        font_title = _get_font(size=42, bold=True)
        t_lines = textwrap.wrap(sc["title"], width=22)
        y_t = 390
        for l in t_lines:
            draw.text((v_w // 2, y_t), l, font=font_title, fill=(255, 255, 255, 255), anchor="mm")
            y_t += 50

        # Texto do Versículo / Bênção (Safe Zone: limites laterais >= 140px, inferior Y <= 1360)
        b_font_size = 40 if len(sc["body"]) < 140 else 34 if len(sc["body"]) < 220 else 30
        font_body = _get_font(size=b_font_size, bold=False)
        lh = 58 if b_font_size == 40 else 50 if b_font_size == 34 else 44
        wrap_chars = 24 if b_font_size >= 34 else 28
        b_lines = textwrap.wrap(sc["body"], width=wrap_chars)

        content_height = len(b_lines) * lh
        y_b = max(y_t + 40, (1350 + y_t - content_height) // 2)

        for l in b_lines:
            draw.text((v_w // 2 + 2, y_b + 2), l, font=font_body, fill=(0, 0, 0, 200), anchor="mm")
            draw.text((v_w // 2, y_b), l, font=font_body, fill=(245, 245, 250, 255), anchor="mm")
            y_b += lh

        # Rodapé elegante (Safe Zone: quebrado em linhas curtas para margem >= 160px)
        font_foot = _get_font(size=25, bold=True)
        footer_lines = textwrap.wrap(sc["footer"], width=28)
        y_foot = 1365 if len(footer_lines) > 1 else 1380
        for fl in footer_lines:
            draw.text((v_w // 2, y_foot), fl, font=font_foot, fill=theme["footer_color"], anchor="mm")
            y_foot += 34

        sc_path = scenes_dir / f"scene_{idx:02d}.png"
        img.convert("RGB").save(sc_path, format="PNG", quality=95)
        # Salva também como slide para permitir navegação no painel web
        img.convert("RGB").save(post_dir / f"slide_{idx:02d}.png", format="PNG", quality=95)
        generated_scenes.append(sc_path)

    log.info(f"Cenas do versículo {reference} geradas com sucesso: {len(generated_scenes)} cenas em {post_dir.name}")
    return generated_scenes


def _create_vignette_overlay(width: int = CANVAS_WIDTH, height: int = CANVAS_HEIGHT, channel_niche: str | None = None) -> Image.Image:
    """
    Cria uma máscara de vinheta vertical cinematográfica via interpolação suave:
    - Topo (Y 0-450): Gradiente suave escuro (alpha 140 -> 25) para contraste do badge e hook
    - Centro Óptico (Y 450-1250): Translúcido e nítido (alpha 20) para preservar as cores e detalhes da pintura
    - Inferior (Y 1250-1920): Gradiente suave (alpha 30 -> 160) para leitura de referência e safe zone
    """
    is_gospel = (channel_niche or "").lower().strip() == "gospel"
    tint = (16, 12, 10) if is_gospel else (8, 12, 20)
    col = Image.new("RGBA", (1, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(col)
    for y in range(height):
        if y < 450:
            factor = (450 - y) / 450.0
            alpha = int(25 + factor * 125)
        elif y > 1250:
            factor = (y - 1250) / float(height - 1250)
            alpha = int(30 + factor * 140)
        else:
            alpha = 20
        draw.point((0, y), fill=(*tint, alpha))
    return col.resize((width, height), resample=Image.Resampling.BILINEAR)


def resolve_watermark_text(channel_niche: str | None = None, watermark_text: str | None = None) -> str:
    """Retorna a marca d'água oficial conforme o nicho do canal (@PalavraeGracaTV vs @biblia.reels)."""
    if watermark_text:
        return watermark_text
    n = (channel_niche or "").lower().strip()
    if n == "gospel":
        return os.getenv("GOSPEL_WATERMARK", "@PalavraeGracaTV  •  Deixe seu Amém")
    return os.getenv("CATHOLIC_WATERMARK", "@biblia.reels  •  Deixe seu Amém")


def generate_video_frame(
    post_id: int,
    reference: str,
    badge_text: str | None = None,
    hook_title: str | None = None,
    bg_image_path: Path | None = None,
    output_path: Path | None = None,
    watermark_text: str | None = None,
    show_badge: bool = True,
    show_hook: bool = True,
    show_reference: bool = True,
    show_watermark: bool = True,
    channel_niche: str | None = None,
) -> Path:
    """
    Gera imagem de fundo 1080x1920 (9:16) estilizada pelo nicho para Reels/TikTok:
    - Vinheta vertical inteligente com tons quentes (Gospel) ou litúrgicos (Católico)
    - Zona Superior (Y 260-340): Badge estilizado (ex: ☕ CAFÉ COM DEUS / VERSÍCULO DO DIA)
    - Gancho Visual (Y 370-430): Hook Title impactante
    - Centro Óptico (Y 700-1250): MANTIDO LIMPO para queimar legendas dinâmicas em sincronia
    - Zona Inferior (Y 1290-1340): Citação canônica da referência
    - Marca D'água / CTA (Y 1370-1410): @PalavraeGracaTV ou @biblia.reels
    - Margem inferior livre de 1450 a 1920 para evitar sobreposição da UI do TikTok/Reels.
    """
    width = CANVAS_WIDTH
    height = CANVAS_HEIGHT
    theme = get_niche_theme(channel_niche)
    is_gospel = theme["is_gospel"]

    if bg_image_path and Path(bg_image_path).exists():
        bg = Image.open(bg_image_path).convert("RGBA")
        bg = ImageOps.fit(bg, (width, height), method=Image.Resampling.LANCZOS, centering=(0.5, 0.36))
        vignette = _create_vignette_overlay(width, height, channel_niche=channel_niche)
        img = Image.alpha_composite(bg, vignette)
    else:
        # Fundo celestial com degradê estilizado pelo nicho
        img = _create_gradient_background(width, height, channel_niche=channel_niche)

    draw = ImageDraw.Draw(img)

    # 1. Badge Pill (Safe Zone superior: Y ~ 280)
    if show_badge:
        if badge_text:
            badge_label = badge_text.strip().upper()
        elif is_gospel:
            badge_label = "PROMESSA DO DIA"
        elif any(k in reference.lower() for k in ("santo", "santa", "são", "sao", "senhora", "nossa senhora")):
            badge_label = "SANTO DO DIA"
        elif any(k in reference.lower() for k in ("evangelho", "lc", "mc", "mt", "jo")):
            badge_label = "EVANGELHO DO DIA"
        else:
            badge_label = "VERSÍCULO DO DIA"

        font_badge = _get_font(size=26, bold=True)
        bbox = font_badge.getbbox(badge_label)
        bw = bbox[2] - bbox[0]
        bh = bbox[3] - bbox[1]

        pill_y = 280
        pill_x1 = (width - bw) // 2 - 24
        pill_y1 = pill_y - 12
        pill_x2 = (width + bw) // 2 + 24
        pill_y2 = pill_y + bh + 12

        draw.rounded_rectangle(
            [pill_x1, pill_y1, pill_x2, pill_y2],
            radius=theme["pill_radius"],
            fill=theme["pill_fill"],
            outline=theme["pill_outline"],
            width=theme["pill_border_width"],
        )
        draw.text((width // 2, pill_y + bh // 2), badge_label, font=font_badge, fill=theme["pill_text"], anchor="mm")

    # 2. Hook Title (Y ~ 370-430)
    if show_hook and hook_title and hook_title.strip():
        clean_hook = _sanitize_render_text(hook_title).upper()
        font_hook = _get_font(size=40, bold=True)
        hook_lines = textwrap.wrap(clean_hook, width=22)[:2]
        y_hook = 380
        for hl in hook_lines:
            draw.text((width // 2 + 2, y_hook + 2), hl, font=font_hook, fill=(0, 0, 0, 220), anchor="mm")
            draw.text((width // 2, y_hook), hl, font=font_hook, fill=(255, 255, 255, 255), anchor="mm")
            y_hook += 48

    # O CENTRO ÓPTICO (Y=700 a 1250) É DEIXADO LIVRE PARA AS LEGENDAS DINÂMICAS

    # 3. Referência Canônica (Y=1310)
    if show_reference and reference and reference.strip():
        clean_ref = _sanitize_render_text(reference)
        font_ref = _get_font(size=36, bold=True)
        ref_formatted = f"— {clean_ref} —" if not clean_ref.startswith("—") else clean_ref
        draw.text((width // 2 + 2, 1312), ref_formatted, font=font_ref, fill=theme["ref_shadow"], anchor="mm")
        draw.text((width // 2, 1310), ref_formatted, font=font_ref, fill=theme["ref_color"], anchor="mm")

    # 4. Marca d'água & CTA da Comunidade (Y=1385)
    if show_watermark:
        wm = _sanitize_render_text(resolve_watermark_text(channel_niche, watermark_text))
        font_wm = _get_font(size=24, bold=False)
        draw.text((width // 2 + 1, 1386), wm, font=font_wm, fill=theme["wm_shadow"], anchor="mm")
        draw.text((width // 2, 1385), wm, font=font_wm, fill=theme["wm_color"], anchor="mm")

    OUTPUT_IMAGES.mkdir(parents=True, exist_ok=True)
    out_file = output_path or (OUTPUT_IMAGES / f"video_frame_{post_id:04d}.png")
    img.convert("RGB").save(out_file, format="PNG", quality=95)

    log.info(f"Frame de fundo para vídeo gerado com sucesso: {out_file.name}")
    return out_file


def generate_saint_video_scenes(
    post_id: int,
    saint_name: str,
    title_hook: str,
    saint_images: list[Path],
    reference: str = "",
    watermark_text: str | None = None,
    channel_niche: str | None = None,
) -> list[Path]:
    """
    Gera um conjunto de 2 a 4 frames verticais cinematográficos (1080x1920)
    com diferentes obras de arte históricas do Santo para alternância dinâmica no vídeo:
    - Cena 1: Abertura solene com Badge + Hook Title de impacto
    - Cena 2: Segunda pintura histórica (foco narrativo, centro limpo para legendas contínuas)
    - Cena 3: Terceira pintura ou detalhe de oração (com referência e bênção)
    """
    from config.settings import ROOT_DIR
    post_dir = ROOT_DIR / "output" / "carousels" / f"saint_{post_id:04d}"
    video_scenes_dir = post_dir / "video_scenes"
    video_scenes_dir.mkdir(parents=True, exist_ok=True)

    valid_images = [Path(p) for p in saint_images if p and Path(p).is_file()]
    if not valid_images:
        single_frame = generate_video_frame(
            post_id=post_id,
            reference=reference or saint_name,
            badge_text="SANTO DO DIA",
            hook_title=title_hook,
            output_path=video_scenes_dir / "vscene_01.png",
            watermark_text=watermark_text,
            channel_niche=channel_niche,
        )
        return [single_frame]

    scenes: list[Path] = []
    total_imgs = len(valid_images)

    for idx, img_p in enumerate(valid_images, start=1):
        sc_path = video_scenes_dir / f"vscene_{idx:02d}.png"
        is_first = (idx == 1)
        is_last = (idx == total_imgs)

        frame = generate_video_frame(
            post_id=post_id,
            reference=reference or saint_name,
            badge_text="SANTO DO DIA" if is_first else None,
            hook_title=title_hook if is_first else None,
            bg_image_path=img_p,
            output_path=sc_path,
            show_badge=is_first,
            show_hook=is_first,
            show_reference=is_last or (total_imgs == 1),
            show_watermark=True,
            watermark_text=watermark_text,
            channel_niche=channel_niche,
        )
        scenes.append(frame)

    log.info(f"Cenas de vídeo do Santo geradas com sucesso: {len(scenes)} quadros em {video_scenes_dir.name}")
    return scenes

def generate_multi_scene_video_frames(
    post_id: int,
    reference: str,
    badge_text: str,
    hook_title: str,
    bg_images: list[Path],
    output_dir: Path | None = None,
    watermark_text: str | None = None,
    channel_niche: str | None = None,
) -> list[Path]:
    """
    Gera conjunto de quadros verticais limpos (1080x1920) para montagem de video multi-cena dinamico:
    - Preserva o centro optico (Y=700 a 1250) limpo para legendas dinamicas Karaoke (.ass).
    - Cena 1: Abertura com Badge decorativo + Hook Title impactante.
    - Cenas intermediarias (2..N-1): Foco na transicao visual imersiva (sem poluicao textual).
    - Cena final: Citação solene da referência canonica + CTA da comunidade.
    """
    valid_images = [Path(p) for p in bg_images if p and Path(p).is_file()]
    if not output_dir:
        from config.settings import ROOT_DIR
        output_dir = ROOT_DIR / "output" / "images" / f"multi_scenes_{post_id:04d}"
    output_dir.mkdir(parents=True, exist_ok=True)

    if not valid_images:
        single = generate_video_frame(
            post_id=post_id,
            reference=reference,
            badge_text=badge_text,
            hook_title=hook_title,
            output_path=output_dir / "vscene_01.png",
            watermark_text=watermark_text,
            channel_niche=channel_niche,
        )
        return [single]

    scenes: list[Path] = []
    total = len(valid_images)
    for idx, img_p in enumerate(valid_images, start=1):
        sc_path = output_dir / f"vscene_{idx:02d}.png"
        is_first = (idx == 1)
        is_last = (idx == total)

        frame = generate_video_frame(
            post_id=post_id,
            reference=reference,
            badge_text=badge_text if is_first else None,
            hook_title=hook_title if is_first else None,
            bg_image_path=img_p,
            output_path=sc_path,
            show_badge=is_first,
            show_hook=is_first,
            show_reference=is_last or (total == 1),
            show_watermark=True,
            watermark_text=watermark_text,
            channel_niche=channel_niche,
        )
        scenes.append(frame)

    log.info(f"Multi-cenas verticais geradas com sucesso: {len(scenes)} quadros em {output_dir.name}")
    return scenes


def generate_hud_overlays(
    post_id: int,
    reference: str,
    badge_text: str = "",
    hook_title: str = "",
    output_dir: Path | None = None,
    watermark_text: str | None = None,
    channel_niche: str | None = None,
) -> tuple[Path, Path]:
    """
    Gera duas camadas RGBA transparentes (1080x1920) separadas do fundo animado:
    - hud_intro: degradê superior sutil + Badge + Hook Title (exibido nos primeiros ~6s com fade-out)
    - hud_footer: degradê inferior sutil + Referência + Marca d'água (estável sobre o vídeo animado)
    """
    width = CANVAS_WIDTH
    height = CANVAS_HEIGHT
    theme = get_niche_theme(channel_niche)
    is_gospel = theme["is_gospel"]

    out_dir = Path(output_dir) if output_dir else (OUTPUT_IMAGES / f"hud_{post_id:04d}")
    out_dir.mkdir(parents=True, exist_ok=True)

    # --- 1. HUD de Abertura (Badge + Hook) ---
    intro_img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    intro_draw = ImageDraw.Draw(intro_img)
    top_fade_h = 560
    for y in range(top_fade_h):
        alpha = int(155 * ((1.0 - y / float(top_fade_h)) ** 1.35))
        if alpha > 0:
            intro_draw.line([(0, y), (width, y)], fill=(*theme["top_fade_rgb"], alpha))

    if badge_text and badge_text.strip():
        badge_label = badge_text.strip().upper()
    elif is_gospel:
        badge_label = "PROMESSA DO DIA"
    elif any(k in (reference or "").lower() for k in ("santo", "santa", "são", "sao", "senhora", "cristo rei")):
        badge_label = "SANTO DO DIA"
    elif any(k in (reference or "").lower() for k in ("evangelho", "lc", "mc", "mt", "jo")):
        badge_label = "EVANGELHO DO DIA"
    else:
        badge_label = "VERSÍCULO DO DIA"

    # Remove emojis não suportados pela fonte Montserrat no Ubuntu
    badge_label = re.sub(r"[^\w\sÁÉÍÓÚÂÊÔÃÕÇáéíóúâêôãõç&•\-]", "", badge_label).strip() or "PALAVRA DO DIA"

    font_badge = _get_font(size=26, bold=True)
    bbox = font_badge.getbbox(badge_label)
    bw = bbox[2] - bbox[0]
    bh = bbox[3] - bbox[1]
    pill_y = 280
    intro_draw.rounded_rectangle(
        [(width - bw) // 2 - 24, pill_y - 12, (width + bw) // 2 + 24, pill_y + bh + 12],
        radius=theme["pill_radius"],
        fill=theme["pill_fill"],
        outline=theme["pill_outline"],
        width=theme["pill_border_width"],
    )
    intro_draw.text((width // 2, pill_y + bh // 2), badge_label, font=font_badge, fill=theme["pill_text"], anchor="mm")

    if hook_title and hook_title.strip():
        clean_hook = _sanitize_render_text(hook_title).upper()
        font_hook = _get_font(size=40, bold=True)
        hook_lines = textwrap.wrap(clean_hook, width=24)[:2]
        y_hook = 380
        for hl in hook_lines:
            intro_draw.text((width // 2 + 2, y_hook + 2), hl, font=font_hook, fill=(0, 0, 0, 230), anchor="mm")
            intro_draw.text((width // 2, y_hook), hl, font=font_hook, fill=(255, 255, 255, 255), anchor="mm")
            y_hook += 48

    hud_intro_path = out_dir / f"hud_intro_{post_id:04d}.png"
    intro_img.save(hud_intro_path, format="PNG")

    # --- 2. HUD Persistente Inferior (Referência + Marca d'água) ---
    footer_img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    footer_draw = ImageDraw.Draw(footer_img)
    bot_start = 1220
    bot_span = height - bot_start
    for y in range(bot_start, height):
        ratio = (y - bot_start) / float(bot_span)
        alpha = int(175 * (ratio ** 1.25))
        if alpha > 0:
            footer_draw.line([(0, y), (width, y)], fill=(*theme["bot_fade_rgb"], alpha))

    clean_ref = _sanitize_render_text(reference)
    if clean_ref:
        font_ref = _get_font(size=34, bold=True)
        ref_formatted = f"— {clean_ref} —" if not clean_ref.startswith("—") else clean_ref
        footer_draw.text((width // 2 + 2, 1312), ref_formatted, font=font_ref, fill=theme["ref_shadow"], anchor="mm")
        footer_draw.text((width // 2, 1310), ref_formatted, font=font_ref, fill=theme["ref_color"], anchor="mm")

    wm = _sanitize_render_text(resolve_watermark_text(channel_niche, watermark_text))
    font_wm = _get_font(size=24, bold=False)
    footer_draw.text((width // 2 + 1, 1386), wm, font=font_wm, fill=theme["wm_shadow"], anchor="mm")
    footer_draw.text((width // 2, 1385), wm, font=font_wm, fill=theme["wm_color"], anchor="mm")

    hud_footer_path = out_dir / f"hud_footer_{post_id:04d}.png"
    footer_img.save(hud_footer_path, format="PNG")
    return hud_intro_path, hud_footer_path


