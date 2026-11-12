"""
src/community/comment_ai.py
---------------------------
Moderação, análise de sentimento e geração transparente de respostas
para comentários (YouTube Shorts e Reels), com salvaguardas contra crises
emocionais e aconselhamento profissional indevido.
"""
import json
import random
import re
import unicodedata

from config.settings import COMMENT_CRISIS_AUTO_REPLY, GEMINI_API_KEY, GEMINI_MODEL
from src.utils.logger import get_logger

log = get_logger("comment_ai")

CRISIS_SUPPORT_REPLY = (
    "Você não está sozinho(a). Se estiver passando por um momento difícil, "
    "busque apoio gratuito e sigiloso no CVV ligando 188 ou acessando cvv.org.br. "
    "[Resposta automática]"
)

CRISIS_KEYWORDS = (
    "suicid",
    "me matar",
    "tirar a minha vida",
    "tirar minha vida",
    "nao quero mais viver",
    "quero morrer",
    "vontade de morrer",
    "acabar com tudo",
    "automutil",
    "me cortar",
    "violencia domestica",
    "me agred",
)

RESTRICTED_ADVICE_KEYWORDS = (
    "parar de tomar",
    "suspender remedio",
    "suspender medicamento",
    "receita medica",
    "diagnostico",
    "processo judicial",
    "entrar na justica",
    "cura do cancer",
    "substituir tratamento",
)

FALLBACK_REPLIES = [
    "Amém! Que a paz de Deus acompanhe você e sua família hoje. [Resposta automática]",
    "Obrigado pelo comentário! Desejamos um dia de paz e serenidade. [Resposta automática]",
    "Estamos pedindo a Deus por você e sua família. Fique em paz! [Resposta automática]",
    "Agradecemos sua participação! Que Deus fortaleça seu coração hoje. [Resposta automática]",
]


def _normalize_text(text: str) -> str:
    nfd = unicodedata.normalize("NFD", (text or "").lower())
    no_acc = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", no_acc).strip()


def _detect_crisis(comment_text: str) -> bool:
    norm = _normalize_text(comment_text)
    return any(kw in norm for kw in CRISIS_KEYWORDS)


def _detect_restricted_advice(comment_text: str) -> bool:
    norm = _normalize_text(comment_text)
    return any(kw in norm for kw in RESTRICTED_ADVICE_KEYWORDS)


def _ensure_auto_disclosure(reply_text: str) -> str:
    clean = (reply_text or "").strip()
    if not clean:
        return random.choice(FALLBACK_REPLIES)
    if "resposta automática" not in clean.lower() and "resposta automatica" not in clean.lower():
        clean = f"{clean} [Resposta automática]"
    return clean


def analyze_and_generate_reply(author_name: str, comment_text: str) -> dict:
    """
    Analisa o comentário com salvaguardas prévias (crise e assuntos proibidos)
    e gera resposta transparente via Gemini quando seguro.
    Retorna dict com: sentiment, should_reply, needs_human, reply_text.
    """
    if _detect_crisis(comment_text):
        log.warning("Comentário com sinal de crise detectado. Encaminhando para revisão humana.")
        if COMMENT_CRISIS_AUTO_REPLY:
            return {
                "sentiment": "crisis",
                "should_reply": True,
                "needs_human": True,
                "reply_text": CRISIS_SUPPORT_REPLY,
            }
        return {
            "sentiment": "crisis",
            "should_reply": False,
            "needs_human": True,
            "reply_text": "",
        }

    if _detect_restricted_advice(comment_text):
        log.info("Comentário sobre assunto restrito (médico/psicológico/jurídico). Marcando para revisão humana.")
        return {
            "sentiment": "restricted_advice",
            "should_reply": False,
            "needs_human": True,
            "reply_text": "",
        }

    clean_author = author_name.strip().lstrip("@") or "Irmão(ã)"

    try:
        import google.generativeai as genai
        if not GEMINI_API_KEY:
            raise ValueError("GEMINI_API_KEY ausente.")
        genai.configure(api_key=GEMINI_API_KEY)
        model = genai.GenerativeModel(GEMINI_MODEL)

        prompt = f"""Você é o assistente automatizado do canal devocional Bible Reels.
Um seguidor chamado "{clean_author}" deixou o seguinte comentário em um vídeo:
"{comment_text}"

Regras obrigatórias:
1. Classifique a intenção em: "oracao" (pedido de oração), "amem" (concordância), "gratidao" (elogio/agradecimento), "duvida" (pergunta simples), ou "spam_hater" (links, ofensas, bots).
2. Se for "spam_hater", ou se envolver sofrimento grave, crise emocional, saúde física/mental ou tema jurídico, defina should_reply como false.
3. Se for seguro responder, crie uma resposta breve, respeitosa e acolhedora (máximo 110 caracteres):
- Não finja ser uma pessoa humana específica.
- Nunca dê aconselhamento médico, psicológico, financeiro ou jurídico.
- Nunca faça promessas de cura, prosperidade ou profecias em nome de Deus.
- Se for pedido de oração, use formulação neutra como "Estamos pedindo a Deus por você."
- Use no máximo 1 emoji adequado.

Retorne estritamente um JSON:
{{
  "sentiment": "oracao|amem|gratidao|duvida|spam_hater",
  "should_reply": true,
  "reply_text": "Sua resposta aqui"
}}"""

        res = model.generate_content(prompt, generation_config={"response_mime_type": "application/json"})
        data = json.loads(res.text.strip())
        should_reply = bool(data.get("should_reply", True))
        raw_reply = data.get("reply_text", "").strip()
        return {
            "sentiment": data.get("sentiment", "general"),
            "should_reply": should_reply,
            "needs_human": False,
            "reply_text": _ensure_auto_disclosure(raw_reply) if should_reply else "",
        }
    except Exception as exc:
        log.warning(f"Falha na IA ao analisar comentário ({exc}). Usando resposta de contingência.")
        lower = comment_text.lower()
        if any(w in lower for w in ("http", "www", ".com", "whatsapp", "crypto", "link", "pix")):
            return {"sentiment": "spam_hater", "should_reply": False, "needs_human": False, "reply_text": ""}
        return {
            "sentiment": "general",
            "should_reply": True,
            "needs_human": False,
            "reply_text": random.choice(FALLBACK_REPLIES),
        }
