"""
tests/test_contemplative_prayer.py
-----------------------------------
Validação dos recursos do formato Oração Contemplativa da Manhã:
1. Roteiro e narração contínua em 1ª pessoa sem saudações institucionais de canal
2. Legendas ASS compactas (KaraokeCompact: 2-4 palavras por linha, amarelo, MarginV=380)
3. Formatação devocional e hook para YouTube Shorts e Instagram Reels
4. Perfil de voz sereno e meditativo
"""
import re
from pathlib import Path
import unittest

from src.media_gen.tts import (
    build_ass_file,
    build_contemplative_prayer_narration,
    select_voice_profile,
)
from src.processor.ai_formatter import format_contemplative_morning_prayer


class TestContemplativePrayer(unittest.TestCase):
    def test_contemplative_prayer_narration_gospel_and_catholic(self):
        sample_prayer = (
            "Senhor meu Deus, neste amanhecer entrego meus passos a Ti. "
            "Abençoa minha família, traz sabedoria ao meu trabalho e livra-nos de todo o mal."
        )

        # Gospel
        g_narration = build_contemplative_prayer_narration(
            sample_prayer, channel_niche="gospel", hook_title="COMECE SEU DIA COM DEUS"
        )
        self.assertNotIn("graça e paz", g_narration.lower())
        self.assertNotIn("paz e bem", g_narration.lower())
        self.assertNotIn("deixe seu amém nos comentários", g_narration.lower())
        self.assertTrue(g_narration.endswith("Em nome de Jesus Cristo, amém."))

        # Catholic
        c_narration = build_contemplative_prayer_narration(
            sample_prayer, channel_niche="catholic"
        )
        self.assertNotIn("paz e bem", c_narration.lower())
        self.assertTrue(c_narration.endswith("Em nome do Pai, do Filho e do Espírito Santo, amém."))

    def test_compact_prayer_subtitles_ass(self):
        sentences = [
            (0.0, 3.2, "Senhor meu Deus e Pai amado"),
            (3.2, 4.0, "neste novo amanhecer eu me coloco em Tua presença santa"),
        ]
        out_ass = Path("output/test_compact_prayer_subtitles.ass")
        try:
            build_ass_file(sentences, out_ass, subtitle_style="compact_prayer")
            self.assertTrue(out_ass.is_file())
            content = out_ass.read_text(encoding="utf-8")
            # Verifica presença de KaraokeCompact
            self.assertIn("Style: KaraokeCompact,Montserrat,62,&H0000EAFF", content)
            self.assertIn(",380,1", content)  # MarginV=380
            # Verifica chunks curtos nos diálogos
            dialogues = [line for line in content.splitlines() if line.startswith("Dialogue:")]
            self.assertGreaterEqual(len(dialogues), 3)
            for d in dialogues:
                self.assertIn("KaraokeCompact", d)
                words_in_line = len(re.findall(r"\\k\d+\}([^\s]+)", d))
                self.assertLessEqual(words_in_line, 4)
        finally:
            out_ass.unlink(missing_ok=True)

    def test_formatter_contemplative_morning_prayer(self):
        data = format_contemplative_morning_prayer(channel_niche="gospel", theme="gratitude")
        self.assertIn("hook_title", data)
        self.assertTrue(
            any(k in data["hook_title"].upper() for k in ("COMECE SEU DIA", "ORAÇÃO DA MANHÃ"))
        )
        self.assertIn("prayer_body", data)
        words = data["prayer_body"].split()
        self.assertGreaterEqual(len(words), 120)
        self.assertIn("caption", data)
        self.assertIn("Amém", data["caption"])
        self.assertIn("visual_prompt", data)
        self.assertIn("Jesus", data["visual_prompt"])
        self.assertIn("sunrise", data["visual_prompt"].lower())

    def test_voice_profile_contemplative(self):
        voice, rate, pitch = select_voice_profile(source="contemplative_prayer")
        self.assertEqual(voice, "pt-BR-AntonioNeural")
        self.assertEqual(rate, "-6%")
        self.assertEqual(pitch, "-2Hz")


if __name__ == "__main__":
    unittest.main()
