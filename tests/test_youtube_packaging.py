import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from src.collector import saints
from src.media_gen import carousel_builder
from src.media_gen.image_builder import _sanitize_render_text
from src.media_gen.tts import build_novena_narration_text
from src.processor.ai_formatter import _sanitize_hook_title
from src.publisher.buffer_api import (
    _format_youtube_description,
    _youtube_title,
    publish_via_buffer,
)


class YouTubePackagingTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp())
        self.video_file = self.temp_dir / "post_0200.mp4"
        self.video_file.write_bytes(b"dummy video data")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_youtube_title_uses_hook_and_reference_anchor_under_60_chars(self):
        cases = [
            (
                "📖 Evangelho do Dia — Lc 12,54-59",
                "Julgue com Justiça Hoje",
                "Evangelho (Lc 12,54-59) - 23/10",
                "Lc 12,54-59",
            ),
            (
                "📜 Salmo 23 Completo",
                "SALMO DE PROTEÇÃO E PAZ",
                "Salmo 23 Completo (O Senhor é o meu Pastor)",
                "Salmo 23",
            ),
            (
                "🕊️ Novena de São Judas Tadeu — 8º Dia de 9",
                "Não desista: o 8º dia muda tudo",
                "Novena de São Judas Tadeu (8º Dia) - 26/10",
                "8º",
            ),
            (
                "🕊️ Santo do Dia: Santo Antônio de Sant’Anna Galvão (25/10)",
                "O que Santo Galvão fez muda sua fé",
                "Santo Antônio de Sant’Anna Galvão (25/10)",
                "Galvão",
            ),
        ]
        for cap, hook, ref, expected_anchor in cases:
            yt_t = _youtube_title(cap, hook_title=hook, reference=ref)
            self.assertLessEqual(len(yt_t), 60, f"Title too long: {yt_t}")
            self.assertTrue(yt_t.endswith("#Shorts"))
            self.assertIn(expected_anchor, yt_t)
            all_caps_words = [w for w in yt_t.split() if len(w) >= 2 and w.isupper() and w != "#SHORTS"]
            self.assertLessEqual(len(all_caps_words), 2, f"Too many ALL-CAPS words: {yt_t}")

    def test_youtube_title_fallback_without_hook_strips_emojis_and_avoids_midword_cut(self):
        long_cap = (
            "🕊️ Santo do Dia: São João de Capistrano (23/10) — "
            "Patrono dos capelães militares e valoroso combatente de Cristo!"
        )
        yt_t = _youtube_title(long_cap)
        self.assertLessEqual(len(yt_t), 60)
        self.assertNotIn("🕊", yt_t)
        self.assertNotIn("...", yt_t)
        self.assertTrue(yt_t.endswith("#Shorts"))

    def test_youtube_description_places_reference_in_top_two_lines(self):
        desc = _format_youtube_description(
            "Quando o peso for demais, Deus sustenta.\n\nTexto completo.",
            reference="Salmos 46:1 - 25/11",
        )
        top_two = "\n".join(desc.splitlines()[:2])
        self.assertIn("Salmos 46:1", top_two)

        already = _format_youtube_description(
            "📖 Evangelho do Dia — Lc 12,54-59\n\nTexto.",
            reference="Evangelho (Lc 12,54-59) - 23/10",
        )
        self.assertTrue(already.startswith("📖 Evangelho do Dia — Lc 12,54-59"))

    @patch("src.publisher.buffer_api._gql")
    @patch("src.publisher.buffer_api.list_channels")
    @patch("src.publisher.buffer_api._resolve_channel_ids")
    @patch("src.publisher.webhook.resolve_public_media_url")
    def test_publish_via_buffer_sends_hook_title_to_youtube_graphql(
        self, mock_resolve_url, mock_channel_ids, mock_channels, mock_gql
    ):
        mock_channel_ids.return_value = ["ch_ig", "ch_tk", "ch_yt"]
        mock_channels.return_value = [
            {"id": "ch_ig", "service": "instagram"},
            {"id": "ch_tk", "service": "tiktok"},
            {"id": "ch_yt", "service": "youtube"},
        ]
        mock_resolve_url.return_value = "https://res.cloudinary.com/test/video.mp4"
        mock_gql.return_value = {"createPost": {"post": {"id": "buf_yt_1"}}}

        post_data = {
            "id": 200,
            "reference": "Evangelho (Lc 12,54-59) - 23/10",
            "verse_source": "gospel",
            "hook_title": "Você sabe ler os sinais?",
            "video_path": str(self.video_file),
            "caption": "📖 Evangelho do Dia — Lc 12,54-59\n\nTexto integral.",
        }
        with patch("os.getenv", return_value=""):
            ok = publish_via_buffer(post_data)

        self.assertTrue(ok)
        self.assertEqual(mock_gql.call_count, 3)
        yt_queries = [c.args[0] for c in mock_gql.call_args_list if "youtube:" in c.args[0]]
        self.assertEqual(len(yt_queries), 1)
        self.assertIn(json.dumps("Você sabe ler os sinais? (Lc 12,54-59) #Shorts"), yt_queries[0])

    @patch("src.publisher.buffer_api._publish_via_gateway")
    def test_publish_via_buffer_gateway_splits_youtube_title_and_description(self, mock_gw):
        mock_gw.return_value = True
        post_data = {
            "id": 201,
            "reference": "Salmos 23:1",
            "verse_source": "psalm",
            "hook_title": "O medo não vence hoje",
            "video_path": str(self.video_file),
            "caption": "O Senhor é meu pastor e nada me faltará.",
        }
        with patch.dict("os.environ", {"BUFFER_GATEWAY_URL": "http://localhost:8090"}, clear=False):
            ok = publish_via_buffer(post_data)

        self.assertTrue(ok)
        yt_calls = [c.kwargs for c in mock_gw.call_args_list if c.kwargs.get("services") == "youtube"]
        self.assertEqual(len(yt_calls), 1)
        self.assertEqual(yt_calls[0]["title"], "O medo não vence hoje (Salmo 23) #Shorts")
        self.assertIn("Salmos 23:1", yt_calls[0]["text"].splitlines()[0])

    def test_hook_sanitizer_blocks_cold_labels_and_overlong_hooks(self):
        fb = "O que Jesus diz hoje acalma o coração"
        for bad in (
            "SALMO DE PROTEÇÃO E PAZ",
            "NOVENA: 8º DIA (SÃO JUDAS TADEU)",
            "SANTO DO DIA: SÃO JOÃO",
            "EVANGELHO DO DIA",
            "Oração Poderosa",
            "Uma frase extremamente longa que passa muito do limite máximo de cinquenta e cinco caracteres",
        ):
            self.assertEqual(_sanitize_hook_title(bad, fb), fb)
        self.assertEqual(_sanitize_hook_title("Por que Ele acalmou o mar?", fb), "Por que Ele acalmou o mar?")

    def test_novena_narration_opens_with_hook_title(self):
        text = build_novena_narration_text(
            "Novena de São Judas Tadeu (8º Dia) - 26/10",
            "São Judas Tadeu, rogai por nós nas causas difíceis.",
            hook_title="Sua causa parece impossível?",
        )
        self.assertTrue(text.startswith("Sua causa parece impossível? [PAUSE:0.3]"))
        self.assertIn("8º Dia da Novena de São Judas Tadeu.", text)

    def test_sanitize_render_text_removes_tofu_glyphs_and_renders_gospel_cover(self):
        self.assertEqual(
            _sanitize_render_text("📖 Proclamação ➔ Lc 12,54‑59 🙏✝️"),
            "Proclamação >> Lc 12,54-59",
        )
        with (
            patch.object(carousel_builder, "CAROUSEL_OUTPUT_DIR", self.temp_dir / "carousels"),
            patch("src.collector.backgrounds.get_thematic_background", return_value=None),
        ):
            slides = carousel_builder.generate_gospel_carousel(
                post_id=301,
                reference="Evangelho (Lc 12,54-59) - 23/10",
                full_text="Naquele tempo, disse Jesus às multidões.",
                hook_title="Você sabe ler os sinais?",
                generate_video_scenes=True,
                with_audio=False,
            )
            self.assertTrue(any(p.is_file() for p in slides))

    def test_get_saint_images_token_matching_prevents_cross_saint_collision(self):
        fake_dir = self.temp_dir / "saints_images"
        fake_dir.mkdir(parents=True, exist_ok=True)
        wrong_1 = fake_dir / "santa_dulce_dos_pobres_01.jpg"
        wrong_2 = fake_dir / "santo_antonio_de_padua_01.jpg"
        right = fake_dir / "santo_antonio_de_sant_anna_galvao_01.jpg"
        wrong_1.write_bytes(b"img1")
        wrong_2.write_bytes(b"img2")

        with (
            patch.object(saints, "SAINTS_IMAGES_DIR", fake_dir),
            patch.object(saints, "fetch_saint_images_from_wikimedia", return_value=[]),
            patch("src.collector.backgrounds.get_thematic_background", return_value=None),
        ):
            imgs = saints.get_saint_images("Santo Antônio de Sant’Anna Galvão (25/10)", count=2, narrator_style="classic")
            self.assertEqual(imgs, [])

            right.write_bytes(b"img3")
            imgs2 = saints.get_saint_images("Santo Antônio de Sant’Anna Galvão (25/10)", count=2, narrator_style="classic")
            self.assertEqual(imgs2, [right])

    def test_voice_matrix_selection_and_google_mapping(self):
        from src.media_gen.tts import select_voice_profile, _map_google_voice

        # 1. Evangelho sempre masculino
        v_gosp, _, _ = select_voice_profile(source="gospel", reference="Lc 12,39-48", text="Evangelho segundo São Lucas")
        self.assertEqual(v_gosp, "pt-BR-AntonioNeural")

        # 2. Salmo sempre masculino
        v_psalm, _, _ = select_voice_profile(source="psalm", reference="Salmos 23:1-3", text="O Senhor é meu pastor")
        self.assertEqual(v_psalm, "pt-BR-AntonioNeural")

        # 3. Santo alternando
        v_st_male, _, _ = select_voice_profile(source="saint", reference="São Francisco de Assis", text="Paz e bem")
        self.assertEqual(v_st_male, "pt-BR-AntonioNeural")

        v_st_fem, _, _ = select_voice_profile(source="saint", reference="Santa Catarina de Alexandria", text="Sabedoria e fé")
        self.assertEqual(v_st_fem, "pt-BR-FranciscaNeural")

        # 4. Orações e Novenas
        v_pray_marian, _, _ = select_voice_profile(source="prayer", reference="Oração a Nossa Senhora Aparecida", text="Rogai por nós")
        self.assertEqual(v_pray_marian, "pt-BR-FranciscaNeural")

        v_pray_gen, _, _ = select_voice_profile(source="prayer", reference="Pai Nosso", text="Santificado seja vosso nome")
        self.assertEqual(v_pray_gen, "pt-BR-AntonioNeural")

        # 5. Mapeamento para Google Cloud TTS
        # Chirp3-HD
        self.assertEqual(_map_google_voice("pt-BR-AntonioNeural", voice_type="chirp3-hd"), "pt-BR-Chirp3-HD-Fenrir")
        self.assertEqual(_map_google_voice("pt-BR-FranciscaNeural", voice_type="chirp3-hd"), "pt-BR-Chirp3-HD-Kore")

        # Neural2
        self.assertEqual(_map_google_voice("pt-BR-AntonioNeural", voice_type="neural2"), "pt-BR-Neural2-B")
        self.assertEqual(_map_google_voice("pt-BR-FranciscaNeural", voice_type="neural2"), "pt-BR-Neural2-A")


if __name__ == "__main__":
    unittest.main()
