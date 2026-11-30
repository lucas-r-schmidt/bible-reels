"""
src/processor/ai_formatter.py
------------------------------
Usa Gemini Flash (Free Tier) com output estruturado JSON.
Formata texto, gera hashtags e cria prompt visual cinematográfico.
"""
import json
import re
import sqlite3

import google.generativeai as genai
import requests

from config.settings import (
    AI_CONTENT_DISCLOSURE,
    DB_PATH,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    CONTENT_LANGUAGE,
    GROQ_API_KEY,
    GROQ_MODEL,
    LITURGY_OFFICIAL_URL,
)
from src.utils.logger import get_logger

log = get_logger(__name__)

_configured = False

def _configure_genai() -> None:
    global _configured
    if not _configured:
        if not GEMINI_API_KEY:
            raise ValueError("GEMINI_API_KEY não configurada no .env")
        genai.configure(api_key=GEMINI_API_KEY)
        _configured = True

def _build_prompt(reference: str, text: str, theme: str = "general") -> str:
    if theme == "morning":
        theme_directive = """DIRETRIZ DE TEMA MATINAL (06:00):
- Foco em reflexão inspiradora de força, coragem e direcionamento matinal para hashtags e visual_prompt.
- Inclua nas hashtags termos como: bomdia, forca, devocionalmatinal, fe, esperanca, versiculododia.
- O visual_prompt DEVE ser um nascer do sol dourado, raios de luz atravessando montanhas ou floresta, atmosfera revigorante."""
    elif theme == "midday":
        theme_directive = """DIRETRIZ DE TEMA DO MEIO-DIA (12:00):
- Foco em renovação de forças, sabedoria bíblica, perseverança e motivação para continuar o dia com fé.
- Inclua nas hashtags termos como: meiodia, fe, perseveranca, forca, sabedoria, reflexaododia, versiculododia.
- O visual_prompt DEVE ser raios de sol radiantes ao meio-dia sobre montanhas ou campos verdejantes, céu claro e iluminação inspiradora."""
    elif theme == "evening":
        theme_directive = """DIRETRIZ DE TEMA NOTURNO (19:30):
- Foco em serenidade, paz, gratidão e descanso noturno para hashtags e visual_prompt.
- Inclua nas hashtags termos como: boanoite, gratidao, paz, descanso, alivio, oracaodanoite, fe.
- O visual_prompt DEVE ser um entardecer sereno, pôr do sol suave sobre lago calmo ou céu estrelado tranquilo."""
    elif theme == "ansiedade":
        theme_directive = """DIRETRIZ DE CURA DA ANSIEDADE E AFLIÇÃO:
- O gancho (hook_title) DEVE interromper o padrão com empatia para quem está angustiado (ex: 'Se você acordou angustiado hoje, pare e ouça', 'Deus acalma a sua ansiedade agora', 'Respire fundo e receba esta paz').
- Inclua nas hashtags: ansiedade, pazinterior, alivio, fe, deusnocontrole, confianca."""
    elif theme == "cansaco":
        theme_directive = """DIRETRIZ PARA CANSAÇO E SOBRECARGA:
- O gancho (hook_title) DEVE acolher a dor silenciosa de quem está esgotado (ex: 'Deus viu as lágrimas que você engoliu em silêncio', 'Quando o peso for demais, lembre-se disso', 'Para quem não tem mais forças hoje').
- Inclua nas hashtags: cansaco, forca, renovacao, descansaemdeus, perseveranca."""
    elif theme == "medo":
        theme_directive = """DIRETRIZ CONTRA O MEDO E INCERTEZA:
- O gancho (hook_title) DEVE gerar segurança inabalável (ex: 'Não tenha medo do amanhã: Deus já está lá', 'Deus assume o comando da sua causa hoje', 'Você não está desamparado nesta batalha').
- Inclua nas hashtags: naotemas, coragem, vitoria, protecaodivina, fe."""
    elif theme == "familia":
        theme_directive = """DIRETRIZ PARA FAMÍLIA E LAR:
- O gancho (hook_title) DEVE blindar o lar e os filhos (ex: 'Pare um instante e blinde seu lar contra todo mal', 'Receba esta bênção sobre a sua casa hoje', 'Nenhum mal prevalecerá contra a sua família').
- Inclua nas hashtags: familia, lardepaz, bencaodivina, casadeoracao, amorfamiliar."""
    elif theme == "sunday_blessing":
        theme_directive = """DIRETRIZ DE DOMINGO (BÊNÇÃO DA SEMANA):
- O gancho (hook_title) DEVE abençoar a semana que se inicia (ex: 'Receba a bênção de Deus para a sua nova semana', 'Antes de começar a semana, consagre seus passos', 'Uma semana de vitórias começa com esta palavra').
- Inclua nas hashtags: felizdomingo, bencaodasemana, diadosenhor, fe, gratidao."""
    else:
        theme_directive = "Foco em reflexão bíblica de fé, esperança e paz para hashtags e visual_prompt."

    return f"""Você é um especialista em conteúdo bíblico e cristão para redes sociais (Instagram Reels, TikTok e Kwai).

{theme_directive}

REGRA CRÍTICA E INEGOCIÁVEL DE FIDELIDADE BÍBLICA:
O texto do versículo bíblico NÃO PODE SER ALTERADO, PARAFRASEADO, RESUMIDO OU ADAPTADO POETICAMENTE.
Deve ser 100% FIEL e EXATO ao texto sagrado original da Bíblia fornecido abaixo.
NUNCA invente palavras, nem altere a tradução, nem adicione frases próprias no texto do versículo.

{_variety_rule_block()}

Versículo bíblico:
Referência: {reference}
Texto Sagrado: {text}

Gere um objeto JSON estrito com exatamente as seguintes chaves:
{{
  "hook_title": "Gancho magnético de 4 a 7 palavras (MÁXIMO 38 caracteres para não cortar no celular, capitalização natural sem TUDO MAIÚSCULO). DEVE citar referência/nome concreto (ex: '{reference}') e stakes reais do dia (ex: 'Salmo 27: força na espera hoje', 'Sem paz? Leia {reference} agora'). NUNCA mencione duração ('30 segundos', '1 minuto'), nunca use clichês ('Deus tem um recado para você', 'Leia antes de dormir', 'Uma palavra para seu coração', 'Antes de seguir', 'Não continue seu dia') nem rótulos ('Versículo do Dia').",
  "formatted_text": "{text}\\n\\n— {reference}",
  "hashtags": ["lista", "de", "10", "a", "15", "hashtags", "sem", "o", "simbolo", "#"],
  "visual_prompt": "Descrição cinematográfica em inglês para fundo de vídeo/imagem (natureza, paisagem serena, sem pessoas, sem texto). Máximo 50 palavras."
}}"""


def _get_recent_hooks(limit: int = 8) -> list[str]:
    """Busca os ganchos recentes no banco para evitar repetição nos prompts."""
    if not DB_PATH.exists():
        return []
    conn = None
    try:
        conn = sqlite3.connect(str(DB_PATH))
        rows = conn.execute(
            "SELECT hook_title FROM posts WHERE hook_title IS NOT NULL AND hook_title != '' ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [r[0].strip() for r in rows if r and r[0] and r[0].strip()]
    except Exception:
        return []
    finally:
        if conn is not None:
            conn.close()


def _variety_rule_block(limit: int = 8) -> str:
    recent_hooks = _get_recent_hooks(limit)
    recent_clause = (
        f" NUNCA repita a estrutura destes ganchos recentes: {', '.join(recent_hooks)}."
        if recent_hooks else ""
    )
    return (
        f"REGRA DE VARIEDADE E RETENÇÃO (0-3s):{recent_clause} "
        "O gancho (hook_title) DEVE ter no máximo 38 caracteres (corte mobile), "
        "conter Nome concreto ou Número (nome do Santo, Salmo nº, livro/capítulo bíblico ou Oração) "
        "+ o que está em jogo hoje (stakes/contraste/pergunta direta). "
        "PROIBIDO começar com 'Antes de seguir', 'Antes de continuar', 'Não continue seu dia sem ouvir', "
        "'Deus tem um recado para você', 'Leia antes de dormir' ou 'Uma palavra para seu coração'."
    )


_COLD_LABEL_HOOK_RE = re.compile(
    r"^\s*(?:"
    r"santo do dia\b|"
    r"evangelho (?:do dia|de hoje)\b|"
    r"palavra de salva[çc][aã]o\b|"
    r"salmo (?:de prote[çc][aã]o(?:\s+e\s+paz)?|do dia)\b|"
    r"ora[çc][aã]o (?:para seu lar|poderosa)\b|"
    r"novena\s*:"
    r")",
    re.IGNORECASE,
)

_BANNED_CLICHE_RE = re.compile(
    r"(?:"
    r"^\s*(?:antes de (?:seguir|continuar)|n[aã]o continue seu dia sem ouvir)\b|"
    r"\bdeus tem um recado para voc[eê]\b|"
    r"^\s*leia antes de dormir\b|"
    r"\buma palavra para seu cora[çc][aã]o\b"
    r")",
    re.IGNORECASE,
)


def _sanitize_hook_title(hook: str | None, default_fallback: str) -> str:
    """Garante gancho curto (<= 42 chars), sem duração, sem clichês, sem rótulos frios nem spam em CAIXA ALTA."""
    if not hook:
        return default_fallback
    clean = hook.strip(' "\'“”«»')
    if not clean:
        return default_fallback
    # Se mencionar segundos ou minutos, descarta para evitar inconsistência de duração
    if re.search(r"\b\d+\s*(?:segundos?|seg|minutos?|min)\b", clean, re.IGNORECASE):
        log.info(f"Gancho descartado por conter referência de tempo ('{clean}'). Usando fallback: '{default_fallback}'")
        return default_fallback
    if _BANNED_CLICHE_RE.search(clean):
        log.info(f"Gancho descartado por clichê proibido ('{clean}'). Usando fallback: '{default_fallback}'")
        return default_fallback
    if _COLD_LABEL_HOOK_RE.search(clean):
        log.info(f"Gancho descartado por rótulo genérico ('{clean}'). Usando fallback: '{default_fallback}'")
        return default_fallback
    all_caps_words = re.findall(r"\b[A-ZÀ-Ý]{3,}\b", clean)
    if len(all_caps_words) > 2:
        log.info(f"Gancho descartado por excesso de CAIXA ALTA ('{clean}'). Usando fallback: '{default_fallback}'")
        return default_fallback
    return clean if len(clean) <= 42 else default_fallback


def _extract_short_gospel_ref(reference: str) -> str:
    m = re.search(r"\(([1-3]?\s*[A-Za-zÀ-ÿ]+\s*\d+)", reference or "")
    if m:
        return re.sub(r"\s+", " ", m.group(1)).strip()
    m2 = re.search(r"\b([1-3]?\s*[A-Za-zÀ-ÿ]{2,}\s*\d+)\b", reference or "")
    return re.sub(r"\s+", " ", m2.group(1)).strip() if m2 else ""


def _verse_default_hook(reference: str, theme: str = "general") -> str:
    short_vref = _extract_short_gospel_ref(reference) or reference.strip()[:16]
    if theme in ("midday", "cansaco"):
        return f"{short_vref}: força para não desistir"[:40]
    return f"{short_vref}: paz contra a angústia"[:40]


def _extract_short_prayer_label(clean_title: str, is_psalm: bool) -> str:
    if is_psalm:
        m_num = re.search(r"(?:salmos?|sl)\s*(\d+)", clean_title or "", re.IGNORECASE)
        return f"Salmo {m_num.group(1)}" if m_num else "Salmo do Dia"
    base = re.sub(r"\s*\([^)]*\)", "", clean_title or "").strip()
    if len(base) <= 18:
        return base or "Oração"
    words = base.split()
    out = ""
    for w in words:
        cand = f"{out} {w}".strip()
        if len(cand) > 18:
            break
        out = cand
    return out or base[:18].strip()


def format_verse_groq(reference: str, text: str, theme: str = "general") -> dict | None:
    """Fallback usando Groq Cloud API."""
    import os
    from dotenv import load_dotenv
    from config.settings import ROOT_DIR
    load_dotenv(ROOT_DIR / ".env", override=True)

    api_key = os.getenv("GROQ_API_KEY") or GROQ_API_KEY
    model_name = os.getenv("GROQ_MODEL") or GROQ_MODEL or "openai/gpt-oss-120b"

    if not api_key:
        log.warning("GROQ_API_KEY não configurada no .env.")
        return None

    prompt = _build_prompt(reference, text, theme=theme)
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": model_name,
        "messages": [
            {"role": "system", "content": "Você é um assistente especialista que responde exclusivamente em formato json válido, sem texto adicional."},
            {"role": "user", "content": prompt}
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.7,
        "max_tokens": 1024
    }

    try:
        res = requests.post(url, headers=headers, json=payload, timeout=25)
        if res.status_code != 200:
            log.warning(f"Groq API retornou status {res.status_code}: {res.text[:200]}")
            res.raise_for_status()

        data = res.json()
        content = data["choices"][0]["message"]["content"].strip()
        result = json.loads(content)

        if not all(k in result for k in ("formatted_text", "hashtags", "visual_prompt")):
            log.warning("Chaves ausentes no JSON da Groq.")
            return None

        result["hashtags"] = [
            tag.lstrip("#").strip()
            for tag in result["hashtags"]
            if isinstance(tag, str) and tag.strip()
        ]

        hook = result.get("hook_title", "")
        result["hook_title"] = _sanitize_hook_title(hook, _verse_default_hook(reference, theme))

        # Fidelidade bíblica absoluta: o texto bíblico nunca é alterado por paráfrase
        result["formatted_text"] = f"{text.strip()}\n\n— {reference.strip()}"

        log.info(f"Formatado com sucesso via Groq ({model_name}): {reference} ({len(result['hashtags'])} hashtags)")
        return result
    except Exception as exc:
        log.error(f"Erro na Groq API: {exc}")
        return None

def format_verse(reference: str, text: str, theme: str = "general") -> dict | None:
    # 1. Tenta Gemini Flash primeiro
    try:
        _configure_genai()
        prompt = _build_prompt(reference, text, theme=theme)
        model = genai.GenerativeModel(GEMINI_MODEL)
        generation_config = {
            "temperature": 0.7,
            "max_output_tokens": 2048,
            "response_mime_type": "application/json",
        }

        response = model.generate_content(
            prompt,
            generation_config=generation_config,
            request_options={"timeout": 6.0}
        )
        raw = response.text.strip()
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)

        result = json.loads(raw)
        if all(k in result for k in ("formatted_text", "hashtags", "visual_prompt")):
            result["hashtags"] = [
                tag.lstrip("#").strip()
                for tag in result["hashtags"]
                if isinstance(tag, str) and tag.strip()
            ]
            hook = result.get("hook_title", "")
            result["hook_title"] = _sanitize_hook_title(hook, _verse_default_hook(reference, theme))
            # Fidelidade bíblica absoluta: o texto bíblico nunca é alterado por paráfrase
            result["formatted_text"] = f"{text.strip()}\n\n— {reference.strip()}"
            log.info(f"Formatado via Gemini: {reference} ({len(result['hashtags'])} hashtags, hook: {result['hook_title']})")
            return result
        else:
            log.warning("Chaves ausentes no retorno do Gemini.")
    except Exception as exc:
        log.warning(f"Gemini falhou ({exc}). Acionando IA de backup Groq...")

    # 2. Fallback automático: Groq Cloud (Llama 3)
    groq_result = format_verse_groq(reference, text, theme=theme)
    if groq_result:
        return groq_result

    log.error("Todas as APIs de IA falharam (Gemini e Groq). Usando template local.")
    return None


def format_saint_post(reference: str, text: str, saint_metadata: dict | None = None, is_eve: bool = True) -> dict:
    """
    Formata publicação dedicada ao 'Santo do Dia'.
    Se is_eve=True (publicação na véspera às 20:30), a legenda convida os fiéis para
    a celebração do dia seguinte (ex: 'Amanhã, 15 de Outubro, celebramos...').
    """
    saint = saint_metadata or {}
    saint_name = saint.get("name") or reference.split("(")[0].strip()
    saint_title = saint.get("title", "Intercessor da Fé")
    history_ctx = saint.get("history", "")
    prayer_ctx = saint.get("prayer", "")
    date_str = saint.get("date_str", "")
    if not date_str:
        date_match = re.search(r"\((\d{1,2}/\d{1,2})\)", reference)
        if date_match:
            date_str = date_match.group(1)

    eve_instruction = (
        f"Este post celebra a memória litúrgica de {saint_name} ({date_str}). A introdução da legenda deve saudar os devotos celebrando {saint_name} ({date_str}) de forma atemporal e reverente (ex: '🕊️ Santo do Dia: {saint_name} ({date_str}) — Celebramos a memória litúrgica...'), preparando o coração para a oração e a bênção. Evite palavras restritivas como 'amanhã' para que a publicação seja perfeita tanto na vigília noturna (YouTube/TikTok) quanto na manhã litúrgica (Instagram)."
        if date_str else
        f"Este post celebra a memória litúrgica de {saint_name}."
    )

    # Monta prompt especializado para redes sociais
    prompt = f"""Você é um especialista em conteúdo católico devocional e historiador para Instagram Reels, TikTok e Kwai.
Crie um post completo para a memória litúrgica do Santo do Dia:
Santo: {saint_name}
Data Litúrgica: {date_str}
Título/Epíteto: {saint_title}
Citação/Lema: {text}
Contexto Histórico e Biografia: {history_ctx}
Oração Tradicional: {prayer_ctx}
Instrução Temporal: {eve_instruction}

OBJETIVO CRÍTICO DA LEGENDA (CAPTION):
A legenda DEVE ser primordialmente focada em CONTAR A HISTÓRIA DE VIDA DE {saint_name} de forma rica, inspiradora e detalhada, narrando sua origem, vocação, testemunho, milagres ou atos de santidade e legado de fé, utilizando como base as informações do Contexto Histórico acima.

Estrutura OBRIGATÓRIA da chave "caption":
1) Título marcante de abertura:
🕊️ Santo do Dia: {saint_name} ({date_str}) — {saint_title}

2) A História de {saint_name} (seção principal da legenda):
Contar com riqueza de detalhes a trajetória de vida, feitos históricos e santidade de {saint_name} (2 a 3 parágrafos envolventes e inspiradores).

3) Oração de Intercessão:
Oração solene dedicada a {saint_name} terminando com Amém.

4) Chamada de Fé (CTA):
"Peça a intercessão de {saint_name}: escreva nos comentários a sua intenção ou o nome de quem você coloca em oração, deixe seu Amém e siga nosso perfil! 🙏✨"

5) Bloco de hashtags no final.

{_variety_rule_block()}

Retorne EXCLUSIVAMENTE um objeto JSON estrito com exatamente as seguintes chaves:
{{
  "hook_title": "Gancho magnético de 4 a 7 palavras (MÁXIMO 38 caracteres, sem TUDO MAIÚSCULO). DEVE conter o nome do santo ('{saint_name}') e um conflito/risco concreto (ex: 'Por que {saint_name} arriscou tudo?', 'O segredo que guiou {saint_name}'). NUNCA use 'SANTO DO DIA' nem mencione duração.",
  "card_text": "{text}\\n\\n— {saint_name}",
  "caption": "Texto completo da legenda seguindo rigorosamente a estrutura acima, narrando a história de vida do santo com profundidade e reverência.",
  "hashtags": ["santododia", "fe", "oracao", "catolicismo", "igrejacatolica", "reelsbrasil", "devocional"],
  "visual_prompt": "Cinematic sacred and reverent scene of {saint_name}, warm golden divine light rays, sacred art style, peaceful and majestic holy atmosphere, serene church architecture or soft clouds with subtle halo illumination, no text, no modern objects, 8k resolution"
}}"""

    saint_short = saint_name.strip()
    if len(saint_short) > 19:
        tokens = saint_short.split()
        saint_short = f"{tokens[0]} {tokens[-1]}" if len(tokens) >= 2 else saint_short[:19]
    if len(saint_short) > 19:
        saint_short = saint_short[:19].strip()
    saint_default_hook = f"Por que {saint_short} arriscou tudo?"
    if len(saint_default_hook) > 40:
        saint_default_hook = f"A força de {saint_short} na dor"[:40]

    # 1. Tenta Gemini Flash
    try:
        _configure_genai()
        model = genai.GenerativeModel(GEMINI_MODEL)
        generation_config = {
            "temperature": 0.6,
            "max_output_tokens": 2048,
            "response_mime_type": "application/json",
        }
        res = model.generate_content(
            prompt,
            generation_config=generation_config,
            request_options={"timeout": 10.0}
        )
        raw = res.text.strip()
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
        data = json.loads(raw)

        if data.get("caption") and data.get("visual_prompt"):
            hashtags = [
                tag.lstrip("#").strip()
                for tag in data.get("hashtags", [])
                if isinstance(tag, str) and tag.strip()
            ]
            card_txt = f"{text.strip()}\n\n— {saint_name}"
            final_hook = _sanitize_hook_title(data.get("hook_title", ""), saint_default_hook)
            log.info(f"Post do Santo do Dia ({saint_name}) formatado com sucesso via Gemini (hook: {final_hook}).")
            return {
                "hook_title": final_hook,
                "formatted_text": card_txt,
                "caption": data["caption"].strip(),
                "hashtags": hashtags,
                "visual_prompt": data["visual_prompt"].strip()
            }
    except Exception as exc:
        log.warning(f"Falha ao formatar Santo do Dia via Gemini ({exc}). Tentando Groq...")

    # 2. Tenta Groq Fallback
    try:
        from config.settings import GROQ_API_KEY, GROQ_MODEL
        if GROQ_API_KEY:
            res_groq = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"},
                json={
                    "model": GROQ_MODEL or "llama-3.1-8b-instant",
                    "messages": [
                        {"role": "system", "content": "Responda exclusivamente em formato JSON estrito."},
                        {"role": "user", "content": prompt},
                    ],
                    "response_format": {"type": "json_object"},
                    "temperature": 0.3,
                },
                timeout=12,
            )
            if res_groq.ok:
                data_g = json.loads(res_groq.json()["choices"][0]["message"]["content"])
                if data_g.get("caption") and data_g.get("visual_prompt"):
                    hashtags = [
                        tag.lstrip("#").strip()
                        for tag in data_g.get("hashtags", [])
                        if isinstance(tag, str) and tag.strip()
                    ]
                    final_hook = _sanitize_hook_title(data_g.get("hook_title", ""), saint_default_hook)
                    log.info(f"Post do Santo do Dia ({saint_name}) formatado com sucesso via Groq (hook: {final_hook}).")
                    return {
                        "hook_title": final_hook,
                        "formatted_text": f"{text.strip()}\n\n— {saint_name}",
                        "caption": data_g["caption"].strip(),
                        "hashtags": hashtags,
                        "visual_prompt": data_g["visual_prompt"].strip()
                    }
    except Exception as exc:
        log.warning(f"Falha ao formatar Santo do Dia via Groq ({exc}). Usando template determinístico...")

    # 3. Fallback determinístico de alta fidelidade contando a história do santo
    clean_saint_tag = re.sub(r"[^a-zA-Z0-9]", "", saint_name.lower())
    hashtags = [
        "santododia", clean_saint_tag, "catolicismo", "oracao", "fe",
        "igrejacatolica", "devocional", "bencaos", "reelsbrasil", "cristao"
    ]
    tags_line = " ".join([f"#{t}" for t in hashtags])

    date_label = f"({date_str})" if date_str else ""
    header_title = f"🕊️ Santo do Dia: {saint_name} {date_label}".strip()
    intro_lead = f"Hoje a Igreja celebra com profunda reverência o testemunho de fé e a santidade de {saint_name}."

    history_text = history_ctx or f"{intro_lead} Um luminoso exemplo de virtude, fidelidade ao Evangelho e entrega total a Deus."
    prayer_text = prayer_ctx or f"Ó Deus, que nos destes em {saint_name} um exemplo admirável de fé e caridade, concedei-nos por sua intercessão a graça de permanecermos firmes na esperança. Amém."

    caption = (
        f"{header_title} — {saint_title}\n\n"
        f"📖 Conheça a história de {saint_name}:\n\n"
        f"{history_text}\n\n"
        f"🙏 Oração de Intercessão:\n"
        f"\"{prayer_text}\"\n\n"
        f"Peça a intercessão de {saint_name}: escreva nos comentários a sua intenção ou o nome de quem você coloca em oração, deixe seu Amém e siga nosso perfil! 🙏✨\n\n"
        f"{tags_line}"
    )

    card_text = f"{text.strip()}\n\n— {saint_name}"
    visual_prompt = (
        f"Cinematic sacred art of {saint_name}, holy golden celestial rays, ethereal reverent atmosphere, "
        f"divine light, peaceful and sacred ambiance, baroque oil painting masterpiece, no modern elements"
    )

    log.info(f"Usando template de alta fidelidade para Santo do Dia ({saint_name}).")
    return {
        "hook_title": saint_default_hook,
        "formatted_text": card_text,
        "caption": caption,
        "hashtags": hashtags,
        "visual_prompt": visual_prompt
    }


def format_gospel_post(reference: str, text: str, celebration: str = "") -> dict:
    """
    Formata o Evangelho do Dia para publicação em vídeo/carrossel.
    Garante fidelidade 100% ao texto do Evangelho e gera reflexão pastoral/homilia concisa.
    Extrai o 'key_passage' para exibição visual nítida e narração dinâmica (50-65s) para Reels/Shorts.
    """
    # Limpa referência para evitar duplicações como 'Evangelho (Evangelho (Lc 12...))'
    m_inner = re.search(r"\(([^)]+)\)", reference)
    clean_ref = m_inner.group(1).strip() if m_inner else reference.strip()
    clean_ref = re.sub(r"\s*-\s*\d{1,2}/\d{1,2}", "", clean_ref).strip()

    prompt = f"""Você é um teólogo e liturgista católico especialista em redes sociais cristãs (Instagram Reels, TikTok e Kwai).
Abaixo está o Evangelho Oficial do Dia proclamado pela Igreja Católica:
Celebração Litúrgica: {celebration}
Referência Bíblica: {clean_ref}
Texto Sagrado:
{text}

REGRA CRÍTICA INEGOCIÁVEL:
NUNCA altere ou parafraseie o texto bíblico do Evangelho.

{_variety_rule_block()}

Gere um objeto JSON estrito com as seguintes chaves:
{{
  "hook_title": "Gancho magnético de 4 a 7 palavras (MÁXIMO 38 caracteres, sem TUDO MAIÚSCULO). DEVE citar Jesus ou a referência '{clean_ref}' + risco/urgência concreta (ex: 'O aviso de Jesus em Lc 21 hoje', 'Quando o medo bate, Jesus diz isto'). NUNCA mencione duração nem use 'O Evangelho do Dia', 'Palavra de Salvação', 'Evangelho de Hoje' ou 'Antes de seguir'.",
  "key_passage": "O trecho ou versículo central mais impactante do Evangelho lido (2 a 4 versículos exatos, cópia 100% fiel do texto acima, sem alterar nenhuma palavra, máximo 300 caracteres) para ser exibido na tela do vídeo.",
  "homily_reflection": "Uma reflexão pastoral/homilia concisa e profunda de 1 parágrafo (máximo 200 caracteres) aplicando a mensagem de Jesus para a vida diária dos fiéis hoje.",
  "caption": "Legenda completa para redes sociais contendo: 1) Título solene '📖 Evangelho do Dia — {clean_ref}'; 2) Celebração se houver; 3) Texto completo do Evangelho; 4) Reflexão pastoral/homilia; 5) Chamada devocional ('Qual parte deste Evangelho mais falou com você hoje? Comente abaixo, deixe seu Amém e siga para o Evangelho diário! 🙏'); 6) Bloco de hashtags católicas.",
  "hashtags": ["evangelhododia", "palavradosenhor", "liturgiadiaria", "catolicismo", "fe", "evangelho", "reelsbrasil", "cristao", "bencaos"],
  "visual_prompt": "Descrição cinematográfica em inglês (15 a 25 palavras) da cena bíblica ESPECÍFICA deste Evangelho (ex se for mar/pesca: 'Ancient wooden boat on Sea of Galilee, dramatic golden sunrise, peaceful calm waters, 8k'; se for semeadura: 'Biblical farmer sowing seeds over sunlit golden hills of Judea, warm morning rays'; se for cura/compaixão: 'Compassionate Christ surrounded by reverent followers on rocky mountain path at dusk'). NUNCA use 'holy bible on altar' ou cenas genéricas repetitivas."
}}"""

    short_gospel_ref = _extract_short_gospel_ref(clean_ref)
    gospel_default_hook = (
        f"O aviso de Jesus em {short_gospel_ref} hoje"
        if short_gospel_ref and len(f"O aviso de Jesus em {short_gospel_ref} hoje") <= 40
        else "O aviso de Jesus que muda seu dia"
    )

    # 1. Tenta Gemini
    try:
        _configure_genai()
        model = genai.GenerativeModel(GEMINI_MODEL)
        res = model.generate_content(
            prompt,
            generation_config={"temperature": 0.5, "response_mime_type": "application/json"},
            request_options={"timeout": 8.0}
        )
        raw = res.text.strip()
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
        data = json.loads(raw)
        if data.get("caption") and data.get("hook_title"):
            hashtags = [t.lstrip("#").strip() for t in data.get("hashtags", []) if isinstance(t, str) and t.strip()]
            key_p = data.get("key_passage", "").strip() or text.strip()[:300]
            final_ghook = _sanitize_hook_title(data["hook_title"], gospel_default_hook)
            if any(k in final_ghook.lower() for k in ("evangelho do dia", "palavra de salvação")):
                final_ghook = gospel_default_hook
            return {
                "hook_title": final_ghook,
                "formatted_text": f"{text.strip()}\n\n— {clean_ref}",
                "key_passage": key_p,
                "homily_reflection": data.get("homily_reflection", "").strip(),
                "caption": data["caption"].strip(),
                "hashtags": hashtags,
                "visual_prompt": data.get("visual_prompt", f"Serene biblical landscape in Galilee at golden hour dawn, divine sunbeams, {clean_ref}")
            }
    except Exception as exc:
        log.warning(f"Falha ao formatar Evangelho via Gemini ({exc}). Tentando Groq...")

    # 2. Tenta Groq
    try:
        if GROQ_API_KEY:
            res = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"},
                json={
                    "model": GROQ_MODEL or "llama-3.1-8b-instant",
                    "messages": [
                        {"role": "system", "content": "Responda exclusivamente JSON estrito."},
                        {"role": "user", "content": prompt}
                    ],
                    "response_format": {"type": "json_object"},
                    "temperature": 0.3
                },
                timeout=12
            )
            if res.ok:
                data = json.loads(res.json()["choices"][0]["message"]["content"])
                if data.get("caption") and data.get("hook_title"):
                    hashtags = [t.lstrip("#").strip() for t in data.get("hashtags", []) if isinstance(t, str) and t.strip()]
                    key_p = data.get("key_passage", "").strip() or text.strip()[:300]
                    final_ghook = _sanitize_hook_title(data["hook_title"], gospel_default_hook)
                    if any(k in final_ghook.lower() for k in ("evangelho do dia", "palavra de salvação")):
                        final_ghook = gospel_default_hook
                    return {
                        "hook_title": final_ghook,
                        "formatted_text": f"{text.strip()}\n\n— {clean_ref}",
                        "key_passage": key_p,
                        "homily_reflection": data.get("homily_reflection", "").strip(),
                        "caption": data["caption"].strip(),
                        "hashtags": hashtags,
                        "visual_prompt": data.get("visual_prompt", f"Serene biblical landscape in Galilee at golden hour dawn, divine sunbeams, {clean_ref}")
                    }
    except Exception as exc:
        log.warning(f"Falha ao formatar Evangelho via Groq ({exc}).")

    # 3. Fallback determinístico contextualizado
    clean_text = text.strip()
    sentences = [s.strip() for s in re.split(r"(?<=[.?!])\s+", clean_text) if s.strip()]
    key_fallback = " ".join(sentences[:2]) if len(sentences) >= 2 else clean_text[:280]
    celebration_line = f"✨ {celebration}\n\n" if celebration else ""
    caption = (
        f"📖 Evangelho do Dia — {clean_ref}\n"
        f"{celebration_line}"
        f"\"{clean_text}\"\n\n"
        f"🙏 Reflexão: A Palavra do Senhor nos convida a manter o coração vigilante e acolher a Sua misericórdia no dia a dia.\n\n"
        f"Qual parte deste Evangelho mais falou com você hoje? Comente abaixo, deixe seu \"Amém\" e siga para o Evangelho diário! 🙏\n\n"
        f"#evangelhododia #liturgiadiaria #fe #jesus #palavradedeus #catolicismo #reelsbrasil"
    )

    v_prompt_fallback = "Serene biblical landscape in Galilee at golden hour dawn, divine sunbeams"
    low_t = clean_text.lower()
    if any(k in low_t for k in ("mar", "barco", "pesca", "peixe", "vento", "tempestade")):
        v_prompt_fallback = "Ancient wooden boat on tranquil Sea of Galilee, radiant morning sunrise, celestial peace"
    elif any(k in low_t for k in ("semente", "trigo", "campo", "terra", "fruto", "planta")):
        v_prompt_fallback = "Golden wheat field in ancient Judea swaying gently under celestial dawn light"
    elif any(k in low_t for k in ("ceg", "cur", "lepr", "enferm", "mão")):
        v_prompt_fallback = "Sacred scene of divine compassion and healing, golden celestial aura of peace"
    elif any(k in low_t for k in ("monte", "oliva", "orou", "montanha")):
        v_prompt_fallback = "Majestic Mount of Olives under dramatic starry sky, gentle moonlight and prayer"
    elif any(k in low_t for k in ("pão", "vinho", "ceia", "banquete")):
        v_prompt_fallback = "Ancient reverent supper table with bread and chalice, warm holy candlelight"

    return {
        "hook_title": gospel_default_hook,
        "formatted_text": f"{clean_text}\n\n— {clean_ref}",
        "key_passage": key_fallback,
        "homily_reflection": "A Palavra do Senhor nos convida a manter o coração vigilante e acolher a Sua misericórdia hoje.",
        "caption": caption,
        "hashtags": ["evangelhododia", "liturgiadiaria", "fe", "jesus", "palavradedeus", "catolicismo"],
        "visual_prompt": f"{v_prompt_fallback}, {clean_ref}"
    }


def format_community_prayer_post(comments_list: list[dict[str, Any]]) -> dict:
    """
    Formata uma publicação de Oração Comunitária baseada nos pedidos e nomes de seguidores reais.
    """
    authors = []
    for c in comments_list:
        name = (c.get("author_name") or "").strip()
        # Limpa @ ou caracteres estranhos
        name = re.sub(r"^@+", "", name).strip()
        if name and name not in authors and len(name) <= 25:
            authors.append(name)

    names_str = ", ".join(authors[:6]) if authors else "nossa comunidade e famílias"

    prompt = f"""Você é um sacerdote/pastor dedicando um momento especial de intercessão e oração pelos inscritos da página.
Nomes de inscritos que pediram oração recentemente: {names_str}.

Gere um objeto JSON estrito com:
{{
  "hook_title": "ORAÇÃO PELOS NOSSOS IRMÃOS",
  "prayer_text": "Oração solene de intercessão e súplica a Deus abençoando nominalmente os irmãos ({names_str}) e todas as famílias da nossa comunidade (máximo 4 linhas devocionais com Amém).",
  "caption": "Legenda afetuosa e inspiradora mencionando que estivemos em oração pelas intenções de {names_str} e de todos os inscritos. Convide os seguidores a deixarem seus novos pedidos nos comentários. Termine com hashtags de oração e fé.",
  "hashtags": ["oracaododia", "intercessao", "comunidadedefe", "oracao", "familia", "fe", "reelsbrasil", "amigosdedeus"],
  "visual_prompt": "Warm candle glowing softly in peaceful sanctuary, hands united in prayer, divine golden ambient light, peaceful and sacred"
}}"""

    # 1. Tenta Gemini
    try:
        _configure_genai()
        model = genai.GenerativeModel(GEMINI_MODEL)
        res = model.generate_content(
            prompt,
            generation_config={"temperature": 0.6, "response_mime_type": "application/json"},
            request_options={"timeout": 7.0}
        )
        data = json.loads(res.text.strip())
        if data.get("prayer_text") and data.get("caption"):
            hashtags = [t.lstrip("#").strip() for t in data.get("hashtags", []) if isinstance(t, str) and t.strip()]
            return {
                "hook_title": "ORAÇÃO PELOS NOSSOS IRMÃOS",
                "formatted_text": f"{data['prayer_text'].strip()}\n\n— Intenções de {names_str}",
                "caption": data["caption"].strip(),
                "hashtags": hashtags,
                "visual_prompt": data.get("visual_prompt", "Warm candle glowing softly in peaceful sanctuary")
            }
    except Exception as exc:
        log.warning(f"Falha ao formatar oração comunitária via Gemini ({exc}).")

    fallback_prayer = (
        f"Senhor Jesus, nós colocamos em Vossas mãos as vidas, lares e aflições de {names_str} "
        f"e de todos os nossos irmãos que nos acompanham. Que a Tua paz repouse sobre cada família e que nenhuma lágrima "
        f"seja em vão. Derrama Tuas bênçãos e dá-nos a vitória pela fé. Amém."
    )
    caption = (
        f"🙏 Momento de Oração Comunitária pelos Nossos Irmãos\n\n"
        f"Hoje nossa oração sobe aos Céus de modo especial por: {names_str} e por todas as intenções do nosso canal.\n\n"
        f"\"{fallback_prayer}\"\n\n"
        f"Deixe o seu nome e seu pedido de oração nos comentários! Estaremos rezando por você na próxima oração comunitária. 🙏✨\n\n"
        f"#oracaododia #intercessao #fe #deuscuidadenois #oracao #comunidadedefe #reelsbrasil"
    )
    return {
        "hook_title": "ORAÇÃO PELOS NOSSOS IRMÃOS",
        "formatted_text": f"{fallback_prayer}\n\n— Intenções da Comunidade",
        "caption": caption,
        "hashtags": ["oracaododia", "intercessao", "fe", "oracao", "comunidadedefe"],
        "visual_prompt": "Warm candle glowing softly in peaceful sanctuary, hands united in prayer"
    }


def format_novena_post(novena_meta: dict[str, Any]) -> dict:
    """
    Formata publicação seriada de Novena Litúrgica (Dia 1 a 9).
    """
    saint_name = novena_meta.get("saint_name", "Santo Intercessor")
    novena_day = novena_meta.get("novena_day", 1)
    total_days = novena_meta.get("total_days", 9)
    feast_date = novena_meta.get("feast_date", "")
    feast_title = novena_meta.get("feast_title", "Memória Solene")
    s_data = novena_meta.get("saint_data", {})
    prayer_text = s_data.get("prayer", "")
    history_ctx = s_data.get("history", "")

    clean_saint_tag = re.sub(r"[^a-zA-Z0-9]", "", saint_name.lower())
    clean_saint_tag = clean_saint_tag or "novena"

    prompt = f"""Você é um editor litúrgico católico e especialista em redes sociais devocionais.
Crie um post para a Novena Litúrgica:
Santo: {saint_name}
Dia da Novena: {novena_day}º Dia de {total_days}
Festa Solene em: {feast_date} ({feast_title})
Oração Tradicional: {prayer_text}
Contexto Histórico: {history_ctx}

ESTRUTURA OBRIGATÓRIA DA LEGENDA:
1) Título marcante: 🕊️ Novena de {saint_name} — {novena_day}º Dia (Festa em {feast_date})
2) Meditação do Dia: 1 parágrafo profundo sobre a virtude a ser praticada neste {novena_day}º dia (ex: fé, perseverança, confiança, caridade) à luz do testemunho de {saint_name}.
3) Oração Oficial da Novena: Prece fervorosa clamando a intercessão de {saint_name}.
4) Chamada Devocional (CTA): "Comente 'Eu Creio' e escreva sua intenção neste {novena_day}º Dia! Reze conosco até a grande festa em {feast_date}. Compartilhe com sua família! 🙏✨"
5) Hashtags no final.

Retorne EXCLUSIVAMENTE um JSON estrito:
{{
  "hook_title": "Gancho magnético de 4 a 7 palavras (MÁXIMO 38 caracteres, sem TUDO MAIÚSCULO). DEVE conter '{novena_day}º dia' e o nome de {saint_name} com promessa de perseverança (ex: '{novena_day}º dia de {saint_name}: não desista'). NUNCA use 'NOVENA: {novena_day}º DIA' nem mencione duração.",
  "card_text": "Oração do {novena_day}º Dia\\n\\n{prayer_text}\\n\\n— Festa em {feast_date}",
  "caption": "Legenda completa formatada conforme estrutura acima.",
  "hashtags": ["novena", "{clean_saint_tag}", "fe", "oracao", "santododia", "catolicismo", "milagres", "reelsbrasil"],
  "visual_prompt": "Cinematic sacred altar with nine burning candles, reverent golden divine rays illuminating sacred statue or image of {saint_name}, peaceful church atmosphere, 8k resolution"
}}"""

    saint_n_short = saint_name.strip()[:16].strip()
    novena_default_hook = f"{novena_day}º dia: graça de {saint_n_short}"[:40]

    try:
        _configure_genai()
        model = genai.GenerativeModel(GEMINI_MODEL)
        res = model.generate_content(
            prompt,
            generation_config={"temperature": 0.6, "response_mime_type": "application/json"},
            request_options={"timeout": 8.0}
        )
        data = json.loads(res.text.strip())
        if data.get("caption") and data.get("card_text"):
            tags = [t.lstrip("#").strip() for t in data.get("hashtags", []) if isinstance(t, str) and t.strip()]
            final_h = _sanitize_hook_title(data.get("hook_title", ""), novena_default_hook)
            return {
                "hook_title": final_h,
                "formatted_text": data["card_text"].strip(),
                "caption": data["caption"].strip(),
                "hashtags": tags,
                "visual_prompt": data.get("visual_prompt", f"Cinematic sacred altar with candles, holy art of {saint_name}")
            }
    except Exception as exc:
        log.warning(f"Falha ao formatar novena via Gemini ({exc}). Tentando Groq...")

    # 2. Tenta Groq
    try:
        from config.settings import GROQ_API_KEY, GROQ_MODEL
        if GROQ_API_KEY:
            res_groq = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"},
                json={
                    "model": GROQ_MODEL or "llama-3.1-8b-instant",
                    "messages": [
                        {"role": "system", "content": "Responda exclusivamente JSON estrito."},
                        {"role": "user", "content": prompt}
                    ],
                    "response_format": {"type": "json_object"},
                    "temperature": 0.6
                },
                timeout=10
            )
            if res_groq.status_code == 200:
                data = json.loads(res_groq.json()["choices"][0]["message"]["content"])
                if data.get("card_text") and data.get("caption"):
                    tags = [t.lstrip("#").strip() for t in data.get("hashtags", []) if isinstance(t, str) and t.strip()]
                    final_h = _sanitize_hook_title(data.get("hook_title", ""), novena_default_hook)
                    return {
                        "hook_title": final_h,
                        "formatted_text": data["card_text"].strip(),
                        "caption": data["caption"].strip(),
                        "hashtags": tags,
                        "visual_prompt": data.get("visual_prompt", f"Cinematic sacred altar with candles, holy art of {saint_name}")
                    }
    except Exception as exc:
        log.warning(f"Falha ao formatar novena via Groq ({exc}). Usando fallback determinístico...")

    header = f"🕊️ Novena de {saint_name} — {novena_day}º Dia de {total_days}"
    sub = f"✨ Grande Festa em {feast_date} • {feast_title}"
    fallback_card = f"{novena_day}º Dia da Novena de {saint_name}\n\n\"{prayer_text}\"\n\n— Solenidade em {feast_date}"
    fallback_caption = (
        f"{header}\n{sub}\n\n"
        f"Hoje nos unimos em oração no {novena_day}º dia desta santa novena. Entregamos a Deus todas as causas aflitas, intenções de saúde e necessidades de nossas famílias sob a poderosa intercessão de {saint_name}.\n\n"
        f"🙏 Oração do {novena_day}º Dia:\n"
        f"\"{prayer_text}\"\n\n"
        f"Comente \"Eu creio\" e deixe seus pedidos de oração neste {novena_day}º dia da novena! Convide sua família para rezar junto até a grande festa em {feast_date}. 🙏✨\n\n"
        f"#novena #{clean_saint_tag} #fe #oracao #santododia #catolicismo #milagres #reelsbrasil"
    )
    return {
        "hook_title": novena_default_hook,
        "formatted_text": fallback_card,
        "caption": fallback_caption,
        "hashtags": ["novena", clean_saint_tag, "fe", "oracao", "santododia", "catolicismo"],
        "visual_prompt": f"Cinematic sacred scene of {saint_name}, glowing golden candles, holy sanctuary, peaceful divine light, 8k"
    }


def format_prayer_post(reference: str, text: str) -> dict:
    """
    Formata grandes orações clássicas (Salmo 91, São Bento, etc.) e Salmos Litúrgicos.
    """
    clean_title = reference.split("(")[0].strip()
    is_psalm = "salmo" in reference.lower()

    short_prayer_label = _extract_short_prayer_label(clean_title, is_psalm)
    hook_default = (
        f"{short_prayer_label}: paz para blindar seu lar"[:40]
        if is_psalm
        else f"{short_prayer_label[:15].strip()}: paz contra a angústia"
    )
    icon = "📜" if is_psalm else "🙏"

    clean_text = text.strip()
    card_text = f"{clean_text[:380].rsplit(' ', 1)[0]}...\n\n— {clean_title}" if len(clean_text) > 400 else f"{clean_text}\n\n— {clean_title}"

    prompt = f"""Você é um especialista em conteúdo bíblico e orações para redes sociais.
Formate uma publicação devocional impactante:
Título/Referência: {clean_title}
Texto da Oração/Salmo: {clean_text[:2000]}

{_variety_rule_block()}

Gere um objeto JSON estrito com:
{{
  "hook_title": "Gancho magnético de 4 a 7 palavras (MÁXIMO 38 caracteres, sem TUDO MAIÚSCULO). DEVE citar '{short_prayer_label}' + proteção do lar ou alívio imediato (ex: '{short_prayer_label}: paz contra a angústia', '{short_prayer_label}: blinde sua casa hoje'). NUNCA mencione tempo/duração, nunca use 'Leia antes de dormir', 'SALMO DE PROTEÇÃO' ou 'ORAÇÃO PARA SEU LAR'.",
  "caption": "Legenda completa com: 1) Título honroso ({icon} {clean_title}); 2) Introdução convidando para momento de paz e proteção no lar; 3) Texto da oração/salmo em destaque; 4) Bênção final e chamada para comentar o nome de quem da família quer proteger hoje, deixar Amém e seguir o perfil; 5) Bloco de hashtags.",
  "hashtags": ["oracao", "fe", "salmo", "protecaodivina", "deus", "paznolar", "catolicismo", "reelsbrasil"],
  "visual_prompt": "Descrição cinematográfica em inglês de cena bíblica ou espiritual inspirada nas metáforas específicas deste Salmo/Oração (ex: escudo de luz divina dourada protegendo o lar, anjo da guarda com asas radiantes, montanhas e refúgio na tempestade, pastagem verde serena junto a águas calmas, noite estrelada pacífica com lamparina a óleo, etc.). NUNCA use bíblia genérica sobre mesa. Sem texto, 8k."
}}"""

    try:
        _configure_genai()
        model = genai.GenerativeModel(GEMINI_MODEL)
        res = model.generate_content(
            prompt,
            generation_config={"temperature": 0.6, "response_mime_type": "application/json"},
            request_options={"timeout": 8.0}
        )
        data = json.loads(res.text.strip())
        if data.get("caption"):
            tags = [t.lstrip("#").strip() for t in data.get("hashtags", []) if isinstance(t, str) and t.strip()]
            raw_h = data.get("hook_title", "")
            final_h = _sanitize_hook_title(raw_h, hook_default)
            if any(k in final_h.lower() for k in ("salmo de proteção", "oração poderosa")):
                final_h = hook_default
            return {
                "hook_title": final_h,
                "formatted_text": card_text,
                "caption": data["caption"].strip(),
                "hashtags": tags,
                "visual_prompt": data.get("visual_prompt", "Cinematic peaceful sanctuary, glowing candles, holy light")
            }
    except Exception as exc:
        log.warning(f"Falha ao formatar oração clássica via Gemini ({exc}). Tentando Groq...")

    # 2. Tenta Groq
    try:
        from config.settings import GROQ_API_KEY, GROQ_MODEL
        if GROQ_API_KEY:
            res_groq = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"},
                json={
                    "model": GROQ_MODEL or "llama-3.1-8b-instant",
                    "messages": [
                        {"role": "system", "content": "Responda exclusivamente JSON estrito."},
                        {"role": "user", "content": prompt}
                    ],
                    "response_format": {"type": "json_object"},
                    "temperature": 0.6
                },
                timeout=10
            )
            if res_groq.status_code == 200:
                data = json.loads(res_groq.json()["choices"][0]["message"]["content"])
                if data.get("caption"):
                    tags = [t.lstrip("#").strip() for t in data.get("hashtags", []) if isinstance(t, str) and t.strip()]
                    raw_h = data.get("hook_title", "")
                    final_h = _sanitize_hook_title(raw_h, hook_default)
                    if any(k in final_h.lower() for k in ("salmo de proteção", "oração poderosa")):
                        final_h = hook_default
                    return {
                        "hook_title": final_h,
                        "formatted_text": card_text,
                        "caption": data["caption"].strip(),
                        "hashtags": tags,
                        "visual_prompt": data.get("visual_prompt", "Cinematic peaceful sanctuary, glowing candles, holy light")
                    }
    except Exception as exc:
        log.warning(f"Falha ao formatar oração clássica via Groq ({exc}). Usando fallback...")

    caption = (
        f"{icon} {clean_title}\n\n"
        f"Faça uma pausa e receba esta palavra de proteção e refúgio para o seu coração e para a sua casa.\n\n"
        f"\"{clean_text}\"\n\n"
        f"Que a paz do Senhor guarde a sua mente e a sua família hoje e sempre. Escreva nos comentários o nome de quem da sua família você coloca sob esta proteção hoje, deixe seu \"Amém\" e siga para a oração da noite! 🙏🕊️\n\n"
        f"#oracao #salmododia #protecaodivina #fe #deus #paz #catolicismo #reelsbrasil"
    )
    v_prompt_fallback = "Majestic biblical landscape of divine shelter and refuge at dawn, golden heavenly sunbeams, sacred peace"
    low_t = (clean_title + " " + clean_text).lower()
    if any(k in low_t for k in ("pastor", "rebanho", "águas", "verde", "vale")):
        v_prompt_fallback = "Lush green biblical pasture with tranquil still waters under divine golden dawn light, eternal peace"
    elif any(k in low_t for k in ("anjo", "guard", "asas", "proteg", "praga", "91")):
        v_prompt_fallback = "Radiant celestial guardian angel with luminous feathered wings shielding a peaceful home from shadows, holy aura"
    elif any(k in low_t for k in ("rocha", "fortaleza", "refúgio", "escudo", "torre", "blind")):
        v_prompt_fallback = "Ancient majestic stone fortress on mountain peak under golden rays of divine heavenly light, celestial shield of light"
    elif any(k in low_t for k in ("noite", "dormir", "sono", "trevas", "amanhecer")):
        v_prompt_fallback = "Peaceful starry biblical night over tranquil Galilee hills, warm ancient oil lamp glowing with divine serenity"
    elif any(k in low_t for k in ("bento", "cruz", "mal", "inimigo")):
        v_prompt_fallback = "Ancient reverent monastery courtyard with historic stone cross bathed in heavenly morning rays"

    return {
        "hook_title": hook_default,
        "formatted_text": card_text,
        "caption": caption,
        "hashtags": ["oracao", "fe", "salmododia", "protecaodivina", "paz", "deus"],
        "visual_prompt": f"{v_prompt_fallback}, {clean_title}"
    }


def append_source_attribution(
    caption: str,
    source: str,
    translation: str = "",
    formatted_text: str = "",
    hashtags: list[str] | None = None,
) -> str:
    """Anexa atribuição de fonte/licença na legenda para conformidade autoral."""
    src = (source or "").strip().lower()
    if src not in ("bible", "bible_api", "gospel", "psalm"):
        return (caption or "").strip()

    base = (caption or "").strip()
    if not base:
        tags_str = " ".join(f"#{t.lstrip('#')}" for t in (hashtags or []) if isinstance(t, str) and t.strip())
        base = f"{(formatted_text or '').strip()}\n\n{tags_str}".strip()

    attr = (translation or "").strip() or "Bíblia Livre (CC BY 3.0 BR)"
    lines_to_add: list[str] = []
    if "texto bíblico:" not in base.lower() and attr.lower() not in base.lower():
        lines_to_add.append(f"📖 Texto bíblico: {attr}")
    if src in ("gospel", "psalm") and LITURGY_OFFICIAL_URL not in base:
        lines_to_add.append(f"✝️ Liturgia do dia: {LITURGY_OFFICIAL_URL}")

    if not lines_to_add:
        return base
    return f"{base}\n\n" + "\n".join(lines_to_add)


def append_ai_disclosure(caption: str, enabled: bool | None = None) -> str:
    """Adiciona aviso transparente de conteúdo gerado com auxílio de IA."""
    should_add = AI_CONTENT_DISCLOSURE if enabled is None else enabled
    base = (caption or "").strip()
    if not should_add or not base:
        return base
    low = base.lower()
    if any(marker in low for marker in ("auxílio de ia", "gerado por ia", "gerado com ia", "#ia")):
        return base
    return f"{base}\n\n🤖 Conteúdo gerado com auxílio de IA. #IA"


def format_gospel_devotional_post(reference: str, text: str, slot: str = "morning") -> dict:
    """Formata publicação para o canal Evangélico / Gospel (Café com Deus / Pílula de Fé / Salmo da Noite).
    Garante fidelidade 100% à Escritura e tom pastoral evangélico de esperança e fé em Jesus.
    """
    slot_clean = (slot or "morning").lower().strip()
    if slot_clean == "morning":
        slot_label = "Café com Deus | Palavra Matinal"
        slot_focus = "força, coragem para o novo dia, vitória e direção do Espírito Santo"
        default_hook = f"{reference.strip()}: bênção para seu dia"[:38]
    elif slot_clean == "evening":
        slot_label = "Oração da Noite & Salmo de Paz"
        slot_focus = "descanso, paz profunda, entrega dos fardos a Deus e alívio da mente"
        default_hook = f"{reference.strip()}: paz para sua noite"[:38]
    else:
        slot_label = "Pílula de Fé & Cura"
        slot_focus = "cura da ansiedade, perseverança, providência divina e fortalecimento do lar"
        default_hook = f"{reference.strip()}: Deus age na sua causa"[:38]

    prompt = f"""Você é um pastor e comunicador cristão evangélico especialista em retenção para redes sociais (Instagram Reels, TikTok e Shorts).
Formate a seguinte passagem bíblica para o público ({slot_label}) aplicando rigorosamente a técnica de retenção em 3 atos:
Ato 1 (0-4s): Gancho magnético + quebra de padrão tocando em uma dor humana real.
Ato 2 (4-16s): Versículo Sagrado com aplicação direta de fé e esperança em Cristo.
Ato 3 (16-25s): Micro-oração pessoal + Chamada de Fé para comentar 'Amém' e SALVAR o vídeo.

Referência Bíblica: {reference}
Texto Sagrado da Bíblia:
{text}

Foco temático do horário: {slot_focus}

REGRA CRÍTICA INEGOCIÁVEL:
NUNCA altere ou parafraseie o texto bíblico fornecido.

{_variety_rule_block()}

Gere um objeto JSON estrito com exatamente as seguintes chaves:
{{
  "hook_title": "Gancho magnético de 4 a 7 palavras (MÁXIMO 38 caracteres, sem TUDO MAIÚSCULO). DEVE citar a referência '{reference}' e o benefício concreto de hoje (ex: '{reference}: Deus acalma seu coração', 'Antes de sair: {reference}'). NUNCA use 'Versículo do Dia', 'Deus tem um recado', nem cite duração.",
  "devotional_message": "Breve reflexão pastoral (1 parágrafo de 150 a 250 caracteres) aplicando a promessa de Jesus na vida prática hoje.",
  "prayer": "Oração de entrega sincera e curta (2 a 3 frases, máximo 180 caracteres) em primeira pessoa para a pessoa orar junto no vídeo.",
  "caption": "Legenda completa com: 1) Título '📖 {slot_label} — {reference}'; 2) Texto sagrado completo; 3) Reflexão pastoral; 4) Oração; 5) Chamada de Fé ('Se você recebe esta bênção, comente Amém e salve este vídeo para lembrar quando precisar! Siga nosso perfil para a Palavra diária. 🙏'); 6) Bloco de hashtags evangélicas.",
  "hashtags": ["jesus", "palavradedeus", "versiculododia", "fe", "deusnocomando", "cafecomdeus", "promessas", "oracaododia", "cristao", "esperanca"],
  "visual_prompt": "Cinematic 9:16 vertical background (nature, sunbeams through misty forest, serene mountain lake, starry night sky, dramatic light, peaceful atmosphere, no people, no text)."
}}"""

    try:
        _configure_genai()
        model = genai.GenerativeModel(GEMINI_MODEL)
        res = model.generate_content(
            prompt,
            generation_config={"temperature": 0.6, "response_mime_type": "application/json"},
            request_options={"timeout": 20.0}
        )
        raw = res.text.strip()
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
        data = json.loads(raw)
        if data.get("caption") and data.get("hook_title"):
            hashtags = [t.lstrip("#").strip() for t in data.get("hashtags", []) if isinstance(t, str) and t.strip()]
            final_hook = _sanitize_hook_title(data["hook_title"], default_hook)
            return {
                "hook_title": final_hook,
                "formatted_text": f"{text.strip()}\n\n— {reference.strip()}",
                "devotional_message": data.get("devotional_message", "").strip(),
                "prayer": data.get("prayer", "").strip(),
                "caption": data["caption"].strip(),
                "hashtags": hashtags,
                "visual_prompt": data.get("visual_prompt", "Serene peaceful mountain sunrise, golden sun rays, cinematic 8k, dramatic sky"),
            }
    except Exception as exc:
        log.warning(f"Gemini falhou para devocional gospel ({exc}). Usando fallback...")

    # Fallback estruturado
    tags = ["jesus", "palavradedeus", "versiculododia", "fe", "deusnocomando", "cafecomdeus", "promessas", "oracaododia", "cristao"]
    caption = (
        f"📖 {slot_label} — {reference}\n\n"
        f"\"{text.strip()}\"\n\n"
        f"Que esta palavra renove suas forças e encha seu coração de paz.\n\n"
        f"Se você recebe, digite 'Amém' e salve este vídeo para ouvir quando precisar de paz! Siga para a Palavra diária. 🙏✨\n\n"
        + " ".join(f"#{t}" for t in tags)
    )
    return {
        "hook_title": default_hook,
        "formatted_text": f"{text.strip()}\n\n— {reference.strip()}",
        "devotional_message": "Que a paz de Deus que excede todo o entendimento guarde o seu coração hoje.",
        "prayer": "Senhor Jesus, entrego em Tuas mãos o meu caminho. Guia meus passos e fortalece a minha fé. Amém.",
        "caption": caption,
        "hashtags": tags,
        "visual_prompt": "Serene mountain landscape at sunrise, golden heavenly light, calm misty valley, 8k resolution, cinematic 9:16 vertical view",
    }


def format_classic_devotional_post(item: dict, slot: str = "midday") -> dict:
    """Formata publicação para clássicos em Domínio Público (Castelo Forte / Lutero, Spurgeon, Kempis, Bunyan).
    Aplica a técnica de retenção em 3 atos:
    Ato 1 (0-4s): Gancho de curiosidade histórica + dor real presente.
    Ato 2 (4-16s): Versículo Sagrado e o princípio espiritual inabalável do clássico.
    Ato 3 (16-25s): Micro-oração e CTA duplo (comentar Amém + salvar vídeo).
    """
    author = item.get("author", "Clássicos da Fé")
    work = item.get("work", "Devocional Cristão")
    bible_ref = item.get("bible_ref", "Palavra de Deus")
    quote = item.get("quote", "")
    insight = item.get("classic_insight", "")
    hook_seed = item.get("hook_seed", f"{author}: lição de fé inabalável")
    default_hook = _sanitize_hook_title(hook_seed, f"{author}: vença o medo")

    slot_label = "Castelo Forte | Alimento Diário" if "lutero" in author.lower() or "castelo" in work.lower() else f"Clássicos da Fé | {author}"

    prompt = f"""Você é um comunicador cristão especialista em vídeos virais e retenção de alta conversão (Instagram Reels, TikTok e YouTube Shorts).
Crie um roteiro poderoso em 3 ATOS a partir desta obra clássica cristã (em domínio público):

Autor: {author}
Obra: {work}
Versículo Bíblico Base: {bible_ref}
Texto Bíblico: "{quote}"
Lição Histórica: "{insight}"

ESTRUTURA DE RETENÇÃO EM 3 ATOS (Duração alvo 22-28 segundos):
1. ATO 1 (0 a 4s): Gancho magnético de curiosidade histórica e conexão com uma dor real do público (ex: "Em 1529, cercado por crises, Lutero descobriu o segredo do Salmo 46...", "Spurgeon escreveu isto quando tudo parecia perdido...").
2. ATO 2 (4 a 16s): A verdade do Versículo Bíblico Sagrado e como ela dissipa a ansiedade e fortalece a fé hoje.
3. ATO 3 (16 a 25s): Micro-oração de entrega sincera + Chamada para comentar 'Amém' e SALVAR o vídeo.

REGRA CRÍTICA INEGOCIÁVEL:
NUNCA altere o versículo bíblico "{quote}".

Gere um JSON estrito com exatamente as seguintes chaves:
{{
  "hook_title": "Gancho magnético de 4 a 7 palavras (MÁXIMO 38 caracteres). Sugestão base: '{default_hook}'. NUNCA use caixa alta total nem 'Versículo do Dia'.",
  "devotional_message": "Reflexão pastoral profunda de 150 a 240 caracteres aplicando a verdade do clássico e da Escritura para a vida de quem está assistindo.",
  "prayer": "Micro-oração de entrega em primeira pessoa (máximo 170 caracteres), calorosa e objetiva.",
  "caption": "Legenda completa formatada: 1) Título '🛡️ {slot_label} — {bible_ref}'; 2) Texto sagrado com referência; 3) O ensinamento de {author} ({work}); 4) Reflexão prática; 5) Micro-oração; 6) CTA de engajamento ('Se esta verdade fortaleceu sua fé, comente Amém e salve para meditar sempre que precisar! Siga nosso perfil. 🙏✨'); 7) Hashtags.",
  "hashtags": ["casteloforte", "jesus", "palavradedeus", "fe", "oracao", "spurgeon", "devocional", "esperanca", "cristao", "biblia"],
  "visual_prompt": "Cinematic medieval stone sanctuary, ancient open Holy Bible with glowing divine warm light rays, dramatic atmosphere, mountain fortress at sunrise, misty valley, 8k realistic lighting, 9:16 vertical view, no text, no modern objects."
}}"""

    try:
        _configure_genai()
        model = genai.GenerativeModel(GEMINI_MODEL)
        res = model.generate_content(
            prompt,
            generation_config={"temperature": 0.5, "response_mime_type": "application/json"},
            request_options={"timeout": 20.0}
        )
        raw = res.text.strip()
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
        data = json.loads(raw)
        if data.get("caption") and data.get("hook_title"):
            hashtags = [t.lstrip("#").strip() for t in data.get("hashtags", []) if isinstance(t, str) and t.strip()]
            final_hook = _sanitize_hook_title(data["hook_title"], default_hook)
            formatted_text = f"{quote.strip()}\n\n— {bible_ref} ({author})"
            return {
                "hook_title": final_hook,
                "formatted_text": formatted_text,
                "devotional_message": data.get("devotional_message", "").strip(),
                "prayer": data.get("prayer", "").strip(),
                "caption": data["caption"].strip(),
                "hashtags": hashtags,
                "visual_prompt": data.get("visual_prompt", "Ancient stone fortress on mountain hill, sunrise glowing golden light, dramatic sky, cinematic 9:16 vertical view"),
            }
    except Exception as exc:
        log.warning(f"Gemini falhou para clássico devocional ({exc}). Usando fallback...")

    # Fallback estruturado de alta qualidade
    tags = ["casteloforte", "jesus", "palavradedeus", "fe", "oracao", "devocional", "cristao", "esperanca"]
    caption = (
        f"🛡️ {slot_label} — {bible_ref}\n\n"
        f"\"{quote.strip()}\"\n\n"
        f"Reflexão de {author} ({work}):\n{insight}\n\n"
        f"Oração:\nSenhor Deus, Tu és o meu refúgio e minha fortaleza inabalável. Em Ti coloco minha confiança e descanso em paz. Amém.\n\n"
        f"Se esta verdade fortaleceu sua fé hoje, digite 'Amém' e salve este vídeo para lembrar nas horas de aflição! Siga para a Palavra diária. 🙏✨\n\n"
        + " ".join(f"#{t}" for t in tags)
    )
    return {
        "hook_title": default_hook,
        "formatted_text": f"{quote.strip()}\n\n— {bible_ref} ({author})",
        "devotional_message": insight or "Deus é o nosso refúgio seguro. Quem Nele confia jamais será abalado.",
        "prayer": "Senhor Deus, Tu és o meu refúgio e fortaleza. Em Ti entrego todas as minhas batalhas. Amém.",
        "caption": caption,
        "hashtags": tags,
        "visual_prompt": "Majestic mountain sunrise with ancient stone refuge, warm divine sun rays beaming through mist, cinematic 9:16 vertical view",
    }


def format_contemplative_morning_prayer(
    channel_niche: str = "gospel",
    theme: str = "gratitude",
    base_text: str | None = None,
    reference: str | None = None,
) -> dict:
    """
    Formata publicação de Oração Contemplativa da Manhã (estilo Shorts ~2m30s limpo, @PortalAlmaeLuz):
    - Oração contínua em 1ª pessoa entre 280 e 340 palavras (~135s a 160s de fala neural pausada)
    - Hook de alto impacto para YouTube Shorts e Reels ('COMECE SEU DIA COM DEUS | ...' ou 'ORAÇÃO DA MANHÃ | ...')
    - Descrição com convite à paz + chamada de comentário ('Escreva Amém nos comentários')
    - Visual prompt fotorrealista vertical de Jesus em oração ao amanhecer junto à água/montanha
    """
    is_gospel = (channel_niche or "").lower().strip() == "gospel"
    closing_blessing = "Em nome de Jesus Cristo, amém." if is_gospel else "Em nome do Pai, do Filho e do Espírito Santo, amém."
    ref_title = reference or ("Oração da Manhã com Deus" if is_gospel else "Oração da Manhã ao Senhor")

    theme_hints = {
        "gratitude": "gratidão pela vida, novo amanhecer, sabedoria nas decisões e paz para a família",
        "protection": "proteção contra todo o mal, livramento divino no trabalho e no trânsito",
        "guidance": "direção de Deus para os passos de hoje, clareza mental e superação da ansiedade",
        "peace": "serenidade interior, cura de preocupações e certeza de que Deus cuida de tudo",
    }
    t_desc = theme_hints.get(theme.lower(), theme_hints["gratitude"])

    default_hook = "COMECE SEU DIA COM DEUS | Ele Guiará Seus Passos"
    default_prayer = (
        "Senhor meu Deus e Pai amado, neste novo amanhecer eu me coloco humildemente em Tua presença santa. "
        "Antes de qualquer compromisso, antes de qualquer preocupação ou decisão que eu precise tomar, eu Te entrego este dia por inteiro. "
        "Agradeço pelo ar que respiro, pela noite de descanso que passou e pela oportunidade bendita de recomeçar sob a Tua graça. "
        "Peço que o Teu Espírito vá à minha frente aplainando os caminhos, guardando a minha mente da ansiedade e trazendo paz ao meu coração. "
        "Dá-me a sabedoria necessária para agir com mansidão e verdade em cada conversa, em cada desafio e no meu trabalho. "
        "Estende as Tuas mãos protetoras sobre a minha família, abençoa a nossa casa, cuida da nossa saúde e guarda a nossa entrada e a nossa saída. "
        "Que onde houver aflição, o Teu consolo reine; onde houver dúvida, a Tua luz brilhe; e onde houver cansaço, a Tua força me renove. "
        "Eu não sei o que este dia trará por completo, mas sei em quem tenho crido e confio que os Teus planos para mim são de paz e esperança. "
        "Caminha comigo, Senhor, guia cada um dos meus passos e faz da minha vida um instrumento do Teu amor. "
        f"{closing_blessing}"
    )

    tags = ["oracaodamanha", "comeceseudia", "deus", "fe", "jesus", "deuscuidademim", "bomdiacomdeus", "shorts"]
    if not is_gospel:
        tags.extend(["oracaododia", "catolico", "devocional"])

    default_caption = (
        "Comece este novo dia na presença de Deus. 🙏\n\n"
        "Antes de tomar decisões, enfrentar preocupações ou seguir o seu caminho, peça ao Senhor que vá à sua frente e guie cada passo.\n\n"
        "Que Deus proteja a sua saída e o seu retorno, cuide da sua família, dê sabedoria às suas decisões e conduza você por caminhos seguros.\n\n"
        "Se esta oração tocou o seu coração, escreva \"Amém\" nos comentários e compartilhe com quem você ama começar o dia em paz. 🙏✨\n\n"
        + " ".join(f"#{t}" for t in tags)
    )

    default_vprompt = (
        "A serene cinematic vertical portrait of Jesus kneeling in prayer on lush green grass beneath an ancient tree beside a calm lake at golden sunrise, "
        "warm golden sun rays breaking through mountain silhouettes, soft morning mist, gentle glowing dust particles floating in the air, "
        "photorealistic, calm emotional expression, 8k resolution, clean composition leaving lower space for captions, no text"
    )

    prompt = f"""Você é um mestre devocional cristão focado em orações contemplativas da manhã para YouTube Shorts e Instagram Reels (estilo Portal Alma e Luz).
Crie uma oração matinal íntima, serena e profunda para iniciar o dia na presença de Deus.

Nicho: {'Evangélico / Gospel (foco direto em Jesus e Deus Pai, sem elementos católicos)' if is_gospel else 'Católico (devoção profunda, entrega matinal)'}
Foco temático: {t_desc}
{f'Base inspiradora: {base_text}' if base_text else ''}

Diretrizes estritas:
1. 'prayer_body': Texto de oração CONTÍNUA em PRIMEIRA PESSOA ('Pai amado...', 'Senhor meu Deus...').
   - Extensão obrigatória: entre 280 e 330 palavras (para atingir cerca de 2m30s em leitura devocional calma).
   - Tom: Íntimo, sereno, acolhedor e cheio de fé. Entrega do dia, consagração das decisões, bênção para a casa e família, paz contra a pressa do mundo.
   - Conclua obrigatoriamente com '{closing_blessing}'.
   - NUNCA inclua saudações de canal ('graça e paz', 'paz e bem', 'olá irmãos'), NUNCA faça chamadas de redes sociais dentro da oração.
2. 'hook_title': Título cativante para YouTube Shorts em caixa alta no padrão:
   'COMECE SEU DIA COM DEUS | <Gancho curto de 3 a 5 palavras>' ou 'ORAÇÃO DA MANHÃ | <Gancho curto de 3 a 5 palavras>' (Ex: 'COMECE SEU DIA COM DEUS | Ele Guiará Seus Passos', 'ORAÇÃO DA MANHÃ | Paz e Proteção Para Sua Família').
3. 'caption': Legenda completa para o post contendo:
   - Parágrafo 1: Comece este novo dia na presença de Deus. 🙏 (1 a 2 linhas convidando para orar).
   - Parágrafo 2: Breve trecho de bênção sobre a saída, a família e o trabalho.
   - Parágrafo 3: Chamada para engajamento: 'Se esta oração tocou o seu coração, escreva "Amém" nos comentários e compartilhe com quem você ama começar o dia em paz. 🙏✨'
   - Bloco de hashtags.
4. 'hashtags': Lista de 8 a 10 hashtags estratégicas (ex: oracaodamanha, deus, fe, jesus, deuscuidademim, bomdiacomdeus, shorts).
5. 'visual_prompt': Prompt fotográfico em inglês de altíssimo nível (9:16 vertical):
   - 'A cinematic, peaceful photographic vertical portrait of Jesus kneeling in prayer on lush green grass beneath an ancient tree beside a serene lake at golden sunrise, warm golden sun rays breaking through mountain silhouettes, soft morning mist, gentle glowing dust particles floating in the air, highly realistic, calm emotional expression, 8k resolution, clean composition leaving lower space for captions, no text'.

Responda exclusivamente JSON estrito:
{{
  "hook_title": "...",
  "prayer_body": "...",
  "caption": "...",
  "hashtags": ["..."],
  "visual_prompt": "..."
}}"""

    # 1. Tenta Gemini
    try:
        _configure_genai()
        model = genai.GenerativeModel(GEMINI_MODEL)
        res = model.generate_content(
            prompt,
            generation_config={"temperature": 0.6, "response_mime_type": "application/json"},
            request_options={"timeout": 12.0}
        )
        data = json.loads(res.text.strip())
        p_body = data.get("prayer_body", "").strip()
        if p_body and len(p_body.split()) >= 150:
            h_raw = data.get("hook_title", "")
            h_final = h_raw.strip(' "\'“”«»') if h_raw else default_hook
            if not any(k in h_final.upper() for k in ("COMECE SEU DIA", "ORAÇÃO DA MANHÃ")):
                h_final = f"ORAÇÃO DA MANHÃ | {h_final}"[:55]
            tags_clean = [t.lstrip("#").strip() for t in data.get("hashtags", []) if isinstance(t, str) and t.strip()]
            return {
                "hook_title": h_final,
                "formatted_text": p_body,
                "prayer_body": p_body,
                "caption": data.get("caption", default_caption).strip(),
                "hashtags": tags_clean or tags,
                "visual_prompt": data.get("visual_prompt", default_vprompt),
            }
    except Exception as exc:
        log.warning(f"Falha ao formatar oração contemplativa via Gemini ({exc}). Tentando Groq...")

    # 2. Tenta Groq
    try:
        from config.settings import GROQ_API_KEY, GROQ_MODEL
        if GROQ_API_KEY:
            res_groq = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"},
                json={
                    "model": GROQ_MODEL or "llama-3.1-8b-instant",
                    "messages": [
                        {"role": "system", "content": "Responda exclusivamente JSON estrito."},
                        {"role": "user", "content": prompt}
                    ],
                    "response_format": {"type": "json_object"},
                    "temperature": 0.6
                },
                timeout=12
            )
            if res_groq.status_code == 200:
                data = json.loads(res_groq.json()["choices"][0]["message"]["content"])
                p_body = data.get("prayer_body", "").strip()
                if p_body and len(p_body.split()) >= 150:
                    h_raw = data.get("hook_title", "")
                    h_final = h_raw.strip(' "\'“”«»') if h_raw else default_hook
                    if not any(k in h_final.upper() for k in ("COMECE SEU DIA", "ORAÇÃO DA MANHÃ")):
                        h_final = f"ORAÇÃO DA MANHÃ | {h_final}"[:55]
                    tags_clean = [t.lstrip("#").strip() for t in data.get("hashtags", []) if isinstance(t, str) and t.strip()]
                    return {
                        "hook_title": h_final,
                        "formatted_text": p_body,
                        "prayer_body": p_body,
                        "caption": data.get("caption", default_caption).strip(),
                        "hashtags": tags_clean or tags,
                        "visual_prompt": data.get("visual_prompt", default_vprompt),
                    }
    except Exception as exc:
        log.warning(f"Falha ao formatar oração contemplativa via Groq ({exc}). Usando fallback...")

    # Fallback estruturado
    return {
        "hook_title": default_hook,
        "formatted_text": default_prayer,
        "prayer_body": default_prayer,
        "caption": default_caption,
        "hashtags": tags,
        "visual_prompt": default_vprompt,
    }
