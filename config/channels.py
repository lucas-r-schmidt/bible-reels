"""
config/channels.py
-------------------
Definições dos perfis multi-canal suportados pelo Bible Reels:
1. 'catholic': Canal Católico (Liturgia CNBB, Evangelho do Dia, Santo do Dia, Angelus, Devoções)
2. 'gospel': Canal Evangélico / Gospel (Café com Deus, Pílula de Fé, Promessas Bíblicas, Salmo da Noite)
"""
from dataclasses import dataclass
from typing import Literal

NicheType = Literal["catholic", "gospel"]

NICHE_CATHOLIC: NicheType = "catholic"
NICHE_GOSPEL: NicheType = "gospel"


@dataclass(frozen=True)
class ChannelProfile:
    niche: NicheType
    display_name: str
    description: str
    bible_translation: str
    daily_slots: list[str]
    live_stream_prefix: str
    cta_prayer_text: str


CHANNEL_PROFILES: dict[NicheType, ChannelProfile] = {
    NICHE_CATHOLIC: ChannelProfile(
        niche=NICHE_CATHOLIC,
        display_name="Católico / Mensagens Diárias",
        description="Liturgia diária, Evangelho do dia, Santo do dia, Terço da Misericórdia e Devoção da Noite.",
        bible_translation="livre",
        daily_slots=["06:30", "12:00", "15:00", "21:30"],
        live_stream_prefix="catholic",
        cta_prayer_text="Peça a bênção e deixe sua intenção nos comentários. Siga para receber a Palavra diária e o Santo do Dia.",
    ),
    NICHE_GOSPEL: ChannelProfile(
        niche=NICHE_GOSPEL,
        display_name="Evangélico / Café com Deus",
        description="Palavra matinal, promessas bíblicas, consolo contra ansiedade e oração de fé da noite.",
        bible_translation="almeida",
        daily_slots=["06:00", "12:00", "21:00"],
        live_stream_prefix="gospel",
        cta_prayer_text="Se esta Palavra tocou seu coração, digite 'Amém', compartilhe com quem precisa de força e siga nosso canal para a sua bênção diária.",
    ),
}


def get_channel_profile(niche: str = "catholic") -> ChannelProfile:
    n = (niche or "catholic").lower().strip()
    return CHANNEL_PROFILES.get(n, CHANNEL_PROFILES[NICHE_CATHOLIC])
