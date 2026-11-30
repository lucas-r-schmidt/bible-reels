"""
src/media_gen/tts.py
--------------------
Geração de voz neural brasileira gratuita e de alta qualidade com Edge-TTS.
Suporta vozes:
  - pt-BR-AntonioNeural (Voz masculina profunda, ideal para reflexão bíblica)
  - pt-BR-FranciscaNeural (Voz feminina suave e acolhedora)
"""
import asyncio
import base64
import html
from pathlib import Path
import re
import subprocess
import edge_tts
import requests

from config.settings import GOOGLE_TTS_API_KEY, GOOGLE_TTS_VOICE_TYPE, TTS_PROVIDER
from src.utils.logger import get_logger

log = get_logger(__name__)

DEFAULT_VOICE = "pt-BR-AntonioNeural"
_warned_edge_tts = False


def select_voice_profile(
    source: str = "",
    reference: str = "",
    text: str = "",
    narrator_style: str = "",
    channel_niche: str = "catholic",
) -> tuple[str, str, str]:
    """
    Retorna o perfil ideal de locução neural (voz, rate, pitch) conforme matriz editorial:
    1. Evangelho do Dia: Masculina solene (pt-BR-AntonioNeural -> Chirp3-HD-Fenrir / Neural2-B)
    2. Salmo do Dia: Masculina solene reflexiva
    3. Santo do Dia: Alternada (Feminina para santas/marianas; Masculina para santos homens)
    4. Orações & Novenas: Feminina para invocações marianas/santas; Masculina para orações canônicas gerais
    """
    comb = f"{source} {reference} {text}".lower()
    style_norm = (narrator_style or "").strip().lower()
    is_gospel = (channel_niche or "").lower().strip() == "gospel"

    # 0a. Oração contemplativa da manhã (cadência lenta, acolhedora e meditativa)
    if source in ("contemplative_prayer", "morning_prayer"):
        return "pt-BR-AntonioNeural", "-6%", "-2Hz"

    # 0. Modo mascote fixo (Mentor Davi no Gospel / Frei Lucas no Católico)
    if style_norm == "mascot":
        return ("pt-BR-AntonioNeural", "-4%", "-2Hz") if is_gospel else ("pt-BR-AntonioNeural", "-5%", "-2Hz")

    # 1. Regra estrita: Evangelho do Dia sempre masculina solene
    if source in ("gospel", "evangelho") or "evangelho" in comb:
        return "pt-BR-AntonioNeural", "-5%", "-2Hz"

    # 2. Regra estrita: Salmo do Dia sempre masculina solene
    if source in ("psalm", "salmo") or any(k in comb for k in ("salmo", "salmos", "sl ")):
        return "pt-BR-AntonioNeural", "-5%", "-2Hz"

    # 3. Detecção de figura feminina / mariana para Santo do Dia, Orações e Novenas
    female_saint_terms = (
        r"\b(santa|beata|madre|irmã|irma|virgem|senhora|nossa senhora|aparecida|"
        r"fátima|fatima|madonna|rosário|rosario|maria|catarina|rita|dulce|clara|"
        r"teresa|teresinha|monica|mônica|helena|cecilia|cecília|lucia|lúcia|faustina|ines|inês)\b"
    )
    is_female = bool(re.search(female_saint_terms, comb))

    # 4. Santo do Dia: Alterna voz conforme o gênero do santo
    if (
        source in ("saint", "santo")
        or "santo do dia" in comb
        or any(k in (reference or "").lower() for k in ("santo", "santa", "são", "sao", "beato", "beata"))
    ):
        if is_female:
            return "pt-BR-FranciscaNeural", "-4%", "-1Hz"
        return "pt-BR-AntonioNeural", "-2%", "-1Hz"

    # 5. Orações e Novenas: feminina se mariana/santa; masculina se geral/homem
    if source in ("prayer", "novena") or any(k in comb for k in ("oração", "oracao", "novena")):
        if is_female:
            return "pt-BR-FranciscaNeural", "-4%", "-1Hz"
        return "pt-BR-AntonioNeural", "-5%", "-2Hz"

    return DEFAULT_VOICE, "+0%", "+0Hz"


ABBREVIATIONS = {
    "gn": "Gênesis", "gen": "Gênesis", "ex": "Êxodo", "êx": "Êxodo", "lv": "Levítico", "nm": "Números",
    "dt": "Deuteronômio", "js": "Josué", "jz": "Juízes", "rt": "Rute",
    "1sm": "Primeiro Samuel", "2sm": "Segundo Samuel", "1rs": "Primeiro Reis", "2rs": "Segundo Reis",
    "1cr": "Primeiro Crônicas", "2cr": "Segundo Crônicas", "ed": "Esdras", "ne": "Neemias",
    "et": "Ester", "jó": "Jó", "sl": "Salmos", "sal": "Salmos", "pv": "Provérbios", "ec": "Eclesiastes",
    "ecl": "Eclesiastes", "eclo": "Eclesiástico", "si": "Sirácida", "sb": "Sabedoria", "sab": "Sabedoria",
    "ct": "Cantares", "is": "Isaías", "jr": "Jeremias", "lm": "Lamentações", "br": "Baruc", "ez": "Ezequiel",
    "dn": "Daniel", "os": "Oséias", "jl": "Joel", "am": "Amós", "ob": "Obadias",
    "jn": "Jonas", "mq": "Miqueias", "na": "Naum", "hc": "Habacuque", "sf": "Sofonias",
    "ag": "Ageu", "zc": "Zacarias", "ml": "Malaquias",
    "mt": "Mateus", "mat": "Mateus", "mateus": "Mateus",
    "mc": "Marcos", "mar": "Marcos", "marcos": "Marcos",
    "lc": "Lucas", "luc": "Lucas", "lucas": "Lucas",
    "jo": "João", "joao": "João", "joão": "João",
    "at": "Atos", "atos": "Atos", "rm": "Romanos", "rom": "Romanos",
    "1co": "Primeira Coríntios", "1cor": "Primeira Coríntios",
    "2co": "Segunda Coríntios", "2cor": "Segunda Coríntios",
    "gl": "Gálatas", "gal": "Gálatas", "ef": "Efésios", "efe": "Efésios",
    "fp": "Filipenses", "fl": "Filipenses", "fil": "Filipenses",
    "cl": "Colossenses", "col": "Colossenses",
    "1ts": "Primeira Tessalonicenses", "1tes": "Primeira Tessalonicenses",
    "2ts": "Segunda Tessalonicenses", "2tes": "Segunda Tessalonicenses",
    "1tm": "Primeira Timóteo", "1tim": "Primeira Timóteo",
    "2tm": "Segunda Timóteo", "2tim": "Segunda Timóteo",
    "tt": "Tito", "fm": "Filemom",
    "hb": "Hebreus", "heb": "Hebreus", "tg": "Tiago", "tia": "Tiago",
    "1pe": "Primeiro Pedro", "1ped": "Primeiro Pedro",
    "2pe": "Segundo Pedro", "2ped": "Segundo Pedro",
    "1jo": "Primeiro João", "2jo": "Segundo João", "3jo": "Terceiro João", "jd": "Judas",
    "ap": "Apocalipse", "apoc": "Apocalipse"
}

MASC_BOOKS = {
    "samuel", "reis", "cronicas", "crônicas", "tessalonicenses",
    "timoteo", "timóteo", "pedro", "joao", "joão"
}


def expand_book_title(prefix: str, book: str) -> str:
    """Expande nomes abreviados e ajusta numerais ordinais (ex: '1 Coríntios' -> 'Primeira Coríntios')."""
    cleaned_book = book.strip()
    cleaned_prefix = prefix.strip() if prefix else ""

    combined_key = f"{cleaned_prefix}{cleaned_book}".lower().replace(" ", "")
    if combined_key in ABBREVIATIONS:
        return ABBREVIATIONS[combined_key]
    if cleaned_book.lower() in ABBREVIATIONS:
        return ABBREVIATIONS[cleaned_book.lower()]

    if cleaned_prefix:
        b_norm = cleaned_book.lower()
        is_masc = any(b_norm.startswith(m) for m in MASC_BOOKS)
        if "1" in cleaned_prefix:
            pref = "Primeiro" if is_masc else "Primeira"
        elif "2" in cleaned_prefix:
            pref = "Segundo" if is_masc else "Segunda"
        elif "3" in cleaned_prefix:
            pref = "Terceiro" if is_masc else "Terceira"
        else:
            pref = cleaned_prefix
        return f"{pref} {cleaned_book}"

    return cleaned_book


def convert_biblical_references(text: str) -> str:
    """
    Converte referências bíblicas escritas para pronúncia natural em voz alta.
    Suporta padrão com dois-pontos (João 3:16) e padrão litúrgico católico com vírgula (Lc 12,39-48).
    Exemplos:
      'Marcos 10: 2-4'                   -> 'Marcos, capítulo 10, versículos de 2 a 4'
      'Lc 12,39-48'                      -> 'Lucas, capítulo 12, versículos de 39 a 48'
      'Evangelho (Lc 12,39-48) - 21/10'  -> 'Evangelho segundo São Lucas, capítulo 12, versículos de 39 a 48'
      'Salmos 23:1-3'                    -> 'Salmos, capítulo 23, versículos de 1 a 3'
    """
    # 1. Trata títulos litúrgicos como 'Evangelho (Lc 12,39-48) - 21/10'
    m_liturg = re.search(r"Evangelho\s*\((?:([1-3]|1ª|2ª|3ª)?\s*([A-Za-zÀ-ÿ]+)\s*(\d+)\s*[,:]\s*(\d+)(?:[-–—eàa](\d+))?)\)(?:\s*-\s*\d{1,2}/\d{1,2})?", text, re.IGNORECASE)
    if m_liturg:
        pref = m_liturg.group(1) or ""
        bk = m_liturg.group(2)
        c = m_liturg.group(3)
        vs = m_liturg.group(4)
        ve = m_liturg.group(5)
        full_b = expand_book_title(pref, bk)
        saint_b = f"São {full_b}" if full_b in ("Mateus", "Marcos", "Lucas", "João") else full_b
        v_phrase = f"versículos de {vs} a {ve}" if ve else f"versículo {vs}"
        liturg_speech = f"Evangelho segundo {saint_b}, capítulo {c}, {v_phrase}."
        text = text[:m_liturg.start()] + liturg_speech + text[m_liturg.end():]

    def _repl_ref(m: re.Match) -> str:
        prefix = m.group(1) or ""
        book = m.group(2)
        cap = m.group(3).strip()
        v_start = m.group(4).strip()
        v_end = m.group(5)
        v_extra = m.group(6)

        full_book = expand_book_title(prefix, book)

        if v_end:
            v_text = f"versículos de {v_start} a {v_end.strip()}"
        elif v_extra:
            v_text = f"versículos {v_start} e {v_extra.strip()}"
        else:
            v_text = f"versículo {v_start}"

        return f"{full_book}, capítulo {cap}, {v_text}."

    # Aceita tanto ':' quanto ',' como separador capítulo-versículo
    pattern = re.compile(
        r"\b(?:([1-3]|1ª|2ª|3ª|1º|2º|3º)\s*)?"
        r"([A-Za-zÀ-ÿ]+)\s*"
        r"(\d+)\s*[:,]\s*"
        r"(\d+)"
        r"(?:"
        r"(?:\s*[-–—eàa]\s*|\s+a\s+)(\d+)"
        r"|"
        r"(?:\s*,\s*|\s+e\s+)(\d+)"
        r")?",
        re.IGNORECASE
    )

    text = pattern.sub(_repl_ref, text)

    # Trata citações isoladas de versículos como 'vs. 2-4' ou 'v. 16'
    text = re.sub(r"\b(?:vs\.|versículos)\s*(\d+)\s*[-–—]\s*(\d+)", r"versículos de \1 a \2", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(?:v\.|versículo)\s*(\d+)", r"versículo \1", text, flags=re.IGNORECASE)

    # Caso reste algum padrão numérico de capítulo e versículo isolado: ' 10: 2-4' ou ' 10, 2-4'
    text = re.sub(r"(?<=\s)(\d+)\s*[:,]\s*(\d+)\s*[-–—]\s*(\d+)", r"capítulo \1, versículos de \2 a \3", text)
    text = re.sub(r"(?<=\s)(\d+)\s*[:,]\s*(\d+)", r"capítulo \1, versículo \2", text)

    # Limpa referências remanescentes entre parênteses como '(Lucas, capítulo 12, versículos de 39 a 48.)'
    text = re.sub(r"\(([^()]*capítulo[^()]*)\)", r"\1", text)
    # Limpa datas residuais no final da referência (ex: '- 21/10')
    text = re.sub(r"\s*-\s*\d{1,2}/\d{1,2}\b", "", text)

    return text


def normalize_years_for_speech(text: str) -> str:
    """
    Normaliza menções e intervalos de anos para locução humana natural no TTS:
    - '(1569 -1570)' ou '(1569 - 1570)' -> ', de 1569 a 1570,'
    - 'entre (1569 -1570)' ou 'entre 1569 - 1570' -> 'entre 1569 e 1570'
    - 'em (1569 -1570)' -> 'de 1569 a 1570'
    - '(1570)' -> ' 1570 '
    - '1569 -1570' ou '1569-1570' -> 'de 1569 a 1570'
    - Elimina parênteses remanescentes para evitar 'abre parênteses' no Edge-TTS.
    """
    # 1. Caso com 'entre': entre (1569 -1570) ou entre 1569 - 1570 -> entre 1569 e 1570
    text = re.sub(r"\bentre\s*\(?\s*(\d{3,4})\s*[-–—aA]\s*(\d{3,4})\s*\)?", r"entre \1 e \2", text, flags=re.IGNORECASE)

    # 2. Caso com 'em': em (1569 -1570) ou em 1569 - 1570 -> de 1569 a 1570
    text = re.sub(r"\bem\s*\(?\s*(\d{3,4})\s*[-–—aA]\s*(\d{3,4})\s*\)?", r"de \1 a \2", text, flags=re.IGNORECASE)

    # 3. Anos em parênteses: (1569 -1570), (1569 - 1570), (1569-1570), (1569 a 1570)
    text = re.sub(r"\(\s*(\d{3,4})\s*[-–—aA]\s*(\d{3,4})\s*\)", r", de \1 a \2,", text)

    # 4. Anos isolados em parênteses: (1570) -> 1570
    text = re.sub(r"\(\s*(\d{3,4})\s*\)", r" \1 ", text)

    # 5. Intervalos soltos de anos
    text = re.sub(r"(?<=\bde\s)(\d{3,4})\s*[-–—]\s*(\d{3,4})\b", r"\1 a \2", text, flags=re.IGNORECASE)
    text = re.sub(r"(?<=\bdesde\s)(\d{3,4})\s*[-–—]\s*(\d{3,4})\b", r"\1 até \2", text, flags=re.IGNORECASE)
    text = re.sub(r"(?<=\b)(\d{3,4})\s*[-–—]\s*(\d{3,4})\b", r"de \1 a \2", text)

    # 6. Remove qualquer parênteses remanescente no texto falado
    text = text.replace("(", ", ").replace(")", ", ")
    text = re.sub(r"\s*,\s*", ", ", text)
    text = re.sub(r"\s*,\s*,+", ", ", text)
    text = re.sub(r"\s*,\s*\.", ".", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


PHONETIC_AND_ACCENT_MAP: dict[str, str] = {
    "parabola": "parábola",
    "parabolas": "parábolas",
    "discipulo": "discípulo",
    "discipulos": "discípulos",
    "apostolo": "apóstolo",
    "apostolos": "apóstolos",
    "versiculo": "versículo",
    "versiculos": "versículos",
    "capitulo": "capítulo",
    "capitulos": "capítulos",
    "espirito": "espírito",
    "espiritos": "espíritos",
    "sacrificio": "sacrifício",
    "sacrificios": "sacrifícios",
    "beneficio": "benefício",
    "beneficios": "benefícios",
    "oraculo": "oráculo",
    "oraculos": "oráculos",
    "prodigio": "prodígio",
    "prodigios": "prodígios",
    "canonico": "canônico",
    "canonicos": "canônicos",
    "santissimo": "santíssimo",
    "altissimo": "altíssimo",
    "bencao": "bênção",
    "bencaos": "bênçãos",
    "benção": "bênção",
    "bençãos": "bênçãos",
    "misericordia": "misericórdia",
    "misericordias": "misericórdias",
    "providencia": "providência",
    "paciencia": "paciência",
    "gloria": "glória",
    "glorias": "glórias",
    "graca": "graça",
    "gracas": "graças",
    "oracao": "oração",
    "oracoes": "orações",
    "coracao": "coração",
    "coracoes": "corações",
    "comunhao": "comunhão",
    "ressurreicao": "ressurreição",
    "crucificacao": "crucificação",
    "propiciacao": "propiciação",
    "expiacao": "expiação",
    "intercessao": "intercessão",
    "consagracao": "consagração",
    "perdao": "perdão",
    "salvacao": "salvação",
    "tentacao": "tentação",
    "tentacoes": "tentações",
    "tribulacao": "tribulação",
    "tribulacoes": "tribulações",
    "visao": "visão",
    "visoes": "visões",
    "aflicao": "aflição",
    "aflicoes": "aflições",
    "reconciliacao": "reconciliação",
    "santificacao": "santificação",
    "anunciacao": "anunciação",
    "assuncao": "assunção",
    "amem": "amém",
    "santuario": "santuário",
    "santuarios": "santuários",
    "tabernaculo": "tabernáculo",
    "tabernaculos": "tabernáculos",
    "calice": "cálice",
    "hostia": "hóstia",
    "evangelho": "Evangelho",
    "evangelista": "evangelista",
    "evangelistas": "evangelistas",
    "biblia": "Bíblia",
    "jerusalem": "Jerusalém",
    "belem": "Belém",
    "nazare": "Nazaré",
    "galileia": "Galileia",
    "galiléia": "Galileia",
    "cafarnaum": "Cafarnaum",
    "jordao": "Jordão",
    "salomao": "Salomão",
    "abraao": "Abraão",
    "canaa": "Canaã",
    "simao": "Simão",
    "tome": "Tomé",
    "isaias": "Isaías",
    "moises": "Moisés",
    "farao": "Faraó",
    "genesis": "Gênesis",
    "exodo": "Êxodo",
    "levitico": "Levítico",
    "numeros": "Números",
    "deuteronomio": "Deuteronômio",
}

_PHONETIC_PATTERN = re.compile(
    r"\b(" + "|".join(re.escape(k) for k in PHONETIC_AND_ACCENT_MAP.keys()) + r")\b",
    re.IGNORECASE,
)


def _match_case(src: str, tgt: str) -> str:
    """Preserva a capitalização original (tudo maiúsculo, capitalizado ou minúsculo, exceto nomes próprios)."""
    if src.isupper():
        return tgt.upper()
    if tgt and tgt[0].isupper():
        return tgt
    if src and src[0].isupper():
        return tgt.capitalize()
    return tgt.lower()


def normalize_pronunciation_and_accents(text: str) -> str:
    """
    Corrige acentuação ausente, pronúncias distorcidas e abreviações litúrgicas/bíblicas:
    - Palavras sem acento que o TTS lê oxítonas ('parabola' -> 'parábola', 'discipulo' -> 'discípulo')
    - Nomes bíblicos e topônimos ('jerusalem' -> 'Jerusalém', 'moises' -> 'Moisés')
    - Abreviações litúrgicas ('v. 12' -> 'versículo 12', 'cap. 5' -> 'capítulo 5', 'séc. IV' -> 'século IV')
    - Termos sacros ('YHWH' / 'Yahweh' -> 'Javé')
    """
    if not text:
        return ""

    # 1. Abreviações que os motores TTS soletram ou leem errado
    text = re.sub(r"\b[vV][sS]\.\s*(\d+)", r"versículos \1", text)
    text = re.sub(r"\b[vV]\.\s*(\d+)", r"versículo \1", text)
    text = re.sub(r"\b[cC]ap\.\s*(\d+)", r"capítulo \1", text)
    text = re.sub(r"\b[sS]éc\.\s*([IVXLCDM\d]+)", r"século \1", text)
    text = re.sub(r"\b[dD]\.[cC]\.", "depois de Cristo", text)
    text = re.sub(r"\b[aA]\.[cC]\.", "antes de Cristo", text)
    text = re.sub(r"\b[cC]f\.\b", "conforme", text)
    text = re.sub(r"\b[pP]\.[eE]x\.\b", "por exemplo", text)
    text = re.sub(r"\b[eE]tc\.\b", "e assim por diante", text)
    text = re.sub(r"\b(YHWH|Yahweh|Iahweh)\b", "Javé", text, flags=re.IGNORECASE)

    # 2. Substituição fonética e de acentuação de vocábulos
    return _PHONETIC_PATTERN.sub(
        lambda m: _match_case(m.group(1), PHONETIC_AND_ACCENT_MAP[m.group(1).lower()]),
        text,
    )


def clean_text_for_speech(raw_text: str) -> str:
    """Limpa hashtags e converte referências bíblicas e anos para uma leitura falada humana."""
    # 1. Remove hashtags das redes sociais
    text = re.sub(r"#\S+", "", raw_text)

    # 2. Converte citações bíblicas (ex: Marcos 10: 2-4, Lc 12,39-48) antes de remover traços
    text = convert_biblical_references(text)

    # 3. Transforma quebras de linha em pausas de frase
    text = re.sub(r"\n+", ". ", text)

    # 4. Remove números de versículos litúrgicos embutidos no meio do texto
    # Ex: '39 "Ficai certos:' -> '"Ficai certos:', ': 39 "' -> ': "'
    text = re.sub(r"(?<=\s)\d+\s*(?=[\"“«A-ZÀ-Ú])", "", text)
    text = re.sub(r"(?<=[:—–-])\s*\d+\s*(?=[\"“«A-ZÀ-Ú])", " ", text)

    # 5. Converte intervalos e menções de anos (ex: 1569 -1570 -> de 1569 a 1570)
    text = normalize_years_for_speech(text)

    # 6. Normaliza vocábulos e acentos para pronúncia impecável no TTS
    text = normalize_pronunciation_and_accents(text)

    # 7. Remove traços decorativos restantes
    text = text.replace("—", " ").replace("–", " ")
    text = re.sub(r"(?<!\d)-(?!\d)", " ", text)

    # 8. Normaliza pontuação e espaços múltiplos
    text = re.sub(r"\.+", ".", text)
    text = re.sub(r"\s*,\s*", ", ", text)
    text = re.sub(r"\s*\.\s*", ". ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def format_ass_time(seconds: float) -> str:
    """Converte segundos em string de timestamp ASS (H:MM:SS.cs)."""
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    centis = int(round((seconds - int(seconds)) * 100))
    if centis >= 100:
        secs += 1
        centis = 0
    return f"{hrs}:{mins:02d}:{secs:02d}.{centis:02d}"


def split_sentence_into_subtitles(text: str, max_words: int = 8, max_chars: int = 42) -> list[list[str]]:
    """
    Divide a fala em linhas completas o suficiente para transmitir a história,
    sem fragmentar o texto em pequenos pedaços de apenas 3 a 5 palavras.
    """
    words = text.strip().split()
    if not words:
        return []
    chunks: list[list[str]] = []
    curr: list[str] = []
    curr_len = 0
    for w in words:
        break_punct = False
        if curr and len(curr) >= 2 and curr[-1].endswith((",", ";", ":", ".", "!", "?", "—")):
            break_punct = True

        if curr and (break_punct or len(curr) >= max_words or (curr_len + len(w) + 1 > max_chars)):
            chunks.append(curr)
            curr = [w]
            curr_len = len(w)
        else:
            curr.append(w)
            curr_len += len(w) + 1
    if curr:
        chunks.append(curr)
    return chunks


def build_ass_file(
    sentences: list[tuple[float, float, str]],
    output_path: Path,
    subtitle_style: str = "default",
) -> Path | None:
    """
    Gera arquivo de legendas no padrão ASS (Advanced SubStation Alpha)
    com efeito dinâmico Karaoke. Suporta estilo 'default' (Dourado clássico) e
    'compact_prayer' (Blocos curtos de 2-4 palavras, Amarelo vibrante, Itálico bold, MarginV=380).
    """
    is_compact = subtitle_style == "compact_prayer"
    style_name = "KaraokeCompact" if is_compact else "Karaoke"

    if is_compact:
        # Estilo Oração Contemplativa: Montserrat Itálico Bold, amarelo vibrante (&H0000EAFF),
        # contorno forte (4.5), MarginV=380 (acima do rodapé e botões do Shorts/Reels)
        style_line = "Style: KaraokeCompact,Montserrat,62,&H0000EAFF,&H00FFFFFF,&H00000000,&H80000000,-1,-1,0,0,100,100,0,0,1,4.5,2.0,2,80,80,380,1"
        max_words = 4
        max_chars = 24
    else:
        style_line = "Style: Karaoke,Montserrat,54,&H002FD4FF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,3.5,1.5,5,90,90,0,1"
        max_words = 8
        max_chars = 42

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
{style_line}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: list[str] = []
    for s_start, s_dur, text in sentences:
        clean_s = text.strip()
        if not clean_s:
            continue
        chunks = split_sentence_into_subtitles(clean_s, max_words=max_words, max_chars=max_chars)
        if not chunks:
            continue

        words = clean_s.split()
        total_sentence_chars = max(1, sum(len(w) for w in words))
        c_start = s_start

        for chunk in chunks:
            chunk_chars = sum(len(w) for w in chunk)
            c_dur = s_dur * (chunk_chars / total_sentence_chars)
            c_end = c_start + c_dur

            total_cs = max(10, int(round(c_dur * 100)))
            w_cs_list: list[int] = []
            for w in chunk:
                w_cs = max(10, int(round((len(w) / max(1, chunk_chars)) * total_cs)))
                w_cs_list.append(w_cs)
            diff = total_cs - sum(w_cs_list)
            if w_cs_list:
                w_cs_list[-1] = max(10, w_cs_list[-1] + diff)

            k_parts = [f"{{\\k{cs}}}{w}" for w, cs in zip(chunk, w_cs_list)]
            k_text = " ".join(k_parts)
            line = f"Dialogue: 0,{format_ass_time(c_start)},{format_ass_time(c_end)},{style_name},,0,0,0,,{k_text}"
            events.append(line)
            c_start = c_end

    output_path.parent.mkdir(parents=True, exist_ok=True)
    full_content = header + "\n".join(events) + "\n"
    output_path.write_text(full_content, encoding="utf-8")
    log.info(f"Legendas ASS karaoke geradas: {output_path.name} ({len(events)} blocos de texto, estilo={subtitle_style})")
    return output_path


async def _async_generate_speech(
    text: str,
    output_path: Path,
    voice: str,
    rate: str = "+0%",
    pitch: str = "+0Hz"
) -> tuple[bool, list[tuple[float, float, str]]]:
    voices_to_try = [voice]
    alt_voice = "pt-BR-FranciscaNeural" if voice != "pt-BR-FranciscaNeural" else "pt-BR-AntonioNeural"
    voices_to_try.append(alt_voice)

    clean = clean_text_for_speech(text)
    if not clean:
        return False, []

    output_path.parent.mkdir(parents=True, exist_ok=True)
    for v in voices_to_try:
        try:
            communicate = edge_tts.Communicate(clean, v, rate=rate, pitch=pitch)
            audio = bytearray()
            sentences: list[tuple[float, float, str]] = []
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    audio.extend(chunk["data"])
                elif chunk["type"] == "SentenceBoundary":
                    s_sec = chunk["offset"] / 10_000_000
                    d_sec = chunk["duration"] / 10_000_000
                    sentences.append((s_sec, d_sec, chunk["text"]))

            if len(audio) > 500:
                output_path.write_bytes(audio)
                log.info(f"Edge-TTS gerado com voz {v} ({len(sentences)} frases capturadas)")
                return True, sentences
        except Exception as exc:
            log.warning(f"Erro no Edge-TTS com {v}: {exc}. Tentando próxima opção...")
    return False, []


def _map_google_voice(edge_voice: str, voice_type: str = "") -> str:
    """Mapeia voz Edge-TTS para voz oficial Google Cloud TTS pt-BR (Chirp3-HD, Neural2 ou WaveNet)."""
    vtype = (voice_type or GOOGLE_TTS_VOICE_TYPE or "neural2").strip()
    if vtype.startswith("pt-BR-"):
        return vtype
    if (edge_voice or "").startswith("pt-BR-Chirp") or (edge_voice or "").startswith("pt-BR-Neural"):
        return edge_voice

    is_female = any(k in (edge_voice or "").lower() for k in ("francisca", "thalita", "kore", "aoede", "neural2-a", "wavenet-a"))
    vtype_low = vtype.lower()
    if "chirp" in vtype_low:
        return "pt-BR-Chirp3-HD-Kore" if is_female else "pt-BR-Chirp3-HD-Fenrir"
    if vtype_low == "wavenet":
        return "pt-BR-Wavenet-A" if is_female else "pt-BR-Wavenet-B"
    return "pt-BR-Neural2-A" if is_female else "pt-BR-Neural2-B"


def _parse_google_speaking_rate(rate: str) -> float:
    m = re.search(r"([+-]?\d+(?:\.\d+)?)\s*%", rate or "")
    if not m:
        return 1.0
    val = 1.0 + (float(m.group(1)) / 100.0)
    return max(0.75, min(1.35, round(val, 3)))


def _parse_google_pitch(pitch: str) -> float:
    m = re.search(r"([+-]?\d+(?:\.\d+)?)", pitch or "")
    if not m:
        return 0.0
    # Converte ajuste suave em Hz (~-2Hz) para semitons leves (-1.0)
    val = float(m.group(1)) * 0.5
    return max(-4.0, min(4.0, round(val, 2)))


def _build_google_ssml_with_marks(clean_text: str) -> tuple[str, list[str]]:
    """Quebra o texto em frases naturais e insere <mark name="sN"/> para sincronia Karaoke."""
    raw_sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", clean_text) if s.strip()]
    if not raw_sents:
        raw_sents = [clean_text]
    parts = [f'<mark name="s{idx}"/>{html.escape(seg)}' for idx, seg in enumerate(raw_sents)]
    return f"<speak>{' '.join(parts)}</speak>", raw_sents


def _generate_google_tts(
    text: str,
    output_path: Path,
    voice: str,
    rate: str = "+0%",
    pitch: str = "+0Hz",
    api_key: str | None = None,
) -> tuple[bool, list[tuple[float, float, str]]]:
    """Sintetiza áudio MP3 + timestamps de frase via Google Cloud Text-to-Speech API (v1beta1 REST)."""
    eff_key = (GOOGLE_TTS_API_KEY if api_key is None else api_key).strip()
    if not eff_key:
        return False, []

    clean = clean_text_for_speech(text)
    if not clean:
        return False, []

    g_voice = _map_google_voice(voice)
    speaking_rate = _parse_google_speaking_rate(rate)
    g_pitch = _parse_google_pitch(pitch)
    ssml, raw_sents = _build_google_ssml_with_marks(clean)

    audio_config: dict[str, Any] = {
        "audioEncoding": "MP3",
        "speakingRate": speaking_rate,
    }
    if "chirp" not in g_voice.lower():
        audio_config["pitch"] = g_pitch

    payload = {
        "input": {"ssml": ssml},
        "voice": {"languageCode": "pt-BR", "name": g_voice},
        "audioConfig": audio_config,
        "enableTimePointing": ["SSML_MARK"],
    }

    try:
        resp = requests.post(
            f"https://texttospeech.googleapis.com/v1beta1/text:synthesize?key={eff_key}",
            json=payload,
            timeout=25,
        )
        if resp.status_code != 200:
            err_snip = resp.text[:220].replace("\n", " ")
            log.warning(f"Google Cloud TTS HTTP {resp.status_code}: {err_snip}")
            return False, []

        data = resp.json()
        audio_b64 = data.get("audioContent") or ""
        if not audio_b64:
            return False, []
        audio_bytes = base64.b64decode(audio_b64)
        if len(audio_bytes) <= 500:
            return False, []

        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(audio_bytes)

        total_dur = _get_audio_duration_seconds(output_path)
        if total_dur <= 0:
            total_dur = max(2.0, len(clean.split()) / 2.5)

        tp_map: dict[str, float] = {}
        for tp in data.get("timepoints") or []:
            mname = tp.get("markName")
            tsec = tp.get("timeSeconds")
            if isinstance(mname, str) and isinstance(tsec, (int, float)):
                tp_map[mname] = float(tsec)

        sentences: list[tuple[float, float, str]] = []
        if tp_map:
            starts = [tp_map.get(f"s{i}", None) for i in range(len(raw_sents))]
            for i, seg in enumerate(raw_sents):
                st = starts[i] if starts[i] is not None else (0.0 if i == 0 else sentences[-1][0] + sentences[-1][1])
                nxt = None
                for j in range(i + 1, len(raw_sents)):
                    if starts[j] is not None:
                        nxt = starts[j]
                        break
                end = nxt if nxt is not None else total_dur
                dur_seg = max(0.35, end - st)
                sentences.append((st, dur_seg, seg))
        else:
            # Fallback proporcional para modelos sem timepoints SSML (como Chirp3-HD)
            total_chars = sum(max(1, len(s)) for s in raw_sents)
            curr_time = 0.0
            for seg in raw_sents:
                weight = max(1, len(seg)) / float(total_chars)
                seg_dur = max(0.4, round(weight * total_dur, 3))
                sentences.append((round(curr_time, 3), seg_dur, seg))
                curr_time += seg_dur

        log.info(f"Google Cloud TTS gerado com voz {g_voice} ({len(sentences)} frases sincronizadas)")
        return True, sentences
    except Exception as exc:
        log.warning(f"Erro no Google Cloud TTS ({exc}). Acionando fallback...")
        return False, []


def _generate_narration_segment(
    text: str,
    output_path: Path,
    voice: str = DEFAULT_VOICE,
    rate: str = "+0%",
    pitch: str = "+0Hz"
) -> tuple[Path | None, list[tuple[float, float, str]]]:
    """Gera áudio e metadados de sincronia: Google Cloud TTS (oficial) -> Edge-TTS -> gTTS."""
    global _warned_edge_tts

    # 0. Provedor oficial comercial: Google Cloud Text-to-Speech (1M Neural2 / 4M WaveNet chars grátis/mês)
    if TTS_PROVIDER in ("google", "google_cloud", "auto") and GOOGLE_TTS_API_KEY:
        ok_g, sents_g = _generate_google_tts(text, output_path, voice, rate=rate, pitch=pitch)
        if ok_g and output_path.is_file() and output_path.stat().st_size > 500:
            log.info(f"Narração oficial Google Cloud TTS gerada com sucesso: {output_path.name}")
            return output_path, sents_g

    if TTS_PROVIDER == "edge_tts" and not _warned_edge_tts:
        _warned_edge_tts = True
        log.warning(
            "TTS_PROVIDER=edge_tts usa endpoint não oficial da Microsoft; "
            "para uso comercial/monetizado em escala, migre para Azure Speech ou Google Cloud TTS."
        )
    # 1. Fallback Edge-TTS (Vozes Neurais com marcação de tempo)
    try:
        success, sentences = asyncio.run(_async_generate_speech(text, output_path, voice, rate=rate, pitch=pitch))
        if success and output_path.is_file() and output_path.stat().st_size > 500:
            log.info(f"Narração neural Edge-TTS gerada com sucesso: {output_path.name}")
            return output_path, sentences
    except Exception as exc:
        log.warning(f"Falha no Edge-TTS ({exc}). Acionando fallback gTTS...")

    # 2. Fallback de alta disponibilidade via gTTS (Google Text-to-Speech)
    try:
        from gtts import gTTS
        clean = clean_text_for_speech(text)
        if clean:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            tts = gTTS(text=clean, lang="pt", tld="com.br")
            tts.save(str(output_path))
            if output_path.is_file() and output_path.stat().st_size > 500:
                log.info(f"Narração gerada via fallback gTTS (pt-BR): {output_path.name}")
                words = clean.split()
                est_dur = max(2.0, len(words) / 2.5)
                sentences = [(0.0, est_dur, clean)]
                return output_path, sentences
    except Exception as exc_gtts:
        log.error(f"Falha também no fallback gTTS: {exc_gtts}")

    return None, []


def _get_audio_duration_seconds(path: Path) -> float:
    """Lê a duração exata do arquivo de áudio via ffprobe."""
    try:
        cmd = [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path)
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=5)
        if res.returncode == 0 and res.stdout.strip():
            return float(res.stdout.strip())
    except Exception:
        pass
    return 0.0


def generate_narration(
    text: str,
    output_path: Path,
    voice: str = DEFAULT_VOICE,
    ass_output_path: Path | None = None,
    rate: str = "+0%",
    pitch: str = "+0Hz",
    subtitle_style: str = "default",
) -> Path | None:
    """
    Gera áudio da narração sincronizado e opcionalmente exporta arquivo de legendas ASS.
    Suporta marcadores solenes de pausa [PAUSE:segundos] intercalando silêncio acústico via FFmpeg.
    """
    if "[PAUSE" not in text:
        audio_res, sentences = _generate_narration_segment(text, output_path, voice, rate=rate, pitch=pitch)
        if audio_res and ass_output_path and sentences:
            build_ass_file(sentences, ass_output_path, subtitle_style=subtitle_style)
        return audio_res

    # Divide pelos marcadores de pausa (ex: [PAUSE:1.5] ou [PAUSE])
    raw_parts = re.split(r"\[PAUSE(?::([\d.]+))?\]", text)
    segments: list[str] = []
    pauses: list[float] = []
    idx = 0
    while idx < len(raw_parts):
        seg = (raw_parts[idx] or "").strip()
        segments.append(seg)
        if idx + 1 < len(raw_parts):
            p_val = float(raw_parts[idx + 1]) if raw_parts[idx + 1] else 1.5
            pauses.append(p_val)
            idx += 2
        else:
            idx += 1

    temp_files: list[tuple[Path, float]] = []
    all_sentences: list[tuple[float, float, str]] = []
    t_cursor = 0.0

    try:
        for s_idx, seg in enumerate(segments):
            if not seg:
                continue
            seg_path = output_path.parent / f"temp_seg_{output_path.stem}_{s_idx}.mp3"
            res_path, seg_sentences = _generate_narration_segment(seg, seg_path, voice, rate=rate, pitch=pitch)
            if not res_path or not seg_path.is_file():
                log.warning(f"Falha ao gerar segmento {s_idx} da narração.")
                continue

            seg_dur = _get_audio_duration_seconds(seg_path)
            for s_start, s_dur, s_text in seg_sentences:
                all_sentences.append((t_cursor + s_start, s_dur, s_text))

            pause_sec = pauses[s_idx] if s_idx < len(pauses) else 0.0
            temp_files.append((seg_path, pause_sec))
            t_cursor += seg_dur + pause_sec

        if not temp_files:
            return None

        if len(temp_files) == 1:
            temp_files[0][0].replace(output_path)
            if ass_output_path and all_sentences:
                build_ass_file(all_sentences, ass_output_path, subtitle_style=subtitle_style)
            return output_path

        # Mescla os segmentos com o silêncio calibrado via FFmpeg
        inputs = []
        filter_parts = []
        concat_inputs = []
        for i, (f_path, pause_sec) in enumerate(temp_files):
            inputs.extend(["-i", str(f_path)])
            concat_inputs.append(f"[{i}:a]")
            if pause_sec > 0 and i < len(temp_files) - 1:
                silence_label = f"[silence{i}]"
                filter_parts.append(f"aevalsrc=0:d={pause_sec}:s=24000:c=mono{silence_label};")
                concat_inputs.append(silence_label)

        total_nodes = len(concat_inputs)
        filter_str = "".join(filter_parts) + f"{''.join(concat_inputs)}concat=n={total_nodes}:v=0:a=1[aout]"
        cmd = [
            "ffmpeg", "-y",
            *inputs,
            "-filter_complex", filter_str,
            "-map", "[aout]",
            "-c:a", "libmp3lame", "-b:a", "192k",
            str(output_path)
        ]
        res_ff = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if res_ff.returncode == 0 and output_path.is_file():
            log.info(f"Narração com pausa solene ({len(temp_files)} segmentos) gerada: {output_path.name}")
            if ass_output_path and all_sentences:
                build_ass_file(all_sentences, ass_output_path, subtitle_style=subtitle_style)
            return output_path
        else:
            log.error(f"Erro ao concatenar segmentos com pausa no FFmpeg ({res_ff.stderr[:200]}). Usando fallback linear.")
            clean_text = re.sub(r"\[PAUSE(?::[\d.]+)?\]", ". ", text)
            linear_res, linear_s = _generate_narration_segment(clean_text, output_path, voice, rate=rate, pitch=pitch)
            if linear_res and ass_output_path and linear_s:
                build_ass_file(linear_s, ass_output_path, subtitle_style=subtitle_style)
            return linear_res
    finally:
        for f_path, _ in temp_files:
            try:
                f_path.unlink(missing_ok=True)
            except Exception:
                pass


def generate_narration_with_subtitles(
    text: str,
    output_audio_path: Path,
    output_ass_path: Path,
    voice: str = DEFAULT_VOICE,
    rate: str = "+0%",
    pitch: str = "+0Hz",
    subtitle_style: str = "default",
) -> tuple[Path | None, Path | None]:
    """Gera áudio neural e arquivo de legendas ASS karaoke sincronizadas."""
    audio_res = generate_narration(
        text,
        output_audio_path,
        voice=voice,
        ass_output_path=output_ass_path,
        rate=rate,
        pitch=pitch,
        subtitle_style=subtitle_style,
    )
    ass_res = output_ass_path if (output_ass_path and output_ass_path.is_file()) else None
    return audio_res, ass_res


def build_verse_narration_text(
    formatted_text: str,
    reference: str | None = None,
    with_cta: bool | None = None,
    hook_title: str | None = None,
    narrator_style: str = "classic",
    channel_niche: str = "catholic",
) -> str:
    """
    Constrói o texto para narração neural de versículos bíblicos:
    1. Gancho inicial de impacto (Hook) para retenção nos 2 primeiros segundos
    2. Saudação acolhedora do apresentador quando no modo mascote ('Graça e paz!' no Gospel; 'Paz e bem!' no Católico)
    3. Texto do versículo bíblico limpo
    4. Citação da referência bíblica formatada para fala humana
    5. Pausa solene de 1.2s
    6. CTA falado de encerramento para engajamento (Amém nos comentários e compartilhamento)
    """
    from config.settings import ENABLE_AUDIO_CTA, CTA_VERSE_TEXT

    use_cta = ENABLE_AUDIO_CTA if with_cta is None else with_cta
    is_gospel = (channel_niche or "").lower().strip() == "gospel"
    style_norm = (narrator_style or "").strip().lower()

    raw_verse = formatted_text
    ref_found = reference or ""

    if "\n\n—" in raw_verse:
        parts = raw_verse.split("\n\n—", 1)
        raw_verse = parts[0].strip()
        if not ref_found:
            ref_found = parts[1].strip()
    elif "\n—" in raw_verse:
        parts = raw_verse.split("\n—", 1)
        raw_verse = parts[0].strip()
        if not ref_found:
            ref_found = parts[1].strip()

    clean_v = raw_verse.strip(' "\'“”«»')

    spoken_ref = ""
    if ref_found:
        spoken_ref = convert_biblical_references(ref_found.strip())

    narration_parts = []
    if hook_title and hook_title.strip():
        clean_hook = hook_title.strip(' "\'“”«»')
        if not clean_hook.endswith((".", "!", "?")):
            clean_hook += "."
        narration_parts.append(clean_hook)
        narration_parts.append("[PAUSE:0.3]")

    if style_norm == "mascot":
        if is_gospel:
            narration_parts.append("Graça e paz! Ouça esta Palavra de Deus para o seu coração:")
        else:
            narration_parts.append("Paz e bem! Ouça a Palavra do Senhor:")
        narration_parts.append("[PAUSE:0.25]")
    elif style_norm == "first_person" and is_gospel:
        ref_low = (ref_found or "").lower()
        if any(k in ref_low for k in ("romanos", "coríntios", "corintios", "gálatas", "galatas", "efésios", "efesios", "filipenses", "colossenses", "tessalonicenses", "timóteo", "timoteo", "tito", "filemom")):
            narration_parts.append("Eu sou o apóstolo Paulo. Receba esta palavra:")
            narration_parts.append("[PAUSE:0.25]")

    narration_parts.append(clean_v)
    if spoken_ref and spoken_ref.lower() not in clean_v.lower():
        narration_parts.append(spoken_ref)

    if use_cta and CTA_VERSE_TEXT:
        narration_parts.append("[PAUSE:1.2]")
        narration_parts.append(CTA_VERSE_TEXT)

    full = " ".join([p for p in narration_parts if p]).strip()
    full = re.sub(r"\s+", " ", full)
    return full


def _strip_reference_suffix(text: str) -> str:
    """Remove o sufixo '\\n\\n— Ref' anexado ao texto formatado do Evangelho."""
    return re.split(r"\n\s*—\s", text.strip(), maxsplit=1)[0].strip()


def _split_sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.?!…])\s+", text.strip()) if s.strip()]


def _word_count(text: str) -> int:
    return len(text.split())


def _trim_to_words(text: str, max_words: int) -> tuple[str, bool]:
    """Corta em fim de frase respeitando max_words. Retorna (texto, foi_cortado)."""
    if _word_count(text) <= max_words:
        return text, False
    out: list[str] = []
    total = 0
    for sentence in _split_sentences(text):
        w = _word_count(sentence)
        if out and total + w > max_words:
            break
        out.append(sentence)
        total += w
    return " ".join(out), True


def split_gospel_text(text: str, max_parts: int = 2) -> list[str]:
    """
    Divide o Evangelho integral em partes que cabem em um vídeo (<= 170s).

    - Cabe em um vídeo (com ou sem reflexão): retorna [texto].
    - Maior: divide em fim de frase na metade (equilibrado), até `max_parts`.
    O texto retornado já está sem o sufixo '— Referência'.
    """
    from src.media_gen.duration_policy import gospel_body_word_budget

    body = _strip_reference_suffix(text)
    sentences = _split_sentences(body)
    if not sentences or _word_count(body) <= gospel_body_word_budget(with_reflection=False):
        return [body]

    parts_n = max(2, min(max_parts, 2))
    total_words = _word_count(body)
    target = total_words / parts_n
    parts: list[str] = []
    current: list[str] = []
    acc = 0
    for idx, sentence in enumerate(sentences):
        remaining_sentences = len(sentences) - idx
        remaining_parts = parts_n - len(parts)
        w = _word_count(sentence)
        # Fecha a parte atual quando passar da meta, preservando ao menos 1 frase para as demais
        if current and len(parts) < parts_n - 1 and acc + w / 2 > target and remaining_sentences >= remaining_parts - 1:
            parts.append(" ".join(current))
            current, acc = [], 0
        current.append(sentence)
        acc += w
    if current:
        parts.append(" ".join(current))
    return parts


def build_gospel_narration_text(
    reference: str,
    text: str,
    homily_reflection: str = "",
    celebration: str = "",
    key_passage: str = "",
    concise: bool = True,
    part: int | None = None,
    total_parts: int | None = None,
    part_text: str | None = None,
    hook_title: str = "",
    narrator_style: str = "classic",
    channel_niche: str = "catholic",
) -> str:
    """
    Constrói o texto da narração solene para o Evangelho do Dia:
    1. Gancho inicial (nos primeiros 3 segundos) + Abertura curta ("Evangelho segundo São Lucas..." ou "Graça e paz!...")
    2. Texto da Palavra (Integral dividido em partes se >170s, ou conciso)
    3. Conclusão: "Palavra da Salvação. Glória a Vós, Senhor." (Católico) ou "Esta é a Palavra de Deus." (Gospel)
    4. Homilia / Aplicação prática direta
    5. CTA de engajamento e conversão de seguidores
    """
    is_gospel = (channel_niche or "").lower().strip() == "gospel"

    # 1. Normaliza referência e detecta evangelista
    ref_raw = reference.strip()
    m_inner = re.search(r"\(([^)]+)\)", ref_raw)
    clean_ref = m_inner.group(1).strip() if m_inner else ref_raw
    clean_ref = re.sub(r"\s*-\s*\d{1,2}/\d{1,2}", "", clean_ref).strip()

    ref_clean_low = clean_ref.lower()
    prefix = "" if is_gospel else "São "
    evangelist = f"{prefix}Mateus"
    if "lc" in ref_clean_low or "lucas" in ref_clean_low:
        evangelist = f"{prefix}Lucas"
    elif "mc" in ref_clean_low or "marcos" in ref_clean_low:
        evangelist = f"{prefix}Marcos"
    elif "jo" in ref_clean_low or "joão" in ref_clean_low or "joao" in ref_clean_low:
        evangelist = f"{prefix}João"
    elif "mt" in ref_clean_low or "mateus" in ref_clean_low:
        evangelist = f"{prefix}Mateus"

    m_cap = re.search(r"(\d+)\s*[,:]", clean_ref)
    if narrator_style == "first_person":
        if m_cap:
            proclamation_header = f"Eu sou o evangelista {evangelist}. Ouça o que registrei no capítulo {m_cap.group(1)}."
        else:
            proclamation_header = f"Eu sou o evangelista {evangelist}. Ouça o que registrei."
    elif narrator_style == "mascot":
        if is_gospel:
            if m_cap:
                proclamation_header = f"Graça e paz! Ouça a Palavra de Deus em {evangelist}, capítulo {m_cap.group(1)}."
            else:
                proclamation_header = f"Graça e paz! Ouça a Palavra de Deus em {evangelist}."
        else:
            if m_cap:
                proclamation_header = f"Paz e bem! Ouça o Evangelho segundo {evangelist}, capítulo {m_cap.group(1)}."
            else:
                proclamation_header = f"Paz e bem! Ouça o Evangelho segundo {evangelist}."
    else:
        if is_gospel:
            if m_cap:
                proclamation_header = f"Leitura bíblica em {evangelist}, capítulo {m_cap.group(1)}."
            else:
                proclamation_header = f"Leitura bíblica em {evangelist}."
        else:
            if m_cap:
                proclamation_header = f"Evangelho segundo {evangelist}, capítulo {m_cap.group(1)}."
            else:
                proclamation_header = f"Evangelho segundo {evangelist}."

    # Converte referência bíblica apenas para continuações da Parte 2
    spoken_ref_text = convert_biblical_references(clean_ref).rstrip(".")
    book_only = spoken_ref_text.split(",")[0].strip() if "," in spoken_ref_text else ""
    cap_verse_part = spoken_ref_text[len(book_only):].lstrip(", ").strip() if book_only else spoken_ref_text

    # 2. Define o corpo bíblico proclamado (conciso para Reels/Shorts ou integral)
    from src.media_gen.duration_policy import gospel_body_word_budget

    total_n = total_parts or 1
    part_n = part or 1
    is_multi = total_n > 1
    truncated = False
    include_reflection = bool(homily_reflection and homily_reflection.strip())

    if concise:
        full_body = clean_text_for_speech(text)
        if key_passage and key_passage.strip():
            body_to_narrate = clean_text_for_speech(key_passage)
        else:
            # Seleciona de forma inteligente as primeiras 2 a 3 frases mais fortes do ensinamento
            sentences = [s.strip() for s in re.split(r"(?<=[.?!])\s+", full_body) if s.strip()]
            candidate_parts = []
            cur_len = 0
            for s in sentences:
                candidate_parts.append(s)
                cur_len += len(s)
                if cur_len >= 260 and len(candidate_parts) >= 2:
                    break
            body_to_narrate = " ".join(candidate_parts) if candidate_parts else full_body[:320]
    else:
        # Leitura integral (ou a fatia da parte): sem sufixo '— Referência'
        raw_body = part_text if part_text is not None else _strip_reference_suffix(text)
        body_to_narrate = clean_text_for_speech(raw_body)
        # Reflexão só entra se sobrar tempo (vídeo < 150s)
        if _word_count(body_to_narrate) > gospel_body_word_budget(with_reflection=True):
            include_reflection = False
        # Proteção final: nunca estourar o limite de Shorts
        body_to_narrate, truncated = _trim_to_words(body_to_narrate, gospel_body_word_budget(with_reflection=False))

    if is_multi and part_n > 1:
        if cap_verse_part:
            proclamation_header = (
                f"Evangelho do Dia, parte {part_n}. Continuação do Evangelho de Jesus Cristo "
                f"segundo {evangelist}, {cap_verse_part}."
            )
        else:
            proclamation_header = (
                f"Evangelho do Dia, parte {part_n}. Continuação do Evangelho de Jesus Cristo segundo {evangelist}."
            )
        parts = [proclamation_header, "[PAUSE:0.8]", body_to_narrate]
    else:
        parts = []
        if hook_title and hook_title.strip():
            clean_hook = clean_text_for_speech(hook_title).strip(' "\'“”«»')
            if clean_hook:
                if not clean_hook.endswith((".", "!", "?")):
                    clean_hook += "."
                parts.append(clean_hook)
                parts.append("[PAUSE:0.25]")
        parts.extend([proclamation_header, "[PAUSE:0.35]", body_to_narrate])

    if truncated:
        parts.append("O texto completo está na legenda.")

    if is_multi and part_n < total_n:
        # Parte intermediária: sem encerramento litúrgico; chamada para a próxima parte
        parts.append("[PAUSE:1.0]")
        parts.append(
            f"O Evangelho continua na parte {part_n + 1}, hoje às nove e meia. "
            "Siga o perfil para não perder."
        )
    else:
        parts.append("[PAUSE:0.8]")
        if is_gospel:
            parts.append("Esta é a Palavra de Deus para sua vida.")
        else:
            parts.append("Palavra da Salvação. Glória a Vós, Senhor.")
        if include_reflection:
            parts.append("[PAUSE:0.8]")
            parts.append(clean_text_for_speech(homily_reflection))
        parts.append("[PAUSE:0.8]")
        if is_gospel:
            parts.append("Se esta Palavra tocou seu coração, deixe seu Amém, siga o perfil e compartilhe com quem precisa de esperança.")
        else:
            parts.append("Qual frase deste Evangelho mais falou ao seu coração? Comente abaixo, siga o perfil e compartilhe a Palavra de Deus.")

    full = " ".join(parts).strip()
    return re.sub(r"\s+", " ", full)


def _short_prayer_or_psalm_title(reference: str) -> str:
    """Extrai título curto para abertura falada natural (ex: 'Salmo 150' sem códigos litúrgicos)."""
    if "salmo" in reference.lower():
        m_num = re.search(r"(?:sl|salmos?)\s*(\d+)", reference, re.IGNORECASE)
        return f"Salmo {m_num.group(1)}" if m_num else "Salmo do Dia"
    return reference.split("(")[0].strip() or reference.strip()


def build_prayer_narration_text(
    reference: str,
    text: str,
    hook_title: str = "",
    concise: bool = True,
    narrator_style: str = "classic",
    channel_niche: str = "catholic",
) -> str:
    """
    Monta texto solene de narração neural com pausas para orações clássicas, salmos e novenas.
    Garante tempo de vídeo >= 62s para retenção e elegibilidade no TikTok.
    """
    is_gospel = (channel_niche or "").lower().strip() == "gospel"
    short_title = _short_prayer_or_psalm_title(reference)
    clean_body = clean_text_for_speech(text)

    # Limpa menção de autor ou referência no final do texto
    clean_body = re.sub(r"—\s*[^—]+$", "", clean_body).strip()

    if concise and len(clean_body) > 480:
        sentences = [s.strip() for s in re.split(r"(?<=[.?!])\s+", clean_body) if s.strip()]
        candidate = []
        c_len = 0
        for s in sentences:
            candidate.append(s)
            c_len += len(s)
            if c_len >= 420 and len(candidate) >= 3:
                break
        body_to_narrate = " ".join(candidate) if candidate else clean_body[:450]
    else:
        body_to_narrate = clean_body

    is_psalm = "salmo" in reference.lower()
    if len(body_to_narrate.split()) < 65:
        if is_gospel:
            intercession = (
                "Senhor, que a Tua Palavra seja lâmpada para os nossos pés e luz para o nosso caminho, guardando a nossa família em perfeita paz."
                if is_psalm else
                "Pai celestial, acolhe a nossa oração com graça e misericórdia, abençoando o nosso lar e fortalecendo a nossa fé a cada dia."
            )
        else:
            intercession = (
                "Senhor, que esta palavra sagrada seja escudo e fortaleza sobre nossa casa, afastando toda aflição, trazendo paz ao coração e abençoando cada pessoa da nossa família nesta noite."
                if is_psalm else
                "Senhor Deus, acolhei esta prece em Vosso altar, derramai Vossa graça protetora sobre nosso lar, renovai a nossa fé e guardai em paz todos os que amamos."
            )
        if body_to_narrate and not body_to_narrate.endswith((".", "!", "?")):
            body_to_narrate += "."
        body_to_narrate = f"{body_to_narrate} {intercession}".strip()

    parts = []
    if hook_title:
        clean_h = clean_text_for_speech(hook_title).strip(' "\'“”«»')
        if clean_h:
            if not clean_h.endswith((".", "!", "?")):
                clean_h += "."
            parts.append(clean_h)
            parts.append("[PAUSE:0.25]")

    if narrator_style == "first_person" and is_psalm:
        if is_gospel:
            parts.append(f"Eu sou o Rei Davi, e confiei no Senhor com o {short_title}. Medite comigo.")
        else:
            parts.append(f"Eu sou o Rei Davi, e clamei a Deus com o {short_title}. Reze comigo.")
    elif narrator_style == "mascot":
        if is_gospel:
            if is_psalm:
                parts.append(f"Graça e paz! Vamos meditar juntos no {short_title}.")
            else:
                parts.append(f"Graça e paz! Oremos juntos: {short_title}.")
        else:
            if is_psalm:
                parts.append(f"Paz e bem! Vamos rezar juntos o {short_title}.")
            else:
                parts.append(f"Paz e bem! Rezemos juntos: {short_title}.")
    else:
        if is_gospel:
            if is_psalm:
                parts.append(f"Meditemos juntos no {short_title}.")
            else:
                parts.append(f"Oremos juntos: {short_title}.")
        else:
            if is_psalm:
                parts.append(f"Rezemos juntos o {short_title}.")
            else:
                parts.append(f"Rezemos juntos: {short_title}.")
    parts.append("[PAUSE:0.35]")
    parts.append(body_to_narrate)
    parts.append("[PAUSE:1.0]")
    if is_gospel:
        if is_psalm:
            parts.append("Que este Salmo renove a sua esperança e blinde a sua mente. Digite 'Amém' nos comentários e siga o nosso perfil para meditar na Palavra todos os dias.")
        else:
            parts.append("Que a paz de Deus reine sobre o seu lar. Deixe seu pedido e seu 'Amém' nos comentários, e siga nosso perfil para receber orações diárias.")
    else:
        if is_psalm:
            parts.append("Que este Salmo blinde a sua mente e a sua casa. Escreva nos comentários o nome de quem da sua família você coloca sob esta proteção hoje, e siga o perfil para rezar conosco todas as noites.")
        else:
            parts.append("Que a paz do Senhor repouse sobre a sua casa. Escreva nos comentários o nome de quem você coloca nesta oração hoje, e siga o perfil para rezar conosco todas as noites.")

    full = " ".join(parts).strip()
    return re.sub(r"\s+", " ", full)


def build_novena_narration_text(
    reference: str,
    text: str,
    hook_title: str = "",
    concise: bool = True
) -> str:
    """
    Constrói texto de narração para a Novena Litúrgica com gancho inicial + abertura devocional:
    "{hook_title} [PAUSE:0.3] {novena_day}º Dia da Novena de {saint_name}. Rezemos juntos pela sua causa mais urgente."
    """
    m_day = re.search(r"\((\d{1,2})[ºoªa]?\s*dia\)", reference, re.IGNORECASE)
    day_str = f"{m_day.group(1)}º" if m_day else ""

    clean_saint = reference.split("(")[0].strip()
    clean_saint = re.sub(r"^novena\s+de\s+", "", clean_saint, flags=re.IGNORECASE).strip()
    if not clean_saint:
        clean_saint = "Santo Intercessor"

    if day_str:
        opening = f"{day_str} Dia da Novena de {clean_saint}. Rezemos juntos pela sua causa mais urgente."
    else:
        opening = f"Novena de {clean_saint}. Rezemos juntos pela sua causa mais urgente."

    clean_body = clean_text_for_speech(text)
    clean_body = re.sub(r"—\s*[^—]+$", "", clean_body).strip()
    clean_body = re.sub(r"^oração\s+do\s+\d+[ºoªa]?\s*dia\s*[:\-\.]*", "", clean_body, flags=re.IGNORECASE).strip()

    if concise and len(clean_body) > 350:
        sentences = [s.strip() for s in re.split(r"(?<=[.?!])\s+", clean_body) if s.strip()]
        candidate = []
        c_len = 0
        for s in sentences:
            candidate.append(s)
            c_len += len(s)
            if c_len >= 260 and len(candidate) >= 2:
                break
        body_to_narrate = " ".join(candidate) if candidate else clean_body[:320]
    else:
        body_to_narrate = clean_body

    parts = []
    if hook_title and hook_title.strip():
        clean_h = clean_text_for_speech(hook_title).strip(' "\'“”«»')
        if clean_h:
            if not clean_h.endswith((".", "!", "?")):
                clean_h += "."
            parts.append(clean_h)
            parts.append("[PAUSE:0.3]")

    parts.extend([
        opening,
        "[PAUSE:0.4]",
        body_to_narrate,
        "[PAUSE:1.0]",
        f"Que por intercessão de {clean_saint}, o Senhor atenda a sua prece. Escreva Amém e coloque o seu pedido de oração nos comentários. Compartilhe esta bênção."
    ])

    full = " ".join(parts).strip()
    return re.sub(r"\s+", " ", full)


def build_contemplative_prayer_narration(
    prayer_text: str,
    channel_niche: str = "gospel",
    hook_title: str = "",
) -> str:
    """
    Constrói texto de narração contínua e contemplativa para a Oração da Manhã (estilo Shorts 2m30s):
    - Sem saudações institucionais de canal ou interferências de mascote
    - Começa diretamente em oração íntima em primeira pessoa
    - Conclusão serena e sagrada sem chamadas faladas de redes sociais
    """
    is_gospel = (channel_niche or "").lower().strip() == "gospel"
    clean_body = clean_text_for_speech(prayer_text).strip()
    clean_body = re.sub(r"—\s*[^—]+$", "", clean_body).strip()
    clean_body = re.sub(r"^(?:oração\s+da\s+manhã|comece\s+seu\s+dia\s+com\s+deus)\s*[:\-\.]*", "", clean_body, flags=re.IGNORECASE).strip()

    closing = "Em nome de Jesus Cristo, amém." if is_gospel else "Em nome do Pai, do Filho e do Espírito Santo, amém."
    if not re.search(r"\bam[ée]m\.?$", clean_body, flags=re.IGNORECASE):
        if not clean_body.endswith((".", "!", "?")):
            clean_body += "."
        clean_body = f"{clean_body} [PAUSE:0.4] {closing}"

    parts = []
    if hook_title and hook_title.strip():
        clean_h = clean_text_for_speech(hook_title).strip(' "\'“”«»')
        if clean_h and not clean_body.lower().startswith(clean_h.lower()[:20]):
            if not clean_h.endswith((".", "!", "?")):
                clean_h += "."
            parts.append(clean_h)
            parts.append("[PAUSE:0.3]")

    parts.append(clean_body)
    full = " ".join(parts).strip()
    return re.sub(r"\s+", " ", full)
