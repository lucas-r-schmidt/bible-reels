"""
src/story/script_writer.py
--------------------------
Geração e validação de roteiros estruturados em cenas (JSON) para
histórias bíblicas animadas e reconstruções históricas ("Como era...").
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import re
from typing import Any

import requests

from config.settings import GEMINI_API_KEY, GEMINI_MODEL, GROQ_API_KEY, GROQ_MODEL, STORY_MAX_SCENES, STORY_STYLE
from src.media_gen.duration_policy import SHORTS_MAX_SECONDS
from src.story.places import infer_place_for_passage
from src.utils.logger import get_logger

log = get_logger(__name__)

_VIOLENCE_BLOCKLIST = (
    "gore",
    "bloodshed",
    "decapitation",
    "beheading",
    "torture",
    "mutilation",
    "sangue jorrando",
    "esquartejamento",
    "tortura explícita",
    "decapitação",
)

_KIDS_EXTRA_BLOCKLIST = (
    "terror",
    "pesadelo",
    "monstro",
    "demônio",
    "demonio",
    "inferno",
    "castigo cruel",
    "sangue",
    "morte violenta",
    "assustador",
    "horror",
)


@dataclass
class StoryScene:
    n: int
    narration: str
    location: str
    visual_en: str
    mood: str = "calmo"
    shot_type: str = "wide"
    characters: list[str] = field(default_factory=list)
    seconds: int = 8

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class StoryScript:
    title: str
    reference: str
    mode: str = "story"
    period: str = "Galileia, séc. I d.C."
    style: str = STORY_STYLE
    characters: list[str] = field(default_factory=list)
    scenes: list[StoryScene] = field(default_factory=list)
    hook_title: str = ""
    disclosure_label: str = "Ilustração gerada por IA"

    @property
    def total_seconds(self) -> int:
        return sum(max(2, int(s.seconds)) for s in self.scenes)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["total_seconds"] = self.total_seconds
        return data


def _check_safe_audience(text: str, audience: str = "general") -> None:
    low = (text or "").lower()
    for term in _VIOLENCE_BLOCKLIST:
        if term in low:
            raise ValueError(f"Conteúdo impróprio para público infantil/geral detectado: '{term}'.")
    if (audience or "").strip().lower() == "kids":
        for term in _KIDS_EXTRA_BLOCKLIST:
            if term in low:
                raise ValueError(f"Termo assustador/impróprio para canal Kids detectado: '{term}'.")


def validate_story_script(raw: dict[str, Any], max_scenes: int = 8, audience: str = "general") -> StoryScript:
    """Valida schema, número de cenas, duração máxima de Shorts e adequação ao público."""
    if not isinstance(raw, dict):
        raise ValueError("Roteiro deve ser um objeto dict.")

    title = str(raw.get("title") or "").strip()
    reference = str(raw.get("reference") or "").strip()
    if not title or not reference:
        raise ValueError("Roteiro precisa conter 'title' e 'reference' não vazios.")

    mode = str(raw.get("mode") or "story").strip().lower()
    if mode not in ("story", "place"):
        mode = "story"

    raw_scenes = raw.get("scenes")
    if not isinstance(raw_scenes, list):
        raise ValueError("Roteiro precisa conter lista 'scenes'.")
    if not (3 <= len(raw_scenes) <= max_scenes):
        raise ValueError(f"Quantidade de cenas inválida ({len(raw_scenes)}); esperado entre 3 e {max_scenes}.")

    scenes: list[StoryScene] = []
    for idx, item in enumerate(raw_scenes, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"Cena {idx} inválida.")
        narration = str(item.get("narration") or "").strip()
        visual_en = str(item.get("visual_en") or item.get("visual") or "").strip()
        location = str(item.get("location") or "mar_galileia_barco_pesca").strip()
        if not narration or not visual_en:
            raise ValueError(f"Cena {idx} sem 'narration' ou 'visual_en'.")

        _check_safe_audience(f"{narration} {visual_en}", audience=audience)
        seconds = max(2, min(20, int(item.get("seconds") or 8)))
        chars = [str(c).strip().lower() for c in (item.get("characters") or []) if str(c).strip()]
        scenes.append(
            StoryScene(
                n=int(item.get("n") or idx),
                narration=narration,
                location=location,
                visual_en=visual_en,
                mood=str(item.get("mood") or "calmo").strip().lower(),
                shot_type=str(item.get("shot_type") or "wide").strip().lower(),
                characters=chars,
                seconds=seconds,
            )
        )

    total_sec = sum(s.seconds for s in scenes)
    if total_sec > SHORTS_MAX_SECONDS:
        raise ValueError(f"Duração total ({total_sec}s) excede limite de {SHORTS_MAX_SECONDS}s para Shorts.")

    disclosure = (
        "Reconstrução artística (IA) baseada em arqueologia"
        if mode == "place"
        else "Ilustração gerada por IA"
    )
    default_style = "historical_realistic" if mode == "place" else STORY_STYLE

    return StoryScript(
        title=title,
        reference=reference,
        mode=mode,
        period=str(raw.get("period") or "Terra Santa, séc. I d.C.").strip(),
        style=str(raw.get("style") or default_style).strip(),
        characters=[str(c).strip().lower() for c in (raw.get("characters") or []) if str(c).strip()],
        scenes=scenes,
        hook_title=str(raw.get("hook_title") or title).strip(),
        disclosure_label=str(raw.get("disclosure_label") or disclosure).strip(),
    )


def get_curated_poc_script(passage_key: str = "mc_4_35_41", mode: str = "story") -> StoryScript:
    """Retorna roteiro curado de alta qualidade para POC (história ou reconstrução histórica)."""
    key = (passage_key or "mc_4_35_41").strip().lower()
    m = (mode or "story").strip().lower()

    if m == "place":
        raw_place = {
            "title": "Como era o Mar da Galileia no tempo de Jesus",
            "reference": "Mc 4,35-41 • Arqueologia da Galileia",
            "mode": "place",
            "period": "Galileia, séc. I d.C.",
            "style": "historical_realistic",
            "characters": ["discipulos"],
            "hook_title": "Mar da Galileia: como era no século I",
            "scenes": [
                {
                    "n": 1,
                    "narration": "Você sabe como era realmente o Mar da Galileia onde Jesus navegava com seus discípulos?",
                    "location": "mar_galileia_barco_pesca",
                    "visual_en": "panoramic dawn view of the Sea of Galilee surrounded by arid limestone hills and volcanic dark basalt stones along the shore",
                    "mood": "sereno",
                    "shot_type": "wide",
                    "characters": [],
                    "seconds": 7,
                },
                {
                    "n": 2,
                    "narration": "Na verdade, trata-se de um grande lago de água doce cercado por colinas que canalizam ventos fortes de surpresa.",
                    "location": "mar_galileia_barco_pesca",
                    "visual_en": "wind rippling across freshwater Sea of Galilee lake beneath steep Galilean hills and afternoon sunbeams",
                    "mood": "tenso",
                    "shot_type": "wide",
                    "characters": [],
                    "seconds": 8,
                },
                {
                    "n": 3,
                    "narration": "Em 1986, arqueólogos encontraram em Ginosar um barco real do século primeiro, feito de cedro e carvalho com oito metros de comprimento.",
                    "location": "mar_galileia_barco_pesca",
                    "visual_en": "authentic 1st-century Galilean wooden fishing boat 8 meters long built of cedar and oak planks with square linen sail and oars",
                    "mood": "calmo",
                    "shot_type": "medium",
                    "characters": ["discipulos"],
                    "seconds": 9,
                },
                {
                    "n": 4,
                    "narration": "Nas margens, vilas como Cafarnaum tinham casas modestas de pedra vulcânica negra e ruas de terra onde os pescadores consertavam suas redes.",
                    "location": "cafarnaum_vila_pescadores",
                    "visual_en": "1st-century Capernaum lakeside lane with black basalt stone houses and Galilean fishermen mending linen nets",
                    "mood": "calmo",
                    "shot_type": "wide",
                    "characters": ["pedro", "discipulos"],
                    "seconds": 9,
                },
                {
                    "n": 5,
                    "narration": "Foi nesse cenário simples de madeira, pedra e fé que o Evangelho ganhou vida há dois mil anos.",
                    "location": "mar_galileia_barco_pesca",
                    "visual_en": "peaceful golden sunset over the Sea of Galilee with a single ancient wooden boat moored by dark basalt rocks",
                    "mood": "paz",
                    "shot_type": "wide",
                    "characters": [],
                    "seconds": 8,
                },
            ],
        }
        return validate_story_script(raw_place, max_scenes=8)

    if key in ("mc_4_35_41", "tempestade", "marcos_4"):
        raw_story = {
            "title": "A Tempestade Acalmada",
            "reference": "Mc 4,35-41",
            "mode": "story",
            "period": "Galileia, séc. I d.C.",
            "style": STORY_STYLE,
            "characters": ["jesus", "pedro", "discipulos"],
            "hook_title": "Mc 4: quando a tempestade cede a Jesus",
            "scenes": [
                {
                    "n": 1,
                    "narration": "Ao cair da tarde, Jesus chamou seus amigos para atravessar o Mar da Galileia em um pequeno barco de madeira.",
                    "location": "mar_galileia_barco_pesca",
                    "visual_en": "warm golden dusk beside the Sea of Galilee as Jesus and two fishermen disciples board a humble wooden fishing boat with a rolled linen sail",
                    "mood": "calmo",
                    "shot_type": "wide",
                    "characters": ["jesus", "discipulos"],
                    "seconds": 8,
                },
                {
                    "n": 2,
                    "narration": "Cansado de ensinar tanta gente o dia inteiro, Jesus encostou a cabeça numa almofada na popa do barco e adormeceu em paz.",
                    "location": "mar_galileia_barco_pesca",
                    "visual_en": "wooden fishing boat sailing across gentle twilight lake waters, Jesus resting peacefully asleep on a simple cushion in the stern",
                    "mood": "sereno",
                    "shot_type": "medium",
                    "characters": ["jesus", "pedro"],
                    "seconds": 8,
                },
                {
                    "n": 3,
                    "narration": "De repente, um vento forte desceu das colinas e levantou ondas altas que cobriam o barco sem parar.",
                    "location": "mar_galileia_barco_pesca",
                    "visual_en": "sudden dramatic windstorm at night on the Sea of Galilee, tall splashing waves rocking the small cedar fishing boat under dark clouds",
                    "mood": "tenso",
                    "shot_type": "wide",
                    "characters": ["pedro", "discipulos"],
                    "seconds": 8,
                },
                {
                    "n": 4,
                    "narration": "Com muito medo, os discípulos acordaram Jesus gritando: Mestre, não te importas que estamos afundando?",
                    "location": "mar_galileia_barco_pesca",
                    "visual_en": "two frightened Galilean fishermen clutching the wooden mast in the rocking boat, looking urgently toward the stern in wind and spray",
                    "mood": "urgente",
                    "shot_type": "medium",
                    "characters": ["pedro", "discipulos"],
                    "seconds": 8,
                },
                {
                    "n": 5,
                    "narration": "Então Jesus se levantou, estendeu a mão para o vento e ordenou ao mar: Silêncio! Acalma-te!",
                    "location": "mar_galileia_barco_pesca",
                    "visual_en": "dramatic miracle moment inside the fishing boat, commanding gentle gesture toward stormy waves as warm golden sunlight pierces dark clouds",
                    "mood": "milagre",
                    "shot_type": "close",
                    "characters": ["jesus"],
                    "seconds": 8,
                },
                {
                    "n": 6,
                    "narration": "No mesmo instante o vento parou e o mar ficou calmo como um espelho. Em Marcos, capítulo 4, versículos 35 a 41, aprendemos que com Jesus no barco nenhuma tempestade vence você.",
                    "location": "mar_galileia_barco_pesca",
                    "visual_en": "completely mirror-calm Sea of Galilee under gentle silver moonlight and stars, peaceful wooden boat gliding silently with grateful fishermen",
                    "mood": "paz",
                    "shot_type": "wide",
                    "characters": ["jesus", "discipulos"],
                    "seconds": 12,
                },
            ],
        }
        return validate_story_script(raw_story, max_scenes=8)

    return validate_story_script(
        {
            "title": "História Bíblica",
            "reference": passage_key,
            "mode": m,
            "period": "Terra Santa, séc. I d.C.",
            "characters": ["jesus", "discipulos"],
            "scenes": get_curated_poc_script("mc_4_35_41", mode=m).to_dict()["scenes"],
        }
    )


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    cleaned = (raw_text or "").strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence:
        cleaned = fence.group(1)
    else:
        brace_start = cleaned.find("{")
        brace_end = cleaned.rfind("}")
        if brace_start != -1 and brace_end > brace_start:
            cleaned = cleaned[brace_start : brace_end + 1]
    return json.loads(cleaned)


def _call_llm_for_story(prompt: str) -> str:
    if GROQ_API_KEY:
        try:
            resp = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"},
                json={
                    "model": GROQ_MODEL,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.4,
                    "max_tokens": 1800,
                },
                timeout=30,
            )
            if resp.status_code == 200:
                content = resp.json()["choices"][0]["message"]["content"]
                if content and content.strip():
                    return content.strip()
        except Exception as exc:
            log.warning(f"Groq falhou ao gerar roteiro de história ({exc}).")

    if GEMINI_API_KEY:
        try:
            g_url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"
            rg = requests.post(
                g_url,
                json={"contents": [{"parts": [{"text": prompt}]}]},
                timeout=30,
            )
            if rg.status_code == 200:
                cands = rg.json().get("candidates") or []
                if cands:
                    parts = cands[0].get("content", {}).get("parts") or []
                    text_out = " ".join(p.get("text", "") for p in parts).strip()
                    if text_out:
                        return text_out
        except Exception as exc:
            log.warning(f"Gemini falhou ao gerar roteiro de história ({exc}).")

    return ""


def _kids_format_instructions(kids_format: str) -> str:
    fmt = (kids_format or "pov_animal").strip().lower()
    if fmt == "calm_sleep":
        return (
            "- Formato HORA DE DORMIR (Baixo Estímulo): ritmo bem calmo, frases doces e serenas para crianças de 2 a 7 anos relaxarem antes de dormir.\n"
            "- Cada cena DEVE ter entre 10 e 14 palavras (~6 segundos de fala) para manter ritmo leve.\n"
            "- Foque em paz, proteção de Deus e descanso; termine com uma bênção curta de boa noite.\n"
            "- Use `mood`: 'calmo', 'sereno' ou 'paz', `seconds`: 6 e `style`: '3d_kids_calm'."
        )
    if fmt == "quiz_mystery":
        return (
            "- Formato DESAFIO BÍBLICO (4 a 9 anos): estruture como um jogo de adivinhação!\n"
            "- Cada cena DEVE ter no máximo 12 a 15 palavras (~5 a 6 segundos) para manter ritmo ágil de Shorts.\n"
            "- Cena 1: gancho com pergunta curiosa; Cenas 2 a 4: 3 pistas visuais divertidas; Última cena: revelação alegre da resposta + lição rápida.\n"
            "- Use `seconds`: 5 ou 6 e `style`: '3d_kids'."
        )
    return (
        "- Formato POV ANIMAL (Bichinhos da Arca): a história DEVE ser narrada em 1ª PESSOA ('Oi, amiguinhos! Eu sou a ovelhinha...') por um bichinho fofo que presenciou a cena bíblica.\n"
        "- Cada cena DEVE ter frases curtas de 12 a 15 palavras (~5 a 6 segundos de fala) — ritmo dinâmico para crianças de 3 a 8 anos!\n"
        "- Inclua uma pergunta interativa no meio e uma lição clara de amor/coragem no final.\n"
        "- Use o bichinho principal no campo `characters` (ex: ['ovelhinha'], ['leaozinho'], ['pombinha'], ['jumentinho'], ['peixinho']), `seconds`: 5 ou 6 e `style`: '3d_kids'."
    )


def generate_story_script(
    reference: str,
    passage_text: str = "",
    mode: str = "story",
    place_id: str | None = None,
    num_scenes: int = STORY_MAX_SCENES,
    allow_network: bool = True,
    audience: str = "general",
    kids_format: str = "pov_animal",
) -> StoryScript:
    """
    Gera roteiro em cenas JSON via LLM (Groq/Gemini) com contexto histórico do local,
    caindo com segurança para roteiro curado offline quando indisponível.
    """
    eff_mode = (mode or "story").strip().lower()
    eff_audience = (audience or "general").strip().lower()
    eff_kids_fmt = (kids_format or "pov_animal").strip().lower()
    place = infer_place_for_passage(reference, passage_text)
    eff_place_id = place_id or (place["id"] if place else "mar_galileia_barco_pesca")
    n_scenes = max(3, min(8, int(num_scenes or 6)))

    if allow_network and (GROQ_API_KEY or GEMINI_API_KEY):
        place_facts = "; ".join(place.get("archaeological_facts", [])[:3]) if place else ""
        kids_rules = f"\n{_kids_format_instructions(eff_kids_fmt)}\n" if eff_audience == "kids" else ""
        default_chars = '["ovelhinha"]' if eff_audience == "kids" else '["jesus","discipulos"]'
        llm_prompt = (
            "Você é roteirista cristão infantil e historiador bíblico.\n"
            f"Crie um roteiro em EXATAMENTE {n_scenes} cenas para vídeo vertical (Reels/Shorts).\n"
            f"Modo: {eff_mode} ('story' = história animada infantil/geral fiel à passagem; 'place' = documentário curto 'Como era...' com fatos arqueológicos).\n"
            f"Público: {'infantil (Bichinhos da Arca)' if eff_audience == 'kids' else 'geral/família'}.\n"
            f"Referência: {reference}\n"
            f"Texto base: {passage_text or 'Use fielmente a passagem bíblica citada.'}\n"
            f"Local histórico ({eff_place_id}): {place_facts}\n"
            "Regras:\n"
            "- Linguagem acolhedora para crianças e famílias em português do Brasil, zero violência explícita.\n"
            f"{kids_rules}"
            "- `hook_title` DEVE ter no máximo 38 caracteres, citar nome bíblico/passagem concreta + curiosidade/stakes.\n"
            "- Campo `visual_en` em inglês, historicamente fiel ao século I (sem objetos modernos).\n"
            "- Para cenas dramáticas com Jesus use `shot_type`: 'close' (sem descrever close frontal do rosto).\n"
            "- Responda APENAS JSON válido no formato:\n"
            '{"title":"...","reference":"...","mode":"' + eff_mode + '","period":"...","hook_title":"...",'
            f'"characters":{default_chars},'
            '"scenes":[{"n":1,"narration":"...","location":"' + eff_place_id + '","visual_en":"...","mood":"calmo","shot_type":"wide","characters":' + default_chars + ',"seconds":8}]}'
        )
        raw_reply = _call_llm_for_story(llm_prompt)
        if raw_reply:
            try:
                parsed = _extract_json_object(raw_reply)
                parsed.setdefault("reference", reference)
                parsed.setdefault("mode", eff_mode)
                if eff_audience == "kids":
                    parsed.setdefault("style", "3d_kids_calm" if eff_kids_fmt == "calm_sleep" else "3d_kids")
                return validate_story_script(parsed, max_scenes=8, audience=eff_audience)
            except Exception as exc:
                log.warning(f"Roteiro LLM inválido ({exc}); usando roteiro curado de fallback.")

    if eff_audience == "kids":
        return get_curated_kids_poc_script(kids_format=eff_kids_fmt)

    norm_ref = re.sub(r"[^a-z0-9]+", "_", (reference or "").lower()).strip("_")
    if "mc_4" in norm_ref or "4_35" in norm_ref or not passage_text:
        return get_curated_poc_script("mc_4_35_41", mode=eff_mode)

    # Fallback genérico fiel a uma passagem passada offline
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", passage_text.strip()) if s.strip()]
    chunk_size = max(1, (len(sentences) + n_scenes - 1) // n_scenes)
    fallback_scenes = []
    for idx in range(n_scenes):
        slice_txt = " ".join(sentences[idx * chunk_size : (idx + 1) * chunk_size]).strip()
        if not slice_txt:
            slice_txt = f"Medite com fé na Palavra de Deus em {reference}."
        fallback_scenes.append(
            {
                "n": idx + 1,
                "narration": slice_txt,
                "location": eff_place_id,
                "visual_en": place.get("prompt_base_en", "1st-century Galilean biblical landscape") if place else "1st-century biblical landscape",
                "mood": "calmo",
                "shot_type": "close" if idx == n_scenes - 2 else "wide",
                "characters": ["jesus", "discipulos"] if eff_mode == "story" else [],
                "seconds": 8,
            }
        )
    return validate_story_script(
        {
            "title": f"História: {reference}",
            "reference": reference,
            "mode": eff_mode,
            "period": place.get("period", "Século I d.C.") if place else "Século I d.C.",
            "characters": ["jesus", "discipulos"],
            "scenes": fallback_scenes,
        },
        max_scenes=8,
    )


STORY_CATALOG: tuple[dict[str, str], ...] = (
    {"key": "mc_4_35_41", "reference": "Mc 4,35-41", "title": "A Tempestade Acalmada", "place_id": "mar_galileia_barco_pesca"},
    {"key": "lc_10_30_37", "reference": "Lc 10,30-37", "title": "O Bom Samaritano", "place_id": "jerico_estrada_judeia"},
    {"key": "1sm_17", "reference": "1Sm 17,40-50", "title": "Davi e Golias", "place_id": "jerico_estrada_judeia"},
    {"key": "jo_6_1_14", "reference": "Jo 6,1-14", "title": "A Multiplicação dos Pães", "place_id": "mar_galileia_barco_pesca"},
    {"key": "lc_19_1_10", "reference": "Lc 19,1-10", "title": "Zaqueu na Figueira", "place_id": "jerico_estrada_judeia"},
    {"key": "lc_2_1_14", "reference": "Lc 2,1-14", "title": "O Nascimento em Belém", "place_id": "belem_gruta_pastores"},
    {"key": "mt_3_13_17", "reference": "Mt 3,13-17", "title": "O Batismo no Rio Jordão", "place_id": "rio_jordao_deserto_judeia"},
    {"key": "dn_6", "reference": "Dn 6,16-23", "title": "Daniel na Cova dos Leões", "place_id": "babilonia_exilio"},
)


def pick_next_story_entry(used_references: set[str] | list[str] | tuple[str, ...]) -> dict[str, str]:
    """Escolhe próxima passagem do catálogo ainda não usada; recicla ao completar o ciclo."""
    used_low = " | ".join(str(r).lower() for r in (used_references or ()))
    for entry in STORY_CATALOG:
        if entry["reference"].lower() not in used_low and entry["title"].lower() not in used_low:
            return dict(entry)
    return dict(STORY_CATALOG[0])


def pick_next_place_entry(used_references: set[str] | list[str] | tuple[str, ...]) -> dict[str, Any]:
    """Escolhe próximo local histórico de places.json ainda não usado; recicla ao completar o ciclo."""
    from src.story.places import load_places

    places = list(load_places().values())
    if not places:
        raise RuntimeError("Nenhum local histórico disponível em places.json.")
    used_low = " | ".join(str(r).lower() for r in (used_references or ()))
    for place in places:
        pid = str(place.get("id", "")).lower()
        pname = str(place.get("name", "")).lower()
        if pid not in used_low and pname not in used_low:
            return dict(place)
    return dict(places[0])


KIDS_STORY_CATALOG: dict[str, tuple[dict[str, str], ...]] = {
    "pov_animal": (
        {"key": "kids_ovelhinha", "reference": "Lc 15,1-7", "title": "A Ovelhinha que se Perdeu", "place_id": "colinas_ovelhinha_kids", "character_id": "ovelhinha"},
        {"key": "kids_leaozinho", "reference": "Dn 6,16-23", "title": "O Leãozinho Amigo de Daniel", "place_id": "cova_dos_leoes_kids", "character_id": "leaozinho"},
        {"key": "kids_pombinha", "reference": "Gn 8,6-12", "title": "A Pombinha Mensageira da Arca", "place_id": "arca_de_noe_diluvio", "character_id": "pombinha"},
        {"key": "kids_jumentinho", "reference": "Lc 2,1-7", "title": "O Jumentinho Rumo a Belém", "place_id": "colinas_ovelhinha_kids", "character_id": "jumentinho"},
        {"key": "kids_peixinho", "reference": "Jn 1,17-2,10", "title": "O Peixinho que Ajudou Jonas", "place_id": "arca_de_noe_diluvio", "character_id": "peixinho"},
    ),
    "calm_sleep": (
        {"key": "kids_calm_sl23", "reference": "Sl 23,1-3", "title": "O Pastorzinho e as Águas Calmas", "place_id": "colinas_ovelhinha_kids", "character_id": "ovelhinha"},
        {"key": "kids_calm_mar", "reference": "Mc 4,35-41", "title": "O Barquinho no Mar Silencioso", "place_id": "mar_galileia_barco_pesca", "character_id": "pombinha"},
        {"key": "kids_calm_samuel", "reference": "1Sm 3,1-10", "title": "Samuel Ouve Deus no Silêncio", "place_id": "jerusalem_templo_herodes", "character_id": "ovelhinha"},
    ),
    "quiz_mystery": (
        {"key": "kids_quiz_arca", "reference": "Gn 6,14-22", "title": "Quem Construiu o Maior Barco?", "place_id": "arca_de_noe_diluvio", "character_id": "pombinha"},
        {"key": "kids_quiz_jumento", "reference": "Nm 22,21-31", "title": "Qual Animal Falou na Bíblia?", "place_id": "colinas_ovelhinha_kids", "character_id": "jumentinho"},
        {"key": "kids_quiz_davi", "reference": "1Sm 17,40-50", "title": "O Menino da Pedrinha Corajosa", "place_id": "colinas_ovelhinha_kids", "character_id": "davi"},
    ),
}


def pick_next_kids_story_entry(
    used_references: set[str] | list[str] | tuple[str, ...],
    kids_format: str = "pov_animal",
) -> dict[str, str]:
    """Escolhe próxima história infantil do catálogo conforme formato; recicla ao completar."""
    fmt = (kids_format or "pov_animal").strip().lower()
    catalog = KIDS_STORY_CATALOG.get(fmt, KIDS_STORY_CATALOG["pov_animal"])
    used_low = " | ".join(str(r).lower() for r in (used_references or ()))
    for entry in catalog:
        if entry["reference"].lower() not in used_low and entry["title"].lower() not in used_low:
            return dict(entry)
    return dict(catalog[0])


def get_curated_kids_poc_script(kids_format: str = "pov_animal") -> StoryScript:
    """Retorna roteiro infantil curado para validação offline dos formatos A, B e C."""
    fmt = (kids_format or "pov_animal").strip().lower()
    if fmt == "calm_sleep":
        raw = {
            "title": "O Pastorzinho e as Águas Calmas",
            "reference": "Sl 23,1-3",
            "mode": "story",
            "style": "3d_kids_calm",
            "period": "Pastagens de Belém",
            "hook_title": "Hora de dormir em paz • Salmo 23",
            "characters": ["ovelhinha"],
            "scenes": [
                {
                    "n": 1,
                    "narration": "A noite chegou devagarinho e o céu ganhou estrelinhas douradas.",
                    "location": "belem_gruta_pastores",
                    "visual_en": "green rolling Judean hills at soft golden twilight, first stars appearing, peaceful lamb resting on soft grass",
                    "mood": "paz",
                    "shot_type": "wide",
                    "characters": ["ovelhinha"],
                    "seconds": 8,
                },
                {
                    "n": 2,
                    "narration": "O Bom Pastor cuida de cada ovelhinha e nos leva para águas bem calminhas.",
                    "location": "belem_gruta_pastores",
                    "visual_en": "gentle crystal stream reflecting warm lantern glow, little lamb drinking peacefully beside a calm shepherd",
                    "mood": "sereno",
                    "shot_type": "medium",
                    "characters": ["ovelhinha"],
                    "seconds": 9,
                },
                {
                    "n": 3,
                    "narration": "Feche os olhinhos sem medo, pois o papai do céu guarda o seu sono. Boa noite!",
                    "location": "belem_gruta_pastores",
                    "visual_en": "cozy warm shelter at night with soft golden light, sleepy smiling lamb curled up peacefully under starry sky",
                    "mood": "paz",
                    "shot_type": "close",
                    "characters": ["ovelhinha"],
                    "seconds": 9,
                },
            ],
        }
        return validate_story_script(raw, max_scenes=8, audience="kids")

    if fmt == "quiz_mystery":
        raw = {
            "title": "Quem Construiu o Maior Barco?",
            "reference": "Gn 6,14-22",
            "mode": "story",
            "style": "3d_kids",
            "period": "Tempos Antigos",
            "hook_title": "Desafio Bíblico: Você sabe quem é?",
            "characters": ["pombinha"],
            "scenes": [
                {
                    "n": 1,
                    "narration": "Desafio relâmpago! Você consegue adivinhar quem construiu o maior barco da Bíblia?",
                    "location": "mar_galileia_barco_pesca",
                    "visual_en": "curious cute white dove looking at wooden planks and giant wooden ship silhouette in sunny meadow",
                    "mood": "calmo",
                    "shot_type": "wide",
                    "characters": ["pombinha"],
                    "seconds": 7,
                },
                {
                    "n": 2,
                    "narration": "Pista um: ele obedeceu a Deus mesmo quando ninguém via uma gotinha de chuva!",
                    "location": "mar_galileia_barco_pesca",
                    "visual_en": "sunny blue sky over wooden ark construction site, cheerful dove flying around wooden beams",
                    "mood": "calmo",
                    "shot_type": "medium",
                    "characters": ["pombinha"],
                    "seconds": 7,
                },
                {
                    "n": 3,
                    "narration": "Pista dois: bichinhos de dois em dois entraram para passear com ele!",
                    "location": "mar_galileia_barco_pesca",
                    "visual_en": "cute pairs of baby animals walking happily up a wooden ramp into a huge ark",
                    "mood": "milagre",
                    "shot_type": "wide",
                    "characters": ["pombinha"],
                    "seconds": 7,
                },
                {
                    "n": 4,
                    "narration": "Acertou quem disse Noé! Que possamos ter a mesma fé e obediência hoje!",
                    "location": "mar_galileia_barco_pesca",
                    "visual_en": "vibrant rainbow shining over peaceful wooden ark on calm water, joyful white dove with olive leaf",
                    "mood": "milagre",
                    "shot_type": "wide",
                    "characters": ["pombinha"],
                    "seconds": 8,
                },
            ],
        }
        return validate_story_script(raw, max_scenes=8, audience="kids")

    raw_pov = {
        "title": "A Ovelhinha que se Perdeu",
        "reference": "Lc 15,1-7",
        "mode": "story",
        "style": "3d_kids",
        "period": "Colinas da Galileia",
        "hook_title": "Oi! Eu me perdi do meu pastor!",
        "characters": ["ovelhinha"],
        "scenes": [
            {
                "n": 1,
                "narration": "Oi, amiguinhos! Eu sou a Pipoca, a ovelhinha mais curiosa do rebanho.",
                "location": "belem_gruta_pastores",
                "visual_en": "sunny green hillside with fluffy flock of sheep in background, adorable little lamb smiling at camera",
                "mood": "calmo",
                "shot_type": "medium",
                "characters": ["ovelhinha"],
                "seconds": 7,
            },
            {
                "n": 2,
                "narration": "Fui correndo atrás de uma borboleta colorida e, quando olhei, eu estava sozinha!",
                "location": "belem_gruta_pastores",
                "visual_en": "little lamb following a bright yellow butterfly near tall grass and gentle rocks, slightly worried cute eyes",
                "mood": "sereno",
                "shot_type": "wide",
                "characters": ["ovelhinha"],
                "seconds": 8,
            },
            {
                "n": 3,
                "narration": "Você sabe o que o Bom Pastor fez? Ele deixou noventa e nove ovelhas só para me procurar!",
                "location": "belem_gruta_pastores",
                "visual_en": "kind shepherd holding wooden staff searching gently over sunlit hill, calling out warmly",
                "mood": "calmo",
                "shot_type": "wide",
                "characters": ["ovelhinha"],
                "seconds": 8,
            },
            {
                "n": 4,
                "narration": "Quando ele me achou, me colocou nos ombros fazendo festa! Jesus nunca esquece de você!",
                "location": "belem_gruta_pastores",
                "visual_en": "happy smiling little lamb carried gently on warm shepherd shoulders under golden sunlight, joyful mood",
                "mood": "milagre",
                "shot_type": "close",
                "characters": ["ovelhinha"],
                "seconds": 8,
            },
        ],
    }
    return validate_story_script(raw_pov, max_scenes=8, audience="kids")


# ==============================================================================
# Estúdio Musical Infantil (Multi-entrada: Ideia | Passagem Bíblica | Música)
# ==============================================================================

DEFAULT_KIDS_MUSIC_STYLE_PROMPT = (
    "Uma música infantil cristã brasileira super alegre, animada e chiclete em 120 BPM, "
    "tom Dó Maior brilhante, estilo 3 Palavrinhas e Mundo Bita. Arranjo divertido com ukulele "
    "saltitante, xilofone brilhante, palmas rítmicas, baixo acústico fofo e bateria leve. "
    "Voz feminina soprano jovem, doce e cristalina cantando em português do Brasil com dicção "
    "perfeita, acompanhada por corinho infantil alegre nos ecos."
)


@dataclass
class MusicalScene:
    n: int
    lyric_lines: list[str]
    location: str
    visual_en: str
    mood: str = "calmo"
    shot_type: str = "medium"
    characters: list[str] = field(default_factory=lambda: ["ovelhinha"])
    seconds: float = 7.5
    is_chorus: bool = False
    reuse_scene_from: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class MusicalScript:
    title: str
    reference: str
    input_mode: str = "idea"  # "idea" | "passage" | "music"
    aspect_ratio: str = "both"  # "both" | "16:9" | "9:16"
    duration_target: int = 30
    style: str = "3d_kids"
    music_style_prompt: str = DEFAULT_KIDS_MUSIC_STYLE_PROMPT
    lyrics_text: str = ""
    hook_title: str = ""
    characters: list[str] = field(default_factory=lambda: ["ovelhinha"])
    scenes: list[MusicalScene] = field(default_factory=list)
    disclosure_label: str = "Ilustração e música geradas com auxílio de IA"

    @property
    def unique_scene_count(self) -> int:
        return sum(1 for s in self.scenes if s.reuse_scene_from is None)

    @property
    def total_seconds(self) -> float:
        return round(sum(max(3.0, float(s.seconds)) for s in self.scenes), 2)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["unique_scene_count"] = self.unique_scene_count
        data["total_seconds"] = self.total_seconds
        return data


def _probe_audio_duration_sec(audio_path: str | None) -> float:
    """Retorna a duração real de um arquivo de áudio via ffprobe, com fallback seguro."""
    if not audio_path:
        return 30.0
    try:
        import subprocess
        r = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                str(audio_path),
            ],
            capture_output=True, text=True, check=True,
        )
        val = float(r.stdout.strip())
        return max(10.0, min(240.0, val))
    except Exception:
        return 30.0


def validate_musical_script(raw: dict[str, Any]) -> MusicalScript:
    """Valida roteiro musical infantil e aplica bloqueio rigoroso de conteúdo impróprio."""
    if not isinstance(raw, dict):
        raise ValueError("Roteiro musical deve ser um dicionário.")

    title = str(raw.get("title") or "").strip()
    if not title:
        raise ValueError("Roteiro musical precisa de um título ('title').")
    reference = str(raw.get("reference") or "História Bíblica Infantil").strip()
    _check_safe_audience(f"{title} {raw.get('lyrics_text', '')}", audience="kids")

    input_mode = str(raw.get("input_mode") or "idea").strip().lower()
    if input_mode not in ("idea", "passage", "music"):
        input_mode = "idea"

    aspect_ratio = str(raw.get("aspect_ratio") or "both").strip().lower()
    if aspect_ratio not in ("both", "16:9", "9:16"):
        aspect_ratio = "both"

    duration_target = max(15, min(240, int(raw.get("duration_target") or 30)))
    raw_scenes = raw.get("scenes") or []
    if not isinstance(raw_scenes, list) or not (2 <= len(raw_scenes) <= 16):
        raise ValueError(f"Quantidade inválida de cenas musicais ({len(raw_scenes)}); esperado entre 2 e 16.")

    scenes: list[MusicalScene] = []
    seen_ns: set[int] = set()
    for idx, item in enumerate(raw_scenes, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"Cena musical {idx} inválida.")
        n = int(item.get("n") or idx)
        lines = [str(x).strip() for x in (item.get("lyric_lines") or []) if str(x).strip()]
        if not lines and item.get("narration"):
            lines = [str(item["narration"]).strip()]
        if not lines:
            lines = [f"♪ Louvando a Deus com alegria! ♪"]
        visual_en = str(item.get("visual_en") or "").strip()
        if not visual_en:
            raise ValueError(f"Cena musical {idx} precisa de 'visual_en'.")
        _check_safe_audience(" ".join(lines) + " " + visual_en, audience="kids")

        reuse_from = item.get("reuse_scene_from")
        if reuse_from is not None:
            reuse_from = int(reuse_from)
            if reuse_from not in seen_ns or reuse_from == n:
                reuse_from = None
        seen_ns.add(n)

        scenes.append(
            MusicalScene(
                n=n,
                lyric_lines=lines,
                location=str(item.get("location") or "belem_gruta_pastores").strip(),
                visual_en=visual_en,
                mood=str(item.get("mood") or "calmo").strip().lower(),
                shot_type=str(item.get("shot_type") or "medium").strip().lower(),
                characters=[str(c).strip() for c in (item.get("characters") or ["ovelhinha"]) if str(c).strip()],
                seconds=max(3.0, min(15.0, float(item.get("seconds") or 7.5))),
                is_chorus=bool(item.get("is_chorus", False)),
                reuse_scene_from=reuse_from,
            )
        )

    lyrics_text = str(raw.get("lyrics_text") or "").strip()
    if not lyrics_text:
        blocks = []
        for sc in scenes:
            tag = "[Chorus]" if sc.is_chorus else "[Verse]"
            blocks.append(f"{tag}\n" + "\n".join(sc.lyric_lines))
        lyrics_text = "\n\n".join(blocks)

    return MusicalScript(
        title=title,
        reference=reference,
        input_mode=input_mode,
        aspect_ratio=aspect_ratio,
        duration_target=duration_target,
        style=str(raw.get("style") or "3d_kids").strip(),
        music_style_prompt=str(raw.get("music_style_prompt") or DEFAULT_KIDS_MUSIC_STYLE_PROMPT).strip(),
        lyrics_text=lyrics_text,
        hook_title=str(raw.get("hook_title") or title)[:42],
        characters=[str(c).strip() for c in (raw.get("characters") or ["ovelhinha"]) if str(c).strip()],
        scenes=scenes,
    )


def _split_lyrics_into_chunks(lyrics_text: str, num_scenes: int) -> list[list[str]]:
    clean_lines = [
        ln.strip()
        for ln in (lyrics_text or "").splitlines()
        if ln.strip() and not re.match(r"^\[.+\]$", ln.strip())
    ]
    if not clean_lines:
        return [[f"♪ Louvando a Deus com alegria! ♪"] for _ in range(num_scenes)]
    chunks: list[list[str]] = [[] for _ in range(num_scenes)]
    for i, ln in enumerate(clean_lines):
        idx = min(num_scenes - 1, (i * num_scenes) // max(1, len(clean_lines)))
        chunks[idx].append(ln)
    for idx in range(num_scenes):
        if not chunks[idx]:
            chunks[idx] = [clean_lines[min(idx, len(clean_lines) - 1)]]
    return chunks


def generate_musical_kids_script(
    input_mode: str = "idea",
    content: str = "",
    reference: str = "",
    custom_audio_path: str | None = None,
    custom_lyrics: str = "",
    duration_target: int = 30,
    aspect_ratio: str = "both",
    characters: list[str] | None = None,
    allow_network: bool = True,
) -> MusicalScript:
    """
    Planeja roteiro + letra musical infantil a partir de 3 entradas:
      - 'idea': tema ou moral livre
      - 'passage': passagem bíblica
      - 'music': arquivo MP3/WAV pronto (+ letra opcional)
    Etapa 100% gratuita (usa apenas LLM texto ou fallback curado).
    """
    mode = (input_mode or "idea").strip().lower()
    if mode not in ("idea", "passage", "music"):
        mode = "idea"

    eff_chars = characters or ["ovelhinha"]
    eff_dur = int(_probe_audio_duration_sec(custom_audio_path)) if mode == "music" and custom_audio_path else int(duration_target or 30)
    num_scenes = 4 if eff_dur <= 40 else (8 if eff_dur <= 75 else 10)
    sec_per_scene = round(eff_dur / num_scenes, 2)

    place = infer_place_for_passage(reference or content, content)
    place_id = place["id"] if place else "belem_gruta_pastores"

    if allow_network and (GROQ_API_KEY or GEMINI_API_KEY):
        reuse_hint = (
            "- Para vídeos acima de 60s, marque cenas do 2º refrão com `reuse_scene_from` apontando para o número `n` da cena do 1º refrão para economizar custo."
            if num_scenes >= 8
            else "- Cada cena deve ter visual único (`reuse_scene_from`: null)."
        )
        lyrics_rule = (
            f"- O usuário já forneceu a letra abaixo; distribua EXATAMENTE estas linhas entre as {num_scenes} cenas:\n{custom_lyrics}"
            if custom_lyrics.strip()
            else "- Crie letra infantil alegre, rimada e chiclete em português do Brasil (2 linhas curtas por cena, estilo 3 Palavrinhas)."
        )
        llm_prompt = (
            "Você é compositor e diretor de animação cristã infantil 3D (Bichinhos da Arca / estilo Pixar).\n"
            f"Crie um clipe musical com EXATAMENTE {num_scenes} cenas totalizando ~{eff_dur} segundos.\n"
            f"Modo de entrada: {mode} | Tema/Base: {content or reference or 'A Ovelhinha Pipoca e o Bom Pastor'}\n"
            f"Referência bíblica: {reference or 'Livre / Valores Cristãos'}\n"
            f"Personagens disponíveis: {json.dumps(eff_chars)}\n"
            "Regras:\n"
            f"{lyrics_rule}\n"
            f"{reuse_hint}\n"
            "- Campo `visual_en` em inglês descrevendo ação alegre 3D Pixar (sem objetos modernos, sem texto, sem língua de fora).\n"
            "- Responda APENAS JSON válido no formato:\n"
            '{"title":"...","reference":"...","hook_title":"...",'
            f'"characters":{json.dumps(eff_chars)},'
            '"scenes":[{"n":1,"lyric_lines":["linha 1","linha 2"],"location":"' + place_id + '","visual_en":"...","mood":"calmo","shot_type":"medium","characters":' + json.dumps(eff_chars) + f',"seconds":{sec_per_scene},"is_chorus":false,"reuse_scene_from":null}}]}}'
        )
        raw_reply = _call_llm_for_story(llm_prompt)
        if raw_reply:
            try:
                parsed = _extract_json_object(raw_reply)
                parsed["input_mode"] = mode
                parsed["aspect_ratio"] = aspect_ratio
                parsed["duration_target"] = eff_dur
                if custom_lyrics.strip():
                    parsed["lyrics_text"] = custom_lyrics.strip()
                return validate_musical_script(parsed)
            except Exception as exc:
                log.warning(f"Roteiro musical LLM inválido ({exc}); usando fallback curado.")

    # Fallback curado (offline ou falha LLM)
    subject = (content or reference or "Ovelhinha Pipoca e o Bom Pastor").strip()
    if mode == "music" and custom_lyrics.strip():
        chunks = _split_lyrics_into_chunks(custom_lyrics, num_scenes)
        raw_scenes = []
        for idx in range(num_scenes):
            raw_scenes.append({
                "n": idx + 1,
                "lyric_lines": chunks[idx],
                "location": place_id,
                "visual_en": f"adorable 3D Pixar-style {', '.join(eff_chars)} singing and dancing joyfully in sunlit green hills about {subject[:60]}",
                "mood": "milagre" if idx == num_scenes - 1 else "calmo",
                "shot_type": "medium",
                "characters": eff_chars,
                "seconds": sec_per_scene,
                "is_chorus": idx >= num_scenes // 2,
                "reuse_scene_from": None,
            })
        return validate_musical_script({
            "title": subject[:45] if subject else "Canção da Turminha",
            "reference": reference or "Música Infantil",
            "input_mode": mode,
            "aspect_ratio": aspect_ratio,
            "duration_target": eff_dur,
            "lyrics_text": custom_lyrics.strip(),
            "characters": eff_chars,
            "scenes": raw_scenes,
        })

    if num_scenes == 4:
        base_scenes = [
            {
                "n": 1,
                "lyric_lines": ["Oi amiguinhos, eu sou a Pipoca!", "A ovelhinha que pula e brinca!"],
                "location": "belem_gruta_pastores",
                "visual_en": "sunny green hillside with fluffy flock of sheep in background, adorable little lamb smiling cheerfully",
                "mood": "calmo",
                "shot_type": "medium",
                "characters": eff_chars,
                "seconds": sec_per_scene,
                "is_chorus": False,
                "reuse_scene_from": None,
            },
            {
                "n": 2,
                "lyric_lines": ["Fui atrás da borboleta amarela", "E me perdi lá longe da colina!"],
                "location": "belem_gruta_pastores",
                "visual_en": "little lamb happily following a bright yellow butterfly near tall grass and wildflowers",
                "mood": "sereno",
                "shot_type": "wide",
                "characters": eff_chars,
                "seconds": sec_per_scene,
                "is_chorus": False,
                "reuse_scene_from": None,
            },
            {
                "n": 3,
                "lyric_lines": ["Mas o Bom Pastor me procurou!", "Deixou noventa e nove e me achou!"],
                "location": "belem_gruta_pastores",
                "visual_en": "kind smiling biblical shepherd holding wooden crook walking along sunlit hillside trail searching warmly",
                "mood": "calmo",
                "shot_type": "wide",
                "characters": eff_chars,
                "seconds": sec_per_scene,
                "is_chorus": True,
                "reuse_scene_from": None,
            },
            {
                "n": 4,
                "lyric_lines": ["Me pôs nos ombros fazendo festa!", "Jesus te ama e nunca te esquece!"],
                "location": "belem_gruta_pastores",
                "visual_en": "happy smiling little lamb carried gently on warm shepherd shoulders under golden sunlight, joyful mood",
                "mood": "milagre",
                "shot_type": "close",
                "characters": eff_chars,
                "seconds": sec_per_scene,
                "is_chorus": True,
                "reuse_scene_from": None,
            },
        ]
    else:
        # 8 ou 10 cenas com reaproveitamento de refrão
        templates = [
            (["Oi amiguinhos, vem cantar comigo!", f"Hoje tem história de {subject[:26]}!"], "adorable little lamb smiling on sunny green hillside with sheep flock", False, None),
            (["Com alegria e fé no coração,", "Vamos aprender essa linda lição!"], "little lamb jumping playfully near colorful flowers and olive trees", False, None),
            (["Quando um desafio aparecer,", "Eu não preciso ter medo de perder!"], "little lamb looking up curiously at bright golden sky and gentle butterfly", False, None),
            (["Jesus é o Bom Pastor que cuida de mim!", "Seu amor é grande e não tem fim!"], "kind shepherd smiling warmly walking on sunlit path looking with love", True, None),
            (["Batendo palmas vamos celebrar!", "Com o Bom Pastor vamos sempre cantar!"], "happy lamb carried gently on kind shepherd shoulders celebrating in golden light", True, None),
            (["Cada passo Ele vem me guiar,", "Com paz e carinho pra me abraçar!"], "little lamb walking beside shepherd along peaceful meadow trail", False, None),
            (["Jesus é o Bom Pastor que cuida de mim!", "Seu amor é grande e não tem fim!"], "kind shepherd smiling warmly walking on sunlit path looking with love", True, 4),
            (["Batendo palmas vamos celebrar!", "Com o Bom Pastor vamos sempre cantar!"], "happy lamb carried gently on kind shepherd shoulders celebrating in golden light", True, 5),
            (["Nosso Deus é bom o tempo todo!", "Ele guarda você e todo o seu povo!"], "joyful group of cute baby lambs dancing together in sunny meadow", False, None),
            (["Vem louvar com a Turminha da Arca!", "O amor de Jesus sempre nos marca!"], "cute little lamb waving happily under bright sunny rainbow sky", True, None),
        ]
        base_scenes = []
        for idx in range(num_scenes):
            lines_t, vis_t, is_ch, reuse_i = templates[idx % len(templates)]
            base_scenes.append({
                "n": idx + 1,
                "lyric_lines": lines_t,
                "location": place_id,
                "visual_en": vis_t,
                "mood": "milagre" if is_ch else "calmo",
                "shot_type": "medium",
                "characters": eff_chars,
                "seconds": sec_per_scene,
                "is_chorus": is_ch,
                "reuse_scene_from": reuse_i if (reuse_i and reuse_i < idx + 1) else None,
            })

    return validate_musical_script({
        "title": subject[:45] if subject else "Canção da Ovelhinha Pipoca",
        "reference": reference or ("Lc 15,1-7" if "ovelh" in subject.lower() or "pipoca" in subject.lower() else "Valores Cristãos"),
        "input_mode": mode,
        "aspect_ratio": aspect_ratio,
        "duration_target": eff_dur,
        "characters": eff_chars,
        "scenes": base_scenes,
    })
