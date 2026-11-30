import unittest

from src.media_gen.carousel_builder import build_saint_narration_text
from src.media_gen.duration_policy import (
    GOSPEL_WORDS_PER_SECOND,
    gospel_body_word_budget,
)
from src.media_gen.tts import (
    build_gospel_narration_text,
    build_prayer_narration_text,
    split_gospel_text,
)
from src.processor.ai_formatter import _sanitize_hook_title
from src.publisher.buffer_api import _format_instagram_caption

REF = "Evangelho (Lc 12,39-48) - 09/11"


def _make_text(words: int) -> str:
    sentence = "Jesus disse aos discípulos que vigiassem com o coração atento e fiel ao Senhor."
    n = len(sentence.split())
    reps = max(1, words // n)
    return " ".join([sentence] * reps)


class GospelBudgetTests(unittest.TestCase):
    def test_budget_without_reflection_fits_target(self):
        budget = gospel_body_word_budget(with_reflection=False)
        self.assertGreater(budget, gospel_body_word_budget(with_reflection=True))
        self.assertLessEqual(budget / GOSPEL_WORDS_PER_SECOND + 26, 170)


class SplitGospelTests(unittest.TestCase):
    def test_short_text_is_single_part(self):
        text = _make_text(120) + "\n\n— Lc 12,39-48"
        parts = split_gospel_text(text)
        self.assertEqual(len(parts), 1)
        self.assertNotIn("— Lc", parts[0])

    def test_long_text_splits_in_two_at_sentence_boundary(self):
        body = _make_text(600)
        parts = split_gospel_text(body + "\n\n— Jo 6,1-15")
        self.assertEqual(len(parts), 2)
        self.assertEqual(" ".join(parts), body)
        for part in parts:
            self.assertTrue(part.endswith("."))
        budget = gospel_body_word_budget(with_reflection=False)
        for part in parts:
            self.assertLessEqual(len(part.split()), budget)

    def test_parts_are_balanced(self):
        parts = split_gospel_text(_make_text(600))
        sizes = [len(p.split()) for p in parts]
        self.assertLess(abs(sizes[0] - sizes[1]), 40)


class GospelNarrationTests(unittest.TestCase):
    def test_integral_short_reads_full_text_with_reflection(self):
        text = _make_text(150) + "\n\n— Lc 12,39-48"
        narration = build_gospel_narration_text(
            REF, text, homily_reflection="Vigie hoje.", concise=False
        )
        self.assertIn("Vigie hoje.", narration)
        self.assertNotIn("Reflexão de hoje:", narration)
        self.assertIn("Palavra da Salvação", narration)
        self.assertEqual(narration.count("Jesus disse aos discípulos"), 150 // 14)

    def test_integral_omits_reflection_when_no_time(self):
        budget_r = gospel_body_word_budget(with_reflection=True)
        text = _make_text(budget_r + 40)
        narration = build_gospel_narration_text(
            REF, text, homily_reflection="Vigie hoje.", concise=False
        )
        self.assertNotIn("Vigie hoje.", narration)
        self.assertIn("Palavra da Salvação", narration)

    def test_gospel_opens_with_hook_and_short_header(self):
        text = _make_text(100) + "\n\n— Lc 12,39-48"
        narration = build_gospel_narration_text(
            REF, text, hook_title="Seu coração pesa?", concise=False
        )
        self.assertTrue(narration.startswith("Seu coração pesa?"))
        self.assertIn("Evangelho segundo São Lucas, capítulo 12.", narration)
        self.assertNotIn("Proclamação do Evangelho", narration)

    def test_part_one_points_to_part_two(self):
        parts = split_gospel_text(_make_text(600))
        narration = build_gospel_narration_text(
            REF, _make_text(600), homily_reflection="Vigie hoje.", concise=False,
            part=1, total_parts=2, part_text=parts[0],
        )
        self.assertIn("continua na parte 2", narration)
        self.assertIn("Siga", narration)
        self.assertNotIn("Palavra da Salvação", narration)
        self.assertNotIn("Reflexão de hoje", narration)

    def test_part_two_closes_liturgically(self):
        parts = split_gospel_text(_make_text(600))
        narration = build_gospel_narration_text(
            REF, _make_text(600), homily_reflection="", concise=False,
            part=2, total_parts=2, part_text=parts[1],
        )
        self.assertTrue(narration.startswith("Evangelho do Dia, parte 2."))
        self.assertIn("Palavra da Salvação", narration)
        self.assertIn("compartilhe a Palavra de Deus", narration)

    def test_oversized_text_is_trimmed_at_sentence(self):
        text = _make_text(2000)
        narration = build_gospel_narration_text(REF, text, concise=False)
        self.assertIn("O texto completo está na legenda.", narration)
        words = len(narration.split())
        self.assertLess(words, gospel_body_word_budget(with_reflection=False) + 80)

    def test_concise_mode_still_short(self):
        narration = build_gospel_narration_text(REF, _make_text(300), concise=True)
        self.assertLess(len(narration.split()), 120)


class OptimizationTests(unittest.TestCase):
    def test_prayer_strips_cnbb_codes_and_reaches_60s_budget(self):
        narration = build_prayer_narration_text(
            "Salmo (Sl 150,1-2.3-4.5-6 (R. Ap 4,8b)) - 18/11",
            "Louvai o Senhor no seu santuário.",
            hook_title="Pare um instante e blinde sua casa",
        )
        self.assertIn("Rezemos juntos o Salmo 150.", narration)
        self.assertNotIn("Apocalipse", narration)
        self.assertGreaterEqual(len(narration.split()), 80)

    def test_saint_narration_opens_with_hook_and_stays_concise(self):
        long_story = " ".join(["Santa Isabel serviu os pobres com amor e humildade cristã."] * 20)
        narration = build_saint_narration_text(
            "Santa Isabel da Hungria (17/11)",
            "Citação original",
            long_story,
            "Senhor, dai-nos caridade.",
            hook_title="Ela largou a coroa pelos pobres",
        )
        self.assertTrue(narration.startswith("Ela largou a coroa pelos pobres."))
        self.assertIn("Hoje celebramos Santa Isabel da Hungria.", narration)
        self.assertLess(len(narration.split()), 165)

    def test_hook_sanitizer_blocks_cliches_and_durations(self):
        fb = "O QUE JESUS DIZ HOJE VAI ACALMAR SEU CORAÇÃO"
        self.assertEqual(_sanitize_hook_title("Proteja seu lar em 30 segundos", fb), fb)
        self.assertEqual(_sanitize_hook_title("Antes de seguir, ouça Jesus agora", fb), fb)
        self.assertEqual(_sanitize_hook_title("Seu coração pesa hoje?", fb), "Seu coração pesa hoje?")

    def test_instagram_caption_limits_hashtags_and_adds_save_cta(self):
        full_caption = (
            "📖 Evangelho do Dia — Lc 21,1-4\n\n"
            "Jesus olhou e viu os ricos depositando suas ofertas.\n\n"
            "🙏 Reflexão: O pouco entregue com amor vale muito para Deus.\n\n"
            "#evangelhododia #fe #jesus #biblia #oracao #catolicismo #reelsbrasil #igreja\n\n"
            "🤖 Conteúdo gerado com auxílio de IA. #IA"
        )
        ig = _format_instagram_caption(full_caption)
        self.assertIn("Salve este Reel", ig)
        self.assertIn("auxílio de IA", ig)
        tags_non_ai = [t for t in ig.split() if t.startswith("#") and t.lower() != "#ia"]
        self.assertLessEqual(len(tags_non_ai), 5)

    def test_normalize_pronunciation_and_accents_fixes_parabola_and_biblical_terms(self):
        from src.media_gen.tts import normalize_pronunciation_and_accents, clean_text_for_speech

        raw = "A Parabola do semeador e o discipulo em jerusalem recebem a benção e o espirito santo no cap. 3, v. 14."
        fixed = clean_text_for_speech(raw)

        # Valida acentuação de proparoxítona crucial (parábola)
        self.assertIn("Parábola", fixed)
        self.assertIn("discípulo", fixed)
        self.assertIn("Jerusalém", fixed)
        self.assertIn("bênção", fixed)
        self.assertIn("espírito", fixed)
        self.assertIn("capítulo 3", fixed)
        self.assertIn("versículo 14", fixed)

        # Valida preservação de caixa alta
        self.assertEqual(normalize_pronunciation_and_accents("PARABOLA"), "PARÁBOLA")
        self.assertEqual(normalize_pronunciation_and_accents("parabola"), "parábola")


if __name__ == "__main__":
    unittest.main()
