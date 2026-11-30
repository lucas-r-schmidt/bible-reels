from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from src.media_gen import avatar_builder
from src.media_gen.carousel_builder import build_saint_narration_text
from src.media_gen.tts import build_gospel_narration_text, build_prayer_narration_text


class AvatarStorytellerTests(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_resolve_narrator_style_auto_alternates_by_post_id(self):
        self.assertEqual(avatar_builder.resolve_narrator_style("auto", post_id=211), "first_person")
        self.assertEqual(avatar_builder.resolve_narrator_style("auto", post_id=212), "mascot")
        self.assertEqual(avatar_builder.resolve_narrator_style("classic", post_id=211), "classic")
        self.assertEqual(avatar_builder.resolve_narrator_style("mascot", post_id=211), "mascot")
        self.assertEqual(avatar_builder.resolve_narrator_style("first_person", post_id=212), "first_person")

    def test_resolve_character_identity_for_all_content_types(self):
        mascot = avatar_builder.resolve_character_identity("saint", "São Clemente I (23/11)", "mascot")
        self.assertEqual(mascot["slug"], "mascot_friar_lucas")
        self.assertEqual(mascot["display_name"], "Frei Lucas")

        fp_saint = avatar_builder.resolve_character_identity("saint", "Santa Isabel da Hungria (17/11)", "first_person")
        self.assertTrue(fp_saint["slug"].startswith("fp_saint_"))
        self.assertEqual(fp_saint["display_name"], "Santa Isabel da Hungria")

        fp_gospel = avatar_builder.resolve_character_identity("gospel", "Evangelho (Lc 21,1-4) - 23/11", "first_person")
        self.assertEqual(fp_gospel["slug"], "fp_evangelist_s_o_lucas")
        self.assertEqual(fp_gospel["display_name"], "São Lucas")

        fp_psalm = avatar_builder.resolve_character_identity("psalm", "Salmo (Sl 150,1-6) - 18/11", "first_person")
        self.assertEqual(fp_psalm["slug"], "fp_king_david")
        self.assertEqual(fp_psalm["display_name"], "Rei Davi")

    def test_offline_avatar_sprites_and_ffconcat_timeline(self):
        identity = avatar_builder.resolve_character_identity("saint", "São Francisco de Assis (04/10)", "mascot")
        with patch.object(avatar_builder, "AVATAR_CACHE_DIR", self.tmp_dir / "cache"):
            base_img = avatar_builder.get_or_create_avatar_image(identity, allow_network=False)
            self.assertTrue(base_img.is_file())
            self.assertGreater(base_img.stat().st_size, 1000)

            sprites = avatar_builder.build_avatar_sprites(base_img, self.tmp_dir / "sprites", size=240)
            expected_keys = {"idle", "blink", "talk_1", "talk_2", "talk_3", "talk_blink"}
            self.assertEqual(set(sprites.keys()), expected_keys)
            for sp_path in sprites.values():
                self.assertTrue(sp_path.is_file())
                with Image.open(sp_path) as im:
                    self.assertEqual(im.mode, "RGBA")
                    self.assertEqual(im.size, (240, 240))

            envelope = avatar_builder.extract_audio_rms_envelope(None, step_sec=0.08, fallback_dur=4.0)
            self.assertGreaterEqual(len(envelope), 40)

            timeline = avatar_builder.build_avatar_concat_timeline(
                sprites, envelope, self.tmp_dir / "avatar_timeline.txt", step_sec=0.08, min_total_sec=5.0
            )
            content = timeline.read_text(encoding="utf-8")
            self.assertTrue(content.startswith("ffconcat version 1.0\n"))
            self.assertIn("duration ", content)

    def test_narration_modes_preserve_biblical_and_saint_content(self):
        saint_fp = build_saint_narration_text(
            "Santa Isabel da Hungria (17/11)",
            "Serviu aos pobres",
            "Isabel dedicou sua fortuna e cuidado aos doentes.",
            "Senhor, dai-nos caridade.",
            hook_title="Ela largou a coroa",
            narrator_style="first_person",
        )
        self.assertIn("Eu sou Santa Isabel da Hungria", saint_fp)
        self.assertIn("Isabel dedicou sua fortuna", saint_fp)

        saint_mascot = build_saint_narration_text(
            "Santa Isabel da Hungria (17/11)",
            "Serviu aos pobres",
            "Isabel dedicou sua fortuna e cuidado aos doentes.",
            "Senhor, dai-nos caridade.",
            hook_title="Ela largou a coroa",
            narrator_style="mascot",
        )
        self.assertIn("Paz e bem! Hoje vou te contar a história de Santa Isabel da Hungria.", saint_mascot)

        verse_body = "Naquele tempo, Jesus olhou e viu os ricos depositando suas ofertas."
        gospel_fp = build_gospel_narration_text(
            "Evangelho (Lc 21,1-4) - 23/11",
            verse_body + "\n\n— Lc 21,1-4",
            concise=False,
            hook_title="O pouco com amor vale muito",
            narrator_style="first_person",
        )
        self.assertIn("Eu sou o evangelista São Lucas", gospel_fp)
        self.assertIn(verse_body, gospel_fp)

        gospel_mascot = build_gospel_narration_text(
            "Evangelho (Lc 21,1-4) - 23/11",
            verse_body + "\n\n— Lc 21,1-4",
            concise=False,
            hook_title="O pouco com amor vale muito",
            narrator_style="mascot",
        )
        self.assertIn("Paz e bem! Ouça o Evangelho segundo São Lucas, capítulo 21.", gospel_mascot)
        self.assertIn(verse_body, gospel_mascot)

        psalm_fp = build_prayer_narration_text(
            "Salmo (Sl 150,1-6) - 18/11",
            "Louvai o Senhor no seu santuário.",
            hook_title="Blinde seu lar",
            narrator_style="first_person",
        )
        self.assertIn("Eu sou o Rei Davi, e clamei a Deus com o Salmo 150.", psalm_fp)

    def test_resolve_character_identity_gospel_niche(self):
        # Mascote Gospel: Mentor Davi
        gospel_mascot = avatar_builder.resolve_character_identity(
            "verse", "Filipenses 4:13", "mascot", channel_niche="gospel"
        )
        self.assertEqual(gospel_mascot["slug"], "mascot_gospel_davi")
        self.assertEqual(gospel_mascot["display_name"], "Mentor Davi")
        self.assertIn("evangelical Christian mentor", gospel_mascot["avatar_prompt"])
        self.assertNotIn("Catholic", gospel_mascot["avatar_prompt"])
        self.assertNotIn("halo", gospel_mascot["avatar_prompt"])

        # First person Gospel para Evangelhos: Evangelista Lucas (sem 'São')
        fp_gospel = avatar_builder.resolve_character_identity(
            "gospel", "Evangelho (Lc 21,1-4) - 23/11", "first_person", channel_niche="gospel"
        )
        self.assertEqual(fp_gospel["slug"], "fp_evangelist_evangelista_lucas")
        self.assertEqual(fp_gospel["display_name"], "Evangelista Lucas")
        self.assertNotIn("São", fp_gospel["display_name"])

        # First person Gospel para Epístolas: Apóstolo Paulo
        fp_paul = avatar_builder.resolve_character_identity(
            "verse", "Filipenses 4:13", "first_person", channel_niche="gospel"
        )
        self.assertEqual(fp_paul["slug"], "fp_apostle_paul")
        self.assertEqual(fp_paul["display_name"], "Apóstolo Paulo")

    def test_gospel_narration_greetings_and_evangelist_without_sao(self):
        verse_body = "O Senhor é o meu pastor, nada me faltará."
        # Mascote Gospel usa 'Graça e paz!' e não 'Paz e bem!'
        psalm_gospel_mascot = build_prayer_narration_text(
            "Salmo (Sl 23,1-3)",
            verse_body,
            hook_title="Deus cuida de você",
            narrator_style="mascot",
            channel_niche="gospel",
        )
        self.assertIn("Graça e paz!", psalm_gospel_mascot)
        self.assertNotIn("Paz e bem!", psalm_gospel_mascot)

        # Evangelho Gospel usa 'Graça e paz!' e 'Lucas' sem 'São'
        gospel_text = build_gospel_narration_text(
            "Evangelho (Lc 12,22-31)",
            "Não andeis ansiosos pela vossa vida.",
            concise=True,
            hook_title="Vença a ansiedade",
            narrator_style="mascot",
            channel_niche="gospel",
        )
        self.assertIn("Graça e paz!", gospel_text)
        self.assertIn("Lucas", gospel_text)
        self.assertNotIn("São Lucas", gospel_text)
        self.assertNotIn("Palavra da Salvação", gospel_text)
        self.assertIn("Esta é a Palavra de Deus", gospel_text)


if __name__ == "__main__":
    unittest.main()
