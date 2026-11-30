"""
src/collector/local_quotes.py
-----------------------------
Carrega citacoes motivacionais de um arquivo JSON local.
Formato esperado do JSON:

[
  {"text": "A frase motivacional...", "author": "Autor Tal"},
  ...
]
"""
from datetime import date
import hashlib
import json
import random
from pathlib import Path

from src.processor.db_manager import DBManager
from src.utils.logger import get_logger

log = get_logger(__name__)

DEFAULT_QUOTES_FILE = Path(__file__).resolve().parent.parent.parent / "data" / "quotes" / "motivacional.json"
CLASSIC_PRAYERS_FILE = Path(__file__).resolve().parent.parent.parent / "data" / "quotes" / "oracoes_classicas.json"
SAINTS_WISDOM_FILE = Path(__file__).resolve().parent.parent.parent / "data" / "quotes" / "frases_santos.json"
CLASSICS_PUBLIC_DOMAIN_FILE = Path(__file__).resolve().parent.parent.parent / "data" / "quotes" / "classicos_dominio_publico.json"

AI_EVENING_PRAYER_THEMES: tuple[tuple[str, str], ...] = (
    ("Oração da Noite para Dormir em Paz", "paz para dormir, descanso da mente e proteção noturna"),
    ("Oração contra a Ansiedade e o Medo", "alívio da ansiedade, silenciamento das preocupações e entrega a Deus"),
    ("Oração de Proteção para a Família e o Lar", "proteção do lar, bênção sobre a família e guarda dos anjos"),
    ("Oração de Gratidão pelo Dia Vivido", "gratidão sincera pelas bênçãos, livramentos e aprendizado do dia"),
    ("Oração por Cura Interior e Consolo", "cura das feridas emocionais, consolo no sofrimento e esperança viva"),
    ("Oração para Renovar as Forças no Cansaço", "força no cansaço, coragem para recomeçar e direção para o amanhã"),
    ("Oração de Livramento e Confiança na Providência", "livramento espiritual, portas abertas e confiança na providência divina"),
)


def load_classic_prayers() -> list[dict]:
    """Carrega as grandes orações e salmos clássicos da tradição cristã."""
    if not CLASSIC_PRAYERS_FILE.is_file():
        log.warning(f"Arquivo de orações clássicas não encontrado: {CLASSIC_PRAYERS_FILE}")
        return []
    try:
        with open(CLASSIC_PRAYERS_FILE, encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception as exc:
        log.error(f"Erro ao carregar orações clássicas: {exc}")
        return []


def load_saint_wisdom() -> list[dict]:
    """Carrega frases de sabedoria de Santos e Padres da Igreja (Domínio Público)."""
    if not SAINTS_WISDOM_FILE.is_file():
        log.warning(f"Arquivo de sabedoria de santos não encontrado: {SAINTS_WISDOM_FILE}")
        return []
    try:
        with open(SAINTS_WISDOM_FILE, encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception as exc:
        log.error(f"Erro ao carregar sabedoria de santos: {exc}")
        return []


def _last_used_verse_id(db: DBManager, reference: str) -> int:
    """Retorna o maior ID já inserido em `verses` para esta referência (0 se nunca usada)."""
    row = db.conn.execute(
        "SELECT COALESCE(MAX(id), 0) FROM verses WHERE reference = ?",
        (reference,),
    ).fetchone()
    return int(row[0]) if row else 0


def _unique_cycle_hash(db: DBManager, prefix: str, ref: str, text: str) -> str:
    """Gera hash único; se o base já existir no banco, aplica sufixo de ciclo diário."""
    base_hash = _hash_text(f"{prefix}_{ref}_{text[:50]}")
    if not db.verse_exists(base_hash):
        return base_hash
    today_tag = date.today().isoformat()
    for attempt in range(1, 20):
        suffix = today_tag if attempt == 1 else f"{today_tag}_{attempt}"
        cycle_hash = _hash_text(f"{prefix}_{ref}_{text[:40]}_{suffix}")
        if not db.verse_exists(cycle_hash):
            return cycle_hash
    return _hash_text(f"{prefix}_{ref}_{random.randint(100000, 999999)}")


def collect_classic_prayers(db: DBManager, count: int = 1) -> list[dict]:
    """Coleta e registra oração clássica no banco com source='prayer' e rotação infinita por uso mais antigo."""
    prayers = load_classic_prayers()
    if not prayers:
        return []

    unused = [p for p in prayers if not db.verse_reference_exists(p.get("title", p.get("reference", "")))]
    if unused:
        random.shuffle(unused)
        candidates = unused
    else:
        # Todas as orações já foram usadas: prioriza as publicadas há mais tempo (rotação justa)
        candidates = sorted(
            prayers,
            key=lambda p: _last_used_verse_id(db, p.get("title", p.get("reference", ""))),
        )
        log.info("Catálogo de orações clássicas completou um ciclo; reciclando pela menos recente.")

    collected = []
    for item in candidates:
        if len(collected) >= count:
            break
        ref = item.get("title", item.get("reference", "Oração Clássica"))
        text = item.get("text", "").strip()
        if not text:
            continue
        c_hash = _unique_cycle_hash(db, "prayer", ref, text)
        v_id = db.insert_verse(
            source="prayer",
            reference=ref,
            text=text,
            content_hash=c_hash,
            translation=item.get("author", "Tradição Cristã"),
        )
        collected.append({
            "id": v_id,
            "reference": ref,
            "text": text,
            "author": item.get("author", "Tradição Cristã"),
            "source": "prayer",
        })
        log.info(f"Oração clássica coletada: {ref} (ID {v_id})")
    return collected


def collect_devotional_evening_prayer(
    db: DBManager,
    target_date: date | None = None,
    devotion_key: str | None = None,
) -> list[dict]:
    """
    Coleta a oração devocional oficial da noite (21:30) conforme a grade semanal de devoções populares:
    Seg: São Miguel Arcanjo | Ter: Santo Antônio | Qua: Santo Expedito |
    Qui: São Bento | Sex: Santa Rita de Cássia | Sáb: Nossa Senhora Aparecida | Dom: Salmo 91 / Paz.
    """
    from config.posting_schedule import resolve_evening_devotion
    d_info = resolve_evening_devotion(target_date)
    d_key = devotion_key or d_info.get("key", "sao_miguel")

    prayers = load_classic_prayers()
    if not prayers:
        return collect_classic_prayers(db, count=1)

    matching = [p for p in prayers if p.get("devotion_key") == d_key]
    if not matching:
        m_terms = {
            "sao_miguel": "miguel",
            "santo_antonio": "antônio",
            "santo_expedito": "expedito",
            "sao_bento": "bento",
            "santa_rita": "rita",
            "nossa_senhora": "aparecida",
            "salmo_paz": "salmo 91",
        }
        term = m_terms.get(d_key, d_key)
        matching = [p for p in prayers if term in p.get("title", "").lower()]

    if not matching:
        return collect_classic_prayers(db, count=1)

    candidates = sorted(
        matching,
        key=lambda p: _last_used_verse_id(db, p.get("title", p.get("reference", ""))),
    )
    chosen = candidates[0]
    ref = chosen.get("title", chosen.get("reference", "Devoção Noturna"))
    text = chosen.get("text", "").strip()
    c_hash = _unique_cycle_hash(db, "prayer", ref, text)
    v_id = db.insert_verse(
        source="prayer",
        reference=ref,
        text=text,
        content_hash=c_hash,
        translation=chosen.get("author", d_info.get("name", "Tradição Cristã")),
    )
    log.info(f"Devoção noturna ({d_info.get('name')}) coletada: {ref} (ID {v_id})")
    return [{
        "id": v_id,
        "reference": ref,
        "text": text,
        "author": chosen.get("author", d_info.get("name", "Tradição Cristã")),
        "source": "prayer",
        "devotion_key": d_key,
    }]


def collect_mercy_hour_prayer(db: DBManager) -> list[dict]:
    """Coleta a oração da Hora da Misericórdia (15:00) rotacionando entre os títulos catalogados."""
    prayers = load_classic_prayers()
    if not prayers:
        return collect_classic_prayers(db, count=1)

    matching = [p for p in prayers if p.get("devotion_key") == "divina_misericordia"]
    if not matching:
        matching = [p for p in prayers if "misericórdia" in p.get("title", "").lower()]
    if not matching:
        return collect_classic_prayers(db, count=1)

    candidates = sorted(
        matching,
        key=lambda p: _last_used_verse_id(db, p.get("title", p.get("reference", ""))),
    )
    chosen = candidates[0]
    ref = chosen.get("title", chosen.get("reference", "Hora da Misericórdia — 15h"))
    text = chosen.get("text", "").strip()
    c_hash = _unique_cycle_hash(db, "prayer", ref, text)
    v_id = db.insert_verse(
        source="prayer",
        reference=ref,
        text=text,
        content_hash=c_hash,
        translation=chosen.get("author", "Divina Misericórdia"),
    )
    log.info(f"Hora da Misericórdia (15h) coletada: {ref} (ID {v_id})")
    return [{
        "id": v_id,
        "reference": ref,
        "text": text,
        "author": chosen.get("author", "Divina Misericórdia"),
        "source": "prayer",
        "devotion_key": "divina_misericordia",
    }]


def collect_saint_wisdom_or_motivation(db: DBManager, count: int = 1) -> list[dict]:
    """
    Coleta sabedoria de Santos (frases_santos.json) alternando com versículos motivacionais bíblicos
    (motivacional.json), registrando com source='prayer' para renderização animada completa.
    """
    wisdom_items = load_saint_wisdom()
    motiv_items = load_quotes_file()

    normalized_pool: list[dict] = []
    for w in wisdom_items:
        normalized_pool.append({
            "title": w.get("title", w.get("reference", "Sabedoria Cristã")),
            "text": (w.get("text") or "").strip(),
            "author": w.get("author", "Tradição Cristã"),
            "kind": "wisdom",
        })
    for m in motiv_items:
        auth = (m.get("author") or "Bíblia Sagrada").strip()
        normalized_pool.append({
            "title": f"Palavra de Força — {auth}",
            "text": (m.get("text") or "").strip(),
            "author": auth,
            "kind": "motivation",
        })

    normalized_pool = [it for it in normalized_pool if it["text"]]
    if not normalized_pool:
        return collect_classic_prayers(db, count=count)

    # Prioriza frases de Santos em dias pares do ano e motivação bíblica nos ímpares (com fallback mútuo)
    prefer_kind = "wisdom" if (date.today().toordinal() % 2 == 0) else "motivation"
    preferred = [it for it in normalized_pool if it["kind"] == prefer_kind]
    secondary = [it for it in normalized_pool if it["kind"] != prefer_kind]

    unused_pref = [it for it in preferred if not db.verse_reference_exists(it["title"])]
    unused_sec = [it for it in secondary if not db.verse_reference_exists(it["title"])]

    if unused_pref:
        random.shuffle(unused_pref)
        candidates = unused_pref
    elif unused_sec:
        random.shuffle(unused_sec)
        candidates = unused_sec
    else:
        candidates = sorted(
            normalized_pool,
            key=lambda it: _last_used_verse_id(db, it["title"]),
        )

    collected = []
    for item in candidates:
        if len(collected) >= count:
            break
        ref = item["title"]
        text = item["text"]
        c_hash = _unique_cycle_hash(db, "evening_wisdom", ref, text)
        v_id = db.insert_verse(
            source="prayer",
            reference=ref,
            text=text,
            content_hash=c_hash,
            translation=item["author"],
        )
        collected.append({
            "id": v_id,
            "reference": ref,
            "text": text,
            "author": item["author"],
            "source": "prayer",
        })
        log.info(f"Sabedoria/Motivação cristã coletada: {ref} (ID {v_id})")
    return collected


def collect_ai_evening_prayer(
    db: DBManager,
    theme: str | None = None,
    allow_network: bool = True,
) -> list[dict]:
    """
    Gera uma oração noturna 100% original em português (75-105 palavras) via Groq/Gemini
    com rotação semanal de dores emocionais. Em caso de falha offline, cai para oração clássica.
    """
    today = date.today()
    idx = today.toordinal() % len(AI_EVENING_PRAYER_THEMES)
    default_title, default_focus = AI_EVENING_PRAYER_THEMES[idx]
    eff_title = default_title
    eff_focus = theme.strip() if (theme and theme.strip()) else default_focus

    prayer_text = ""
    if allow_network:
        prompt = (
            "Você é um redator espiritual católico de linguagem acolhedora, profunda e reverente.\n"
            f"Escreva uma oração noturna original em português do Brasil sobre: {eff_focus}.\n"
            "Regras obrigatórias:\n"
            "- Entre 75 e 105 palavras.\n"
            "- Texto contínuo pronto para narração em voz alta (sem asteriscos, sem título, sem emojis, sem tópicos).\n"
            "- Tom sereno, reconfortante, fiel à espiritualidade cristã.\n"
            "- Termine exatamente com 'Amém.'\n"
            "Responda APENAS com o texto da oração."
        )
        try:
            from config.settings import GEMINI_API_KEY, GEMINI_MODEL, GROQ_API_KEY, GROQ_MODEL
            import requests

            if GROQ_API_KEY:
                r = requests.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"},
                    json={
                        "model": GROQ_MODEL,
                        "messages": [{"role": "user", "content": prompt}],
                        "temperature": 0.75,
                        "max_tokens": 320,
                    },
                    timeout=20,
                )
                if r.status_code == 200:
                    prayer_text = (r.json()["choices"][0]["message"]["content"] or "").strip()

            if len(prayer_text) < 160 and GEMINI_API_KEY:
                g_url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"
                rg = requests.post(
                    g_url,
                    json={"contents": [{"parts": [{"text": prompt}]}]},
                    timeout=20,
                )
                if rg.status_code == 200:
                    cands = rg.json().get("candidates") or []
                    if cands:
                        parts = cands[0].get("content", {}).get("parts") or []
                        prayer_text = " ".join(p.get("text", "") for p in parts).strip()
        except Exception as exc:
            log.warning(f"Falha ao gerar oração noturna via IA ({exc}).")

    # Limpa formatação residual caso a IA tenha colocado aspas ou markdown
    prayer_text = prayer_text.replace("**", "").replace("*", "").strip(' "\'\n\r')
    if len(prayer_text) < 160:
        log.info("Oração noturna via IA indisponível; usando fallback de oração clássica.")
        return collect_classic_prayers(db, count=1)

    if not prayer_text.lower().endswith("amém.") and not prayer_text.lower().endswith("amém"):
        prayer_text = prayer_text.rstrip(". ") + ". Amém."

    ref = f"{eff_title} ({today.strftime('%d/%m')})"
    c_hash = _unique_cycle_hash(db, "ai_prayer", ref, prayer_text)
    v_id = db.insert_verse(
        source="prayer",
        reference=ref,
        text=prayer_text,
        content_hash=c_hash,
        translation="Oração Original — Bíblia Reels",
    )
    log.info(f"Oração noturna inédita (IA) coletada: {ref} (ID {v_id})")
    return [{
        "id": v_id,
        "reference": ref,
        "text": prayer_text,
        "author": "Oração Original — Bíblia Reels",
        "source": "prayer",
    }]


def _hash_text(text: str) -> str:
    normalized = text.strip().lower()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def load_quotes_file(filepath: Path | None = None) -> list[dict]:
    """Carrega e retorna lista de citacoes do JSON."""
    path = filepath or DEFAULT_QUOTES_FILE
    if not path.exists():
        log.warning(f"Arquivo de citacoes nao encontrado: {path}")
        return []

    with open(path, encoding="utf-8") as f:
        data = json.load(f)

    if not isinstance(data, list):
        log.error("Formato invalido: esperado lista de objetos.")
        return []

    log.info(f"Carregadas {len(data)} citacoes de {path.name}")
    return data


def generate_ai_reflection(theme: str = "general") -> dict | None:
    """Gera reflexão/frase motivacional original e inspiradora via Gemini."""
    try:
        import google.generativeai as genai
        from config.settings import GEMINI_API_KEY, GEMINI_MODEL
        if not GEMINI_API_KEY:
            return None
        genai.configure(api_key=GEMINI_API_KEY)
        model = genai.GenerativeModel(GEMINI_MODEL)

        if theme == "morning":
            focus = "injeção de ânimo, força, coragem, determinação e direcionamento matinal para vencer o dia"
            default_author = "Mensagem do Dia"
        elif theme == "evening":
            focus = "gratidão pelas vitórias, paz interior, serenidade, alívio e descanso para a noite"
            default_author = "Reflexão da Noite"
        else:
            focus = "sabedoria de vida, perseverança, fé e motivação diária"
            default_author = "Sabedoria Diária"

        prompt = f"""Crie uma frase/reflexão motivacional e profunda em português (máximo 180 caracteres).
Tema central: {focus}.
Retorne EXCLUSIVAMENTE um objeto JSON estrito com exatamente as chaves:
{{
  "text": "sua frase inspiradora aqui",
  "author": "{default_author}"
}}"""

        res = model.generate_content(prompt, generation_config={"response_mime_type": "application/json"})
        data = json.loads(res.text.strip())
        if data.get("text"):
            return {
                "text": data["text"].strip(),
                "author": data.get("author", default_author).strip()
            }
    except Exception as exc:
        log.warning(f"Falha ao gerar reflexão motivacional via IA ({exc}).")
    return None


def _is_quote_matching_theme(q: dict, theme: str) -> bool:
    """Verifica se citação é estritamente compatível com o tema (morning, evening, general)."""
    q_theme = q.get("theme", "general").strip().lower()
    full_text = f"{q.get('author', '')} {q.get('text', '')}".lower()

    morning_keywords = ("bom dia", "amanhecer", "manhã", "matinal", "novo dia")
    evening_keywords = ("boa noite", "anoitecer", "noite", "noturna", "dormir", "descanso")

    if theme == "morning":
        if q_theme == "evening":
            return False
        if any(k in full_text for k in evening_keywords):
            return False
        return True

    if theme == "evening":
        if q_theme == "morning":
            return False
        if any(k in full_text for k in morning_keywords):
            return False
        return True

    # general: neutras que não sejam exclusivamente matinais nem noturnas
    if q_theme in ("morning", "evening"):
        return False
    if any(k in full_text for k in morning_keywords) or any(k in full_text for k in evening_keywords):
        return False
    return True


def collect_quotes(db: DBManager, count: int = 5, filepath: Path | None = None, theme: str = "general") -> list[dict]:
    """
    Coleta N citacoes/mensagens motivacionais unicas (deduplica pelo hash).
    theme: 'morning', 'evening' ou 'general'.
    """
    quotes = load_quotes_file(filepath)
    if quotes:
        quotes = [q for q in quotes if _is_quote_matching_theme(q, theme)]
        exact_matches = [q for q in quotes if q.get("theme") == theme]
        other_matches = [q for q in quotes if q.get("theme") != theme]
        random.shuffle(exact_matches)
        random.shuffle(other_matches)
        quotes = exact_matches + other_matches
    collected: list[dict] = []

    for q in quotes:
        if len(collected) >= count:
            break

        text = q.get("text", "").strip()
        author = q.get("author", "Reflexão").strip()
        if not text:
            continue

        content_hash = _hash_text(text)
        if db.verse_exists(content_hash):
            continue

        verse_id = db.insert_verse(
            source="local_quotes",
            reference=author,
            text=text,
            content_hash=content_hash,
        )
        entry = {"id": verse_id, "reference": author, "text": text}
        collected.append(entry)
        log.info(f"[green]Citacao coletada:[/green] {author}")

    # Fallback gerativo com IA caso o arquivo local não tenha mais itens inéditos
    while len(collected) < count:
        ai_ref = generate_ai_reflection(theme=theme)
        if not ai_ref:
            break
        c_hash = _hash_text(ai_ref["text"])
        if db.verse_exists(c_hash):
            break
        verse_id = db.insert_verse(
            source="ai_quotes",
            reference=ai_ref["author"],
            text=ai_ref["text"],
            content_hash=c_hash,
        )
        entry = {"id": verse_id, "reference": ai_ref["author"], "text": ai_ref["text"]}
        collected.append(entry)
        log.info(f"[green]Reflexão motivacional IA gerada:[/green] {ai_ref['author']}")
        break

    log.info(f"Citacoes coletadas: {len(collected)}/{count}")
    return collected


def load_public_domain_classics() -> list[dict]:
    """Carrega o catálogo de clássicos em Domínio Público (Lutero/Castelo Forte, Spurgeon, Kempis, Bunyan, Moody)."""
    p = CLASSICS_PUBLIC_DOMAIN_FILE
    if not p.is_file():
        log.warning(f"Catálogo de clássicos não encontrado em {p}")
        return []
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception as exc:
        log.error(f"Erro ao carregar clássicos em domínio público: {exc}")
        return []


def collect_classic_devotional(
    db: DBManager,
    slot: str = "midday",
    theme: str | None = None,
    author_filter: str | None = None,
) -> dict | None:
    """Coleta e registra uma meditação clássica em Domínio Público no banco."""
    classics = load_public_domain_classics()
    if not classics:
        return None

    slot_clean = (slot or "midday").lower().strip()
    candidates = []
    for item in classics:
        if author_filter and author_filter.lower() not in item.get("author", "").lower():
            continue
        if theme and theme.lower() in (item.get("theme", "") or "").lower():
            candidates.append(item)
        elif not theme and (slot_clean in item.get("slot_fit", []) or "all" in item.get("slot_fit", [])):
            candidates.append(item)

    if not candidates:
        candidates = classics

    random.shuffle(candidates)

    for item in candidates:
        cid = item.get("id", f"classic_{random.randint(1000, 9999)}")
        ref = f"{item.get('author', 'Clássico')} — {item.get('work', 'Devocional')}"
        text = f"{item.get('quote', '')}\n\n{item.get('classic_insight', '')}".strip()
        c_hash = _unique_cycle_hash(db, "classic", cid, text)

        if db.verse_exists(c_hash):
            continue

        v_id = db.insert_verse(
            source="classic",
            reference=ref,
            text=text,
            translation=item.get("bible_ref", "Domínio Público"),
            content_hash=c_hash,
        )
        log.info(f"✅ Clássico em Domínio Público coletado ({slot_clean}): {ref}")
        return {
            "id": v_id,
            "verse_id": v_id,
            "reference": ref,
            "text": text,
            "author": item.get("author", ""),
            "work": item.get("work", ""),
            "bible_ref": item.get("bible_ref", ""),
            "quote": item.get("quote", ""),
            "classic_insight": item.get("classic_insight", ""),
            "hook_seed": item.get("hook_seed", ""),
            "slot": slot_clean,
            "source": "classic",
        }

    return None


def collect_gospel_devotional(db: DBManager, slot: str = "morning", theme: str | None = None) -> dict | None:
    """Coleta e prepara conteúdo devocional do canal Gospel / Evangélico.
    - morning: Café com Deus (Versículo matinal de ânimo, força e direção)
    - midday: Pílula de Fé / Castelo Forte & Clássicos (50% Clássicos ou quando theme='castelo_forte')
    - evening: Oração da Noite & Salmo de Paz (Salmos de descanso, gratidão e proteção)
    """
    from src.collector.bible_api import (
        MORNING_VERSES, EVENING_VERSES, EMOTIONAL_POOLS,
        fetch_verse
    )

    slot_clean = (slot or "morning").lower().strip()

    # No slot do meio-dia, alterna com clássicos / Castelo Forte ou quando explicitamente solicitado
    if slot_clean == "midday" and (theme in ("castelo_forte", "classic") or random.random() < 0.5):
        classic_item = collect_classic_devotional(db, slot=slot_clean, theme=theme)
        if classic_item:
            return classic_item

    candidate_refs: list[str] = []

    if slot_clean == "morning":
        candidate_refs = list(MORNING_VERSES)
    elif slot_clean == "evening":
        candidate_refs = list(EVENING_VERSES)
    else:  # midday
        t = theme if theme not in ("castelo_forte", "classic") else random.choice(["ansiedade", "cura", "esperanca", "familia"])
        candidate_refs = list(EMOTIONAL_POOLS.get(t, MORNING_VERSES[:15]))

    random.shuffle(candidate_refs)

    for ref in candidate_refs:
        v_data = fetch_verse(ref, translation="almeida")
        if not v_data or not v_data.get("text"):
            v_data = fetch_verse(ref, translation="livre")

        if not v_data or not v_data.get("text"):
            continue

        text = v_data["text"].strip()
        c_hash = _hash_text(f"gospel_{slot_clean}_{text}")
        if db.verse_exists(c_hash):
            continue

        verse_id = db.insert_verse(
            source=f"gospel_{slot_clean}",
            reference=ref,
            text=text,
            translation=v_data.get("translation", "almeida"),
            content_hash=c_hash,
        )

        log.info(f"✅ Versículo Gospel coletado ({slot_clean}): {ref}")
        return {
            "id": verse_id,
            "verse_id": verse_id,
            "reference": ref,
            "text": text,
            "translation": v_data.get("translation", "almeida"),
            "slot": slot_clean,
            "source": f"gospel_{slot_clean}",
        }

    return None
