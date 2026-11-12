"""
src/collector/bible_api.py
--------------------------
Coleta versículos da API aberta GetBible v2 (api.getbible.net/v2) usando
traduções com licença comercial permitida: Bíblia Livre (CC BY 3.0 BR) como
padrão e Almeida Atualizada 1900 (Domínio Público) como reserva.
"""
import hashlib
import random
import re
import unicodedata

import requests

from config.settings import BIBLE_API_URL, BIBLE_TRANSLATION
from src.processor.db_manager import DBManager
from src.utils.logger import get_logger

log = get_logger(__name__)

GETBIBLE_DEFAULT_URL = "https://api.getbible.net/v2"

# Versiculos para injeção de ânimo e direcionamento matinal (06:00)
MORNING_VERSES: list[str] = [
    "Salmos 143:8", "Salmos 30:5", "Lamentações 3:22-23", "Josué 1:9",
    "Isaías 40:31", "Filipenses 4:13", "Provérbios 16:3", "Salmos 118:24",
    "Romanos 8:31", "Salmos 90:14", "2 Timóteo 1:7", "Salmos 37:5",
    "Isaías 41:10", "Salmos 121:1-2", "Deuteronômio 31:6", "Colossenses 3:23",
    "Salmos 5:3", "Salmos 59:16", "Salmos 92:1-2", "Salmos 119:147",
    "Salmos 46:5", "Provérbios 3:5-6", "Provérbios 4:18", "Provérbios 8:17",
    "Isaías 26:9", "Isaías 33:2", "Isaías 43:18-19", "Jeremias 29:11",
    "Sofonias 3:17", "Habacuque 3:19", "Mateus 6:33-34", "Marcos 1:35",
    "Lucas 1:78-79", "Romanos 12:11-12", "1 Coríntios 15:58", "2 Coríntios 4:16",
    "2 Coríntios 5:17", "2 Coríntios 9:8", "Efésios 5:14", "Efésios 6:10",
    "Filipenses 3:13-14", "Filipenses 4:19", "Colossenses 1:11", "1 Tessalonicenses 5:5-6",
    "1 Timóteo 6:12", "2 Timóteo 4:7", "Hebreus 10:35-36", "Hebreus 12:1-2",
    "Tiago 1:5", "1 Pedro 5:10", "2 Pedro 1:3", "Salmos 19:14",
    "Salmos 27:1", "Salmos 28:7", "Salmos 63:1", "Salmos 73:26",
    "Salmos 84:11", "Salmos 108:1-2", "Salmos 138:8", "Provérbios 18:10",
    "Salmos 1:1-3", "Salmos 16:11", "Salmos 34:8", "Salmos 100:1-5",
    "Salmos 103:1-2", "Salmos 119:105", "Isaías 12:2", "Isaías 40:29"
]

# Versiculos para gratidão, fé, alívio e paz noturna (18:00)
EVENING_VERSES: list[str] = [
    "Salmos 4:8", "Mateus 11:28", "Salmos 91:1-2", "Filipenses 4:6-7",
    "1 Pedro 5:7", "Salmos 121:3-4", "Salmos 103:1-5", "1 Tessalonicenses 5:18",
    "João 14:27", "Salmos 62:1-2", "Salmos 46:1", "Salmos 23:1-6",
    "Salmos 119:105", "Salmos 34:18", "Romanos 15:13", "Sofonias 3:17",
    "Salmos 3:5", "Salmos 16:7-8", "Salmos 42:8", "Salmos 63:6-7",
    "Salmos 91:4-6", "Salmos 91:11-12", "Salmos 116:7", "Salmos 127:2",
    "Salmos 130:5-6", "Salmos 134:1-2", "Salmos 139:11-12", "Provérbios 3:24",
    "Isaías 26:3", "Isaías 30:15", "Isaías 32:17-18", "Jeremias 31:25",
    "Mateus 6:26-27", "Mateus 11:29-30", "Lucas 12:22-26", "João 16:33",
    "Romanos 8:38-39", "2 Coríntios 12:9", "Efésios 2:14", "Efésios 4:26",
    "Filipenses 4:8", "Colossenses 3:15", "2 Tessalonicenses 3:16", "Hebreus 4:9-10",
    "Hebreus 13:5-6", "1 Pedro 1:8", "1 João 4:18", "Apocalipse 21:4",
    "Salmos 27:14", "Salmos 29:11", "Salmos 37:7", "Salmos 55:22",
    "Salmos 62:5", "Salmos 94:19", "Salmos 119:165", "Salmos 131:2",
    "Provérbios 14:30", "Salmos 34:1-4", "Salmos 40:1-3", "Salmos 66:16-20",
    "Salmos 86:15", "Salmos 107:1", "Salmos 136:1", "Lamentações 3:25-26"
]

# Pools especializados para 'Palavra para o seu Momento' (Dores Humanas Reais)
EMOTIONAL_POOLS: dict[str, list[str]] = {
    "ansiedade": [
        "Filipenses 4:6-7", "1 Pedro 5:7", "Mateus 6:34", "Salmos 94:19",
        "Salmos 55:22", "João 14:27", "Salmos 56:3", "Provérbios 12:25",
        "Isaías 35:4", "Salmos 119:165", "Salmos 46:1-3"
    ],
    "cansaco": [
        "Mateus 11:28", "Isaías 40:29", "Isaías 40:31", "Salmos 23:1-3",
        "Gálatas 6:9", "Salmos 73:26", "2 Coríntios 12:9", "Salmos 127:2",
        "Jeremias 31:25", "Salmos 61:2"
    ],
    "medo": [
        "Josué 1:9", "Isaías 41:10", "Salmos 27:1", "2 Timóteo 1:7",
        "Salmos 23:4", "Salmos 34:4", "Deuteronômio 31:6", "Salmos 118:6",
        "Romanos 8:31", "Salmos 46:1-2"
    ],
    "familia": [
        "Josué 24:15", "Salmos 128:1-4", "Salmos 127:1", "Provérbios 22:6",
        "Colossenses 3:13-14", "Efésios 4:31-32", "1 Coríntios 13:4-7",
        "Salmos 133:1", "Provérbios 14:1", "1 Pedro 4:8"
    ],
    "esperanca": [
        "Jeremias 29:11", "Romanos 15:13", "Lamentações 3:24-26", "Salmos 42:11",
        "Hebreus 11:1", "Salmos 130:5", "Isaías 43:18-19", "Romanos 8:28",
        "Salmos 33:20-22", "Salmos 146:5"
    ],
    "cura": [
        "Salmos 103:2-3", "Salmos 147:3", "Jeremias 17:14", "Isaías 53:5",
        "Salmos 41:3", "Êxodo 23:25", "Tiago 5:14-15", "Salmos 30:2",
        "Jeremias 33:6", "Mateus 9:22"
    ]
}

POPULAR_VERSES: list[str] = MORNING_VERSES + EVENING_VERSES


# Mapeamento de tradução para parâmetro da GetBible v2 (apenas licenças livres/comerciais)
TRANSLATION_MAP: dict[str, str] = {
    "livre": "livre",
    "livretr": "livretr",
    "almeida": "almeida",
    "kjv": "kjv",
    "web": "web",
}

TRANSLATION_ATTRIBUTION: dict[str, str] = {
    "livre": "Bíblia Livre (CC BY 3.0 BR)",
    "livretr": "Bíblia Livre - Textus Receptus (CC BY 3.0 BR)",
    "almeida": "Almeida Atualizada 1900 (Domínio Público)",
    "kjv": "King James Version (Domínio Público)",
    "web": "World English Bible (Domínio Público)",
}

# Mapeamento dos 66 livros (nomes completos e abreviações litúrgicas em PT) -> (numero, nome canônico)
_BOOK_ENTRIES: list[tuple[int, str, tuple[str, ...]]] = [
    (1, "Gênesis", ("genesis", "gn", "gen")),
    (2, "Êxodo", ("exodo", "ex", "exo")),
    (3, "Levítico", ("levitico", "lv", "lev")),
    (4, "Números", ("numeros", "nm", "num")),
    (5, "Deuteronômio", ("deuteronomio", "dt", "deut")),
    (6, "Josué", ("josue", "js", "jos")),
    (7, "Juízes", ("juizes", "jz", "jui")),
    (8, "Rute", ("rute", "rt", "rut")),
    (9, "1 Samuel", ("1 samuel", "1samuel", "1 sm", "1sm", "i samuel", "1s")),
    (10, "2 Samuel", ("2 samuel", "2samuel", "2 sm", "2sm", "ii samuel", "2s")),
    (11, "1 Reis", ("1 reis", "1reis", "1 rs", "1rs", "i reis")),
    (12, "2 Reis", ("2 reis", "2reis", "2 rs", "2rs", "ii reis")),
    (13, "1 Crônicas", ("1 cronicas", "1cronicas", "1 cr", "1cr", "i cronicas")),
    (14, "2 Crônicas", ("2 cronicas", "2cronicas", "2 cr", "2cr", "ii cronicas")),
    (15, "Esdras", ("esdras", "esd", "ed")),
    (16, "Neemias", ("neemias", "ne", "nee")),
    (17, "Ester", ("ester", "et", "est")),
    (18, "Jó", ("jo", "job")),
    (19, "Salmos", ("salmos", "salmo", "sl", "slm", "ps")),
    (20, "Provérbios", ("proverbios", "pv", "pr", "prov")),
    (21, "Eclesiastes", ("eclesiastes", "ec", "ecl")),
    (22, "Cântico dos Cânticos", ("cantico dos canticos", "canticos", "cantares", "ct", "cnt")),
    (23, "Isaías", ("isaias", "is", "isa")),
    (24, "Jeremias", ("jeremias", "jr", "jer")),
    (25, "Lamentações", ("lamentacoes", "lm", "lam")),
    (26, "Ezequiel", ("ezequiel", "ez", "eze")),
    (27, "Daniel", ("daniel", "dn", "dan")),
    (28, "Oseias", ("oseias", "os", "ose")),
    (29, "Joel", ("joel", "jl")),
    (30, "Amós", ("amos", "am")),
    (31, "Obadias", ("obadias", "ob", "abdias", "abd")),
    (32, "Jonas", ("jonas", "jn", "jon")),
    (33, "Miqueias", ("miqueias", "mq", "miq")),
    (34, "Naum", ("naum", "na")),
    (35, "Habacuque", ("habacuque", "hc", "hab")),
    (36, "Sofonias", ("sofonias", "sf", "sof")),
    (37, "Ageu", ("ageu", "ag")),
    (38, "Zacarias", ("zacarias", "zc", "zac")),
    (39, "Malaquias", ("malaquias", "ml", "mal")),
    (40, "Mateus", ("mateus", "mt", "mat")),
    (41, "Marcos", ("marcos", "mc", "mr")),
    (42, "Lucas", ("lucas", "lc", "lk")),
    (43, "João", ("joao", "jo", "jn")),
    (44, "Atos", ("atos", "atos dos apostolos", "at")),
    (45, "Romanos", ("romanos", "rm", "rom")),
    (46, "1 Coríntios", ("1 corintios", "1corintios", "1 cor", "1cor", "1 co", "1co", "i corintios")),
    (47, "2 Coríntios", ("2 corintios", "2corintios", "2 cor", "2cor", "2 co", "2co", "ii corintios")),
    (48, "Gálatas", ("galatas", "gl", "gal")),
    (49, "Efésios", ("efesios", "ef", "efe")),
    (50, "Filipenses", ("filipenses", "fp", "fl", "fil")),
    (51, "Colossenses", ("colossenses", "cl", "col")),
    (52, "1 Tessalonicenses", ("1 tessalonicenses", "1tessalonicenses", "1 ts", "1ts", "1 tes", "1tes")),
    (53, "2 Tessalonicenses", ("2 tessalonicenses", "2tessalonicenses", "2 ts", "2ts", "2 tes", "2tes")),
    (54, "1 Timóteo", ("1 timoteo", "1timoteo", "1 tm", "1tm", "1 tim", "1tim")),
    (55, "2 Timóteo", ("2 timoteo", "2timoteo", "2 tm", "2tm", "2 tim", "2tim")),
    (56, "Tito", ("tito", "tt")),
    (57, "Filemom", ("filemom", "filemon", "fm", "flm")),
    (58, "Hebreus", ("hebreus", "hb", "heb")),
    (59, "Tiago", ("tiago", "tg")),
    (60, "1 Pedro", ("1 pedro", "1pedro", "1 pd", "1pd", "1 pe", "1pe")),
    (61, "2 Pedro", ("2 pedro", "2pedro", "2 pd", "2pd", "2 pe", "2pe")),
    (62, "1 João", ("1 joao", "1joao", "1 jo", "1jo")),
    (63, "2 João", ("2 joao", "2joao", "2 jo", "2jo")),
    (64, "3 João", ("3 joao", "3joao", "3 jo", "3jo")),
    (65, "Judas", ("judas", "jd")),
    (66, "Apocalipse", ("apocalipse", "ap", "apoc")),
]


def _normalize_book_key(raw: str) -> str:
    nfd = unicodedata.normalize("NFD", raw.strip().lower())
    no_acc = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", no_acc.replace(".", "")).strip()


_BOOK_LOOKUP: dict[str, tuple[int, str]] = {}
for _nr, _cname, _aliases in _BOOK_ENTRIES:
    _BOOK_LOOKUP[_normalize_book_key(_cname)] = (_nr, _cname)
    for _alias in _aliases:
        # 'jo' colide entre Jó (18) e João (43); no Brasil/liturgia 'Jo' é João Evangelista.
        if _alias == "jo" and _nr == 18:
            continue
        _BOOK_LOOKUP[_alias] = (_nr, _cname)


def _expand_verse_spec(spec: str) -> list[int]:
    """Expande especificações como '1-3a.5.7-8b' para [1, 2, 3, 5, 7, 8]."""
    verses: list[int] = []
    seen: set[int] = set()
    cleaned = re.sub(r"(\d+)[a-zA-Z]+", r"\1", spec)
    for token in re.split(r"[.,]", cleaned):
        token = token.strip()
        if not token:
            continue
        if "-" in token:
            parts = token.split("-", 1)
            if parts[0].isdigit() and parts[1].isdigit():
                start_v, end_v = int(parts[0]), int(parts[1])
                for v in range(start_v, end_v + 1):
                    if v not in seen:
                        verses.append(v)
                        seen.add(v)
        elif token.isdigit():
            v = int(token)
            if v not in seen:
                verses.append(v)
                seen.add(v)
    return verses


def parse_reference(ref: str) -> tuple[int, str, list[tuple[int, list[int]]]] | None:
    """
    Faz parsing de referências bíblicas e litúrgicas em português.
    Retorna (book_nr, canonical_book_name, [(chapter, [verses]), ...]) ou None.
    """
    if not ref or not ref.strip():
        return None
    s = re.sub(r"\(\d+\)", "", ref.strip())  # ex: Sl 23(22),1-6 -> Sl 23,1-6
    m = re.match(r"^([1-3]?\s*[A-Za-zÀ-ÿ\s]+?)\s+(\d+.*)$", s)
    if not m:
        return None
    book_raw, rest = m.group(1), m.group(2)
    book_info = _BOOK_LOOKUP.get(_normalize_book_key(book_raw))
    if not book_info:
        return None
    book_nr, book_name = book_info

    segments: list[tuple[int, list[int]]] = []
    for part in rest.split(";"):
        part = part.strip()
        if not part:
            continue
        m_seg = re.match(r"^(\d+)\s*[:,]\s*(.+)$", part)
        if m_seg:
            chap = int(m_seg.group(1))
            vs = _expand_verse_spec(m_seg.group(2))
            if vs:
                segments.append((chap, vs))
        elif part.isdigit():
            segments.append((int(part), []))

    if not segments:
        return None
    return book_nr, book_name, segments


def _resolve_base_url() -> str:
    url = (BIBLE_API_URL or "").strip().rstrip("/")
    if not url or "bible-api.com" in url:
        return GETBIBLE_DEFAULT_URL
    return url


def _hash_text(text: str) -> str:
    """SHA-256 do texto normalizado para deduplicacao."""
    normalized = text.strip().lower()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def fetch_verse(reference: str | None = None, translation: str | None = None) -> dict | None:
    """
    Busca um versículo/trecho da GetBible v2 usando tradução livre permitida.

    Returns:
        dict com keys: reference, text, translation, attribution  |  None se falhar.
    """
    ref = reference or random.choice(POPULAR_VERSES)
    parsed = parse_reference(ref)
    if not parsed:
        log.warning(f"Referência bíblica não reconhecida: {ref}")
        return None

    book_nr, book_name, segments = parsed
    req_trans = (translation or BIBLE_TRANSLATION or "livre").strip().lower()
    trans = TRANSLATION_MAP.get(req_trans, "livre")
    attribution = TRANSLATION_ATTRIBUTION.get(trans, "Bíblia Livre (CC BY 3.0 BR)")
    base_url = _resolve_base_url()

    collected_parts: list[str] = []
    for chap, wanted_verses in segments:
        url = f"{base_url}/{trans}/{book_nr}/{chap}.json"
        try:
            log.info(f"Buscando: {ref} -> {url}")
            resp = requests.get(url, timeout=15)
            resp.raise_for_status()
            data = resp.json()
        except requests.RequestException as exc:
            log.error(f"Erro ao buscar {ref} ({url}): {exc}")
            return None

        raw_verses = data.get("verses", [])
        if not raw_verses:
            log.warning(f"Resposta vazia para: {ref}")
            return None

        if wanted_verses:
            verse_map = {int(v.get("verse", 0)): str(v.get("text", "")).strip() for v in raw_verses}
            for v_num in wanted_verses:
                v_txt = verse_map.get(v_num)
                if v_txt:
                    collected_parts.append(v_txt)
        else:
            collected_parts.extend(str(v.get("text", "")).strip() for v in raw_verses if v.get("text"))

    text = " ".join(collected_parts).replace("\xa0", " ")
    text = " ".join(text.split())
    if not text:
        log.warning(f"Nenhum versículo extraído para: {ref}")
        return None

    return {
        "reference": ref if ":" in ref or "," in ref else f"{book_name} {segments[0][0]}",
        "text": text,
        "translation": trans,
        "attribution": attribution,
    }


def collect_verses(db: DBManager, count: int = 5, theme: str = "general") -> list[dict]:
    """
    Coleta N versiculos unicos (deduplica pelo hash).
    theme: 'morning', 'evening' ou 'general'.
    Garante que nunca esgote o acervo através de filtragem inteligente e fallback dinâmico.
    """
    collected: list[dict] = []
    attempts = 0

    if theme in EMOTIONAL_POOLS:
        pool = list(EMOTIONAL_POOLS[theme])
    elif theme == "morning":
        pool = list(MORNING_VERSES)
    elif theme == "evening":
        pool = list(EVENING_VERSES)
    else:
        pool = list(POPULAR_VERSES)

    random.shuffle(pool)

    # 1. Prioriza referências que ainda não constam na tabela verses
    candidates = [r for r in pool if not db.verse_reference_exists(r)]

    # 2. Se todos os versículos do pool já foram coletados, gera candidatos dinâmicos
    if len(candidates) < count * 2:
        dynamic_refs: list[str] = []
        for _ in range(15):
            psalm_num = random.randint(1, 150)
            verse_num = random.randint(1, 6)
            dynamic_refs.append(f"Salmos {psalm_num}:{verse_num}")
        for _ in range(10):
            prov_num = random.randint(1, 31)
            verse_num = random.randint(1, 7)
            dynamic_refs.append(f"Provérbios {prov_num}:{verse_num}")
        dynamic_candidates = [r for r in dynamic_refs if not db.verse_reference_exists(r)]
        candidates.extend(dynamic_candidates)

    # Fallback final se tudo acima já existir: usa todo o pool embaralhado
    if not candidates:
        candidates = list(pool)
        random.shuffle(candidates)

    for ref in candidates:
        if len(collected) >= count:
            break
        attempts += 1

        verse = fetch_verse(ref)
        if not verse:
            continue

        content_hash = _hash_text(verse["text"])
        if db.verse_exists(content_hash):
            log.debug(f"Duplicata ignorada: {verse['reference']}")
            continue

        verse_id = db.insert_verse(
            source="bible_api",
            reference=verse["reference"],
            text=verse["text"],
            content_hash=content_hash,
            translation=verse.get("attribution", verse["translation"]),
        )
        verse["id"] = verse_id
        collected.append(verse)
        log.info(f"[green]Coletado:[/green] {verse['reference']}")

    log.info(f"Coleta finalizada: {len(collected)}/{count} versiculos novos ({attempts} tentativas)")
    return collected