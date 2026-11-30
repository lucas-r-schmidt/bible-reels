import base64
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from src.media_gen import tts


class GoogleCloudTTSTests(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_voice_and_rate_pitch_mapping(self):
        self.assertEqual(tts._map_google_voice("pt-BR-AntonioNeural", "neural2"), "pt-BR-Neural2-B")
        self.assertEqual(tts._map_google_voice("pt-BR-FranciscaNeural", "neural2"), "pt-BR-Neural2-A")
        self.assertEqual(tts._map_google_voice("pt-BR-AntonioNeural", "wavenet"), "pt-BR-Wavenet-B")
        self.assertEqual(tts._map_google_voice("pt-BR-FranciscaNeural", "wavenet"), "pt-BR-Wavenet-A")
        self.assertAlmostEqual(tts._parse_google_speaking_rate("-5%"), 0.95)
        self.assertAlmostEqual(tts._parse_google_pitch("-2Hz"), -1.0)
        # Modo mascot (Frei Lucas) sempre mantém voz masculina mesmo em temas marianos/santas
        v_mascot, _, _ = tts.select_voice_profile("novena", "Nossa Senhora Aparecida", "Ó Mãe", narrator_style="mascot")
        self.assertEqual(v_mascot, "pt-BR-AntonioNeural")
        self.assertEqual(tts._map_google_voice(v_mascot, "neural2"), "pt-BR-Neural2-B")
        # Evita falso positivo em palavras como 'declara' ou 'samaria'
        v_gospel, _, _ = tts.select_voice_profile("gospel", "Evangelho (Lc 12,54-59)", "Jesus declara claramente", narrator_style="classic")
        self.assertEqual(v_gospel, "pt-BR-AntonioNeural")

    def test_ssml_marks_and_timepoints_synthesis(self):
        ssml, sents = tts._build_google_ssml_with_marks("Paz e bem. O Senhor te abençoe!")
        self.assertEqual(len(sents), 2)
        self.assertIn('<mark name="s0"/>', ssml)
        self.assertIn('<mark name="s1"/>', ssml)

        fake_mp3 = b"ID3" + (b"\x00" * 1024)
        fake_resp = MagicMock(status_code=200)
        fake_resp.json.return_value = {
            "audioContent": base64.b64encode(fake_mp3).decode("ascii"),
            "timepoints": [
                {"markName": "s0", "timeSeconds": 0.05},
                {"markName": "s1", "timeSeconds": 1.25},
            ],
        }
        out_mp3 = self.tmp_dir / "google_out.mp3"
        with (
            patch.object(tts.requests, "post", return_value=fake_resp),
            patch.object(tts, "_get_audio_duration_seconds", return_value=3.0),
        ):
            ok, res_sents = tts._generate_google_tts(
                "Paz e bem. O Senhor te abençoe!",
                out_mp3,
                voice="pt-BR-AntonioNeural",
                rate="-5%",
                pitch="-2Hz",
                api_key="fake-key",
            )
            self.assertTrue(ok)
            self.assertTrue(out_mp3.is_file())
            self.assertEqual(len(res_sents), 2)
            self.assertAlmostEqual(res_sents[0][0], 0.05)
            self.assertAlmostEqual(res_sents[0][1], 1.20)
            self.assertAlmostEqual(res_sents[1][0], 1.25)
            self.assertAlmostEqual(res_sents[1][1], 1.75)

    def test_google_tts_403_returns_false_cleanly(self):
        fake_resp = MagicMock(status_code=403, text="API_KEY_SERVICE_BLOCKED")
        out_mp3 = self.tmp_dir / "blocked.mp3"
        with patch.object(tts.requests, "post", return_value=fake_resp):
            ok, sents = tts._generate_google_tts("Paz e bem.", out_mp3, "pt-BR-AntonioNeural", api_key="fake-key")
            self.assertFalse(ok)
            self.assertEqual(sents, [])
            self.assertFalse(out_mp3.exists())


if __name__ == "__main__":
    unittest.main()
