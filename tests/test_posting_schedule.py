import unittest

from config.posting_schedule import (
    DAILY_JOBS,
    MORNING,
    MORNING_PART2,
    MIDDAY,
    MERCY_HOUR,
    MERCY_HOUR_DAYS,
    EVENING,
    ANALYTICS,
    WEEKLY_STORY_DAYS,
    is_mercy_hour_day,
)
from src.media_gen.media_policy import media_format, prefers_carousel, supports_carousel


class PostingScheduleTests(unittest.TestCase):
    def test_expected_daily_jobs_are_registered(self):
        expected = ["06:30", "09:30", "12:00", "15:00", "21:30", "23:15"]
        self.assertEqual([time for time, _ in DAILY_JOBS], expected)

    def test_scheduled_times(self):
        self.assertEqual(MORNING, "06:30")
        self.assertEqual(MORNING_PART2, "09:30")
        self.assertEqual(MIDDAY, "12:00")
        self.assertEqual(MERCY_HOUR, "15:00")
        self.assertEqual(EVENING, "21:30")
        self.assertEqual(ANALYTICS, "23:15")

    def test_mercy_hour_days_do_not_overlap_weekly_story_days(self):
        from datetime import date

        self.assertTrue(set(MERCY_HOUR_DAYS).isdisjoint(WEEKLY_STORY_DAYS.keys()))
        # Seg/Qua/Sex -> True
        self.assertTrue(is_mercy_hour_day(date(2026, 11, 23)))
        self.assertTrue(is_mercy_hour_day(date(2026, 11, 25)))
        self.assertTrue(is_mercy_hour_day(date(2026, 11, 27)))
        # Ter/Qui/Sab/Dom -> False
        self.assertFalse(is_mercy_hour_day(date(2026, 11, 24)))
        self.assertFalse(is_mercy_hour_day(date(2026, 11, 26)))
        self.assertFalse(is_mercy_hour_day(date(2026, 11, 28)))
        self.assertFalse(is_mercy_hour_day(date(2026, 11, 29)))

    def test_schedule_has_unique_times(self):
        times = [time for time, _ in DAILY_JOBS]
        self.assertEqual(len(times), len(set(times)))

    def test_content_media_policy_defaults_to_video(self):
        # Por padrão, todos os fluxos normais usam formato de vídeo vertical
        self.assertFalse(prefers_carousel("santo"))
        self.assertFalse(prefers_carousel("gospel"))
        self.assertEqual(media_format("oracao"), "video")
        self.assertEqual(media_format("bible"), "video")
        self.assertEqual(media_format("community"), "video")

    def test_content_media_policy_explicit_carousel(self):
        # Apenas fontes capazes geram carrossel quando explicit_carousel=True
        self.assertTrue(supports_carousel("santo"))
        self.assertTrue(supports_carousel("gospel"))
        self.assertTrue(supports_carousel("oracao"))
        self.assertFalse(supports_carousel("bible"))

        self.assertTrue(prefers_carousel("santo", explicit_carousel=True))
        self.assertTrue(prefers_carousel("gospel", explicit_carousel=True))
        self.assertEqual(media_format("oracao", explicit_carousel=True), "carousel")
        self.assertEqual(media_format("bible", explicit_carousel=True), "video")

    def test_weekly_devotional_schedule_mapping(self):
        from datetime import date
        from config.posting_schedule import resolve_evening_devotion

        # 2026-11-23 foi Segunda-feira (wd=0)
        self.assertEqual(resolve_evening_devotion(date(2026, 11, 23))["key"], "sao_miguel")
        # 2026-11-24 foi Terça-feira (wd=1)
        self.assertEqual(resolve_evening_devotion(date(2026, 11, 24))["key"], "santo_antonio")
        # 2026-11-25 foi Quarta-feira (wd=2)
        self.assertEqual(resolve_evening_devotion(date(2026, 11, 25))["key"], "santo_expedito")
        # 2026-11-26 foi Quinta-feira (wd=3)
        self.assertEqual(resolve_evening_devotion(date(2026, 11, 26))["key"], "sao_bento")
        # 2026-11-27 foi Sexta-feira (wd=4)
        self.assertEqual(resolve_evening_devotion(date(2026, 11, 27))["key"], "santa_rita")
        # 2026-11-28 é Sábado (wd=5)
        self.assertEqual(resolve_evening_devotion(date(2026, 11, 28))["key"], "nossa_senhora")
        # 2026-11-29 é Domingo (wd=6)
        self.assertEqual(resolve_evening_devotion(date(2026, 11, 29))["key"], "salmo_paz")

    def test_collect_devotional_evening_prayer_returns_valid_item(self):
        from datetime import date
        from unittest.mock import MagicMock
        from src.collector.local_quotes import collect_devotional_evening_prayer

        mock_db = MagicMock()
        mock_db.verse_reference_exists.return_value = False
        mock_db.verse_exists.return_value = False
        mock_db.insert_verse.return_value = 999

        # Testa coleta para uma quarta-feira (Santo Expedito)
        res = collect_devotional_evening_prayer(mock_db, target_date=date(2026, 11, 25))
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["devotion_key"], "santo_expedito")
        self.assertIn("Expedito", res[0]["reference"])

    def test_collect_mercy_hour_prayer_returns_valid_item(self):
        from unittest.mock import MagicMock
        from src.collector.local_quotes import collect_mercy_hour_prayer

        mock_db = MagicMock()
        mock_db.conn.execute.return_value.fetchone.return_value = None
        mock_db.verse_exists.return_value = False
        mock_db.insert_verse.return_value = 777

        res = collect_mercy_hour_prayer(mock_db)
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["devotion_key"], "divina_misericordia")
        self.assertIn("Misericórdia", res[0]["reference"])


if __name__ == "__main__":
    unittest.main()
