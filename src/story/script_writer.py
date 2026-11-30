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


def _check_safe_audience(text: str) -> None:
    low = (text or "").lower()
    for term in _VIOLENCE_BLOCKLIST:
        if term in low:
            raise ValueError(f"Conteúdo impróprio para público infantil/geral detectado: '{term}'.")


def validate_story_script(raw: dict[str, Any], max_scenes: int = 8) -> StoryScript:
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

        _check_safe_audience(f"{narration} {visual_en}")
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


def generate_story_script(
    reference: str,
    passage_text: str = "",
    mode: str = "story",
    place_id: str | None = None,
    num_scenes: int = STORY_MAX_SCENES,
    allow_network: bool = True,
) -> StoryScript:
    """
    Gera roteiro em cenas JSON via LLM (Groq/Gemini) com contexto histórico do local,
    caindo com segurança para roteiro curado offline quando indisponível.
    """
    eff_mode = (mode or "story").strip().lower()
    place = infer_place_for_passage(reference, passage_text)
    eff_place_id = place_id or (place["id"] if place else "mar_galileia_barco_pesca")
    n_scenes = max(3, min(8, int(num_scenes or 6)))

    if allow_network and (GROQ_API_KEY or GEMINI_API_KEY):
        place_facts = "; ".join(place.get("archaeological_facts", [])[:3]) if place else ""
        llm_prompt = (
            "Você é roteirista cristão infantil e historiador bíblico.\n"
            f"Crie um roteiro em EXATAMENTE {n_scenes} cenas para vídeo vertical (Reels/Shorts).\n"
            f"Modo: {eff_mode} ('story' = história animada infantil/geral fiel à passagem; 'place' = documentário curto 'Como era...' com fatos arqueológicos).\n"
            f"Referência: {reference}\n"
            f"Texto base: {passage_text or 'Use fielmente a passagem bíblica citada.'}\n"
            f"Local histórico ({eff_place_id}): {place_facts}\n"
            "Regras:\n"
            "- Linguagem acolhedora para crianças e famílias em português do Brasil, zero violência explícita.\n"
            "- `hook_title` DEVE ter no máximo 38 caracteres, citar nome bíblico/passagem concreta + curiosidade/stakes.\n"
            "- Campo `visual_en` em inglês, historicamente fiel ao século I (sem objetos modernos).\n"
            "- Para cenas dramáticas com Jesus use `shot_type`: 'close' (sem descrever close frontal do rosto).\n"
            "- Responda APENAS JSON válido no formato:\n"
            '{"title":"...","reference":"...","mode":"' + eff_mode + '","period":"...","hook_title":"...","characters":["jesus","discipulos"],'
            '"scenes":[{"n":1,"narration":"...","location":"' + eff_place_id + '","visual_en":"...","mood":"calmo","shot_type":"wide","characters":["jesus"],"seconds":8}]}'
        )
        raw_reply = _call_llm_for_story(llm_prompt)
        if raw_reply:
            try:
                parsed = _extract_json_object(raw_reply)
                parsed.setdefault("reference", reference)
                parsed.setdefault("mode", eff_mode)
                return validate_story_script(parsed, max_scenes=8)
            except Exception as exc:
                log.warning(f"Roteiro LLM inválido ({exc}); usando roteiro curado de fallback.")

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
