"""Fonte única dos horários operacionais do scheduler.
Grade otimizada de alta conversão: horários principais com espaçamento saudável:
  - 06:30: Evangelho do Dia (Vídeo 9:16)
  - 09:30: Evangelho do Dia - Parte 2 (somente quando o texto integral exige 2 vídeos)
  - 12:00: Santo do Dia Oficial (Vídeo 9:16)
  - 15:00 (seg/qua/sex): Hora da Misericórdia (Vídeo 9:16)
  - 15:30 (ter/qui/sáb/dom): Rascunho de História Bíblica 3D ou "Como era..." para revisão humana
  - 21:30: Devoção Noturna & Completas (Vídeo 9:16)
  - 23:15: Analytics & Sincronização de Métricas
"""
from datetime import date

LIVE_SYNC_MORNING = "05:30"
MORNING = "06:30"
MORNING_PART2 = "09:30"
LIVE_SYNC_MIDDAY = "11:30"
MIDDAY = "12:00"
MERCY_HOUR = "15:00"
NOVENA_TIME = "17:30"
EVENING = "21:30"
ANALYTICS = "23:15"

# Horários do Canal Evangélico / Gospel
GOSPEL_MORNING = "06:00"     # Café com Deus / Palavra Matinal
GOSPEL_MIDDAY = "12:00"      # Pílula de Fé (Ansiedade, Força, Família)
GOSPEL_EVENING = "21:00"     # Oração da Noite & Salmo de Paz

# 0=seg, 2=qua, 4=sex (dias sem geração semanal de histórias 3D às 15:30)
MERCY_HOUR_DAYS: tuple[int, ...] = (0, 2, 4)


def is_mercy_hour_day(target_date: date | None = None) -> bool:
    """Retorna True em seg/qua/sex, dias agendados para a Hora da Misericórdia (15:00)."""
    wd = (target_date or date.today()).weekday()
    return wd in MERCY_HOUR_DAYS


STORY_TIME = "15:30"
# 0=seg, 1=ter, 2=qua, 3=qui, 4=sex, 5=sab, 6=dom
WEEKLY_STORY_DAYS: dict[int, str] = {
    1: "story",
    3: "story",
    5: "story",
    6: "place",
}


def resolve_weekly_story_mode(target_date: date | None = None) -> str | None:
    """Retorna 'story' (ter/qui/sáb), 'place' (dom) ou None nos demais dias."""
    wd = (target_date or date.today()).weekday()
    return WEEKLY_STORY_DAYS.get(wd)


# Grade Semanal de Devoções Intercaladas das 21:30 (Tradição Popular Católica):
# 0=Seg (São Miguel), 1=Ter (Santo Antônio), 2=Qua (Santo Expedito),
# 3=Qui (São Bento), 4=Sex (Santa Rita), 5=Sáb (Nossa Senhora Aparecida), 6=Dom (Salmo 91 / Paz)
DEVOTIONAL_SCHEDULE: dict[int, dict[str, str]] = {
    0: {"key": "sao_miguel", "name": "São Miguel Arcanjo", "focus": "Oração de Combate e Livramento"},
    1: {"key": "santo_antonio", "name": "Santo Antônio", "focus": "Bênção da Família e do Pão"},
    2: {"key": "santo_expedito", "name": "Santo Expedito", "focus": "Causas Justas e Urgentes"},
    3: {"key": "sao_bento", "name": "São Bento", "focus": "A Cruz Sagrada e Proteção do Lar"},
    4: {"key": "santa_rita", "name": "Santa Rita de Cássia", "focus": "Causas Impossíveis e Aflições"},
    5: {"key": "nossa_senhora", "name": "Nossa Senhora Aparecida", "focus": "Consagração e Proteção Materna"},
    6: {"key": "salmo_paz", "name": "Salmo de Proteção", "focus": "Salmo 91 / Bênção da Noite"},
}


def resolve_evening_devotion(target_date: date | None = None) -> dict[str, str]:
    """Retorna a devoção popular designada para a noite do dia da semana informado."""
    wd = (target_date or date.today()).weekday()
    return DEVOTIONAL_SCHEDULE.get(wd, DEVOTIONAL_SCHEDULE[0])


DAILY_JOBS = (
    (LIVE_SYNC_MORNING, "pré-render da live: evangelho de hoje (16:9 e 9:16)"),
    (MORNING, "evangelho do dia matinal"),
    (MORNING_PART2, "evangelho do dia - parte 2 (se houver)"),
    (LIVE_SYNC_MIDDAY, "pré-render da live: santo de hoje (16:9 e 9:16)"),
    (MIDDAY, "santo do dia oficial"),
    (MERCY_HOUR, "hora da misericórdia (seg/qua/sex)"),
    (NOVENA_TIME, "novena litúrgica (quando ativa no catálogo)"),
    (EVENING, "devoção noturna & completas (grade intercalada)"),
    (ANALYTICS, "sincronização de métricas"),
)

GOSPEL_DAILY_JOBS = (
    (GOSPEL_MORNING, "café com deus / palavra matinal"),
    (GOSPEL_MIDDAY, "pílula de fé (ansiedade / cura / família)"),
    (GOSPEL_EVENING, "oração da noite & salmo de paz"),
)
