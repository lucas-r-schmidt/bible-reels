from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from PIL import Image, ImageDraw

from src.media_gen import avatar_builder, image_builder, scene_animator, video_builder


class SceneAnimationTests(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _make_sample_image(self, name: str, bg_color: tuple[int, int, int], fg_color: tuple[int, int, int]) -> Path:
        p = self.tmp_dir / name
        im = Image.new("RGB", (480, 832), bg_color)
        draw = ImageDraw.Draw(im)
        draw.ellipse([140, 180, 340, 440], fill=fg_color)
        draw.rectangle([120, 420, 360, 832], fill=fg_color)
        im.save(p, format="PNG")
        return p

    def test_particles_overlay_generation_and_cache(self):
        vfx1 = scene_animator.get_or_create_particles_overlay(
            vfx_dir=self.tmp_dir / "vfx", width=360, height=640, duration_sec=2, fps=12
        )
        self.assertIsNotNone(vfx1)
        self.assertTrue(vfx1.is_file())
        self.assertGreater(vfx1.stat().st_size, 15000)
        mtime1 = vfx1.stat().st_mtime_ns

        vfx2 = scene_animator.get_or_create_particles_overlay(
            vfx_dir=self.tmp_dir / "vfx", width=360, height=640, duration_sec=2, fps=12
        )
        self.assertEqual(vfx1, vfx2)
        self.assertEqual(vfx2.stat().st_mtime_ns, mtime1)

    def test_integrated_avatar_cutout_and_first_person_suppression(self):
        with patch.object(avatar_builder, "AVATAR_CACHE_DIR", self.tmp_dir / "av_cache"):
            fp_tl = avatar_builder.prepare_avatar_overlay_timeline(
                content_type="saint",
                reference="Cristo Rei do Universo (22/11)",
                narrator_style="first_person",
                tts_audio=None,
                dur=10.0,
                work_dir=self.tmp_dir / "work_fp",
                allow_network=False,
                presentation_mode="integrated",
            )
            self.assertIsNone(fp_tl)

            mascot_tl = avatar_builder.prepare_avatar_overlay_timeline(
                content_type="saint",
                reference="Cristo Rei do Universo (22/11)",
                narrator_style="mascot",
                tts_audio=None,
                dur=6.0,
                work_dir=self.tmp_dir / "work_m",
                allow_network=False,
                presentation_mode="integrated",
            )
            self.assertIsNotNone(mascot_tl)
            self.assertTrue(mascot_tl.is_file())

            # Confirma recorte RGBA (canto superior transparente, centro opaco)
            sprite_dir = self.tmp_dir / "work_m" / "sprites_int_mascot_friar_lucas_cutout"
            idle_path = sprite_dir / "idle.png"
            self.assertTrue(idle_path.is_file())
            with Image.open(idle_path) as im:
                self.assertEqual(im.mode, "RGBA")
                self.assertEqual(im.size, (260, 300))
                self.assertLess(im.getpixel((2, 2))[3], 15)
                self.assertGreater(im.getpixel((130, 150))[3], 200)

    def test_generate_hud_overlays_transparent_rgba(self):
        intro_p, footer_p = image_builder.generate_hud_overlays(
            post_id=214,
            reference="Cristo Rei do Universo",
            badge_text="SANTO DO DIA",
            hook_title="Descubra o Reino que transforma",
            output_dir=self.tmp_dir / "hud",
        )
        self.assertTrue(intro_p.is_file())
        self.assertTrue(footer_p.is_file())
        with Image.open(intro_p) as im_in, Image.open(footer_p) as im_ft:
            self.assertEqual(im_in.mode, "RGBA")
            self.assertEqual(im_in.size, (1080, 1920))
            self.assertEqual(im_ft.mode, "RGBA")
            self.assertEqual(im_ft.size, (1080, 1920))
            # Centro óptico (Y=960) permanece totalmente transparente nos dois HUDs
            self.assertEqual(im_in.getpixel((540, 960))[3], 0)
            self.assertEqual(im_ft.getpixel((540, 960))[3], 0)

    def test_hf_i2v_quota_fallback_stops_immediately(self):
        imgs = [self._make_sample_image(f"sc_{i}.png", (15, 25, 45), (210, 170, 90)) for i in range(4)]

        fake_resp = MagicMock()
        fake_resp.status_code = 429
        fake_resp.text = "You have exceeded your ZeroGPU quota."

        with patch.object(scene_animator.requests, "post", return_value=fake_resp) as mock_post:
            assets = scene_animator.prepare_animated_scene_assets(
                imgs,
                prompt_hint="Cristo Rei",
                enable_ai_i2v=True,
                max_ai_clips=3,
                allow_network=True,
                cache_dir=self.tmp_dir / "i2v_cache",
            )
            # Deve abortar na primeira resposta de cota esgotada sem tentar os próximos clipes
            self.assertEqual(mock_post.call_count, 1)
            self.assertEqual(len(assets), 4)
            self.assertTrue(all(a["type"] == "image" for a in assets))
            self.assertEqual(assets[0]["motion"], "zoom_in")
            self.assertEqual(assets[1]["motion"], "pan_left")
            self.assertEqual(assets[2]["motion"], "zoom_out")
            self.assertEqual(assets[3]["motion"], "pan_right")

    def test_ffmpeg_animated_scene_end_to_end(self):
        img1 = self._make_sample_image("s1.png", (20, 26, 48), (235, 195, 110))
        img2 = self._make_sample_image("s2.png", (38, 24, 32), (220, 165, 95))

        # Cria clipe MP4 sintético de 2s para validar o caminho híbrido (video + image + xfade + VFX + HUD)
        ai_clip = self.tmp_dir / "fake_ai_clip.mp4"
        subprocess.run(
            [
                "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=0x1e2840:s=480x832:d=2:r=24",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", str(ai_clip),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        vfx_loop = scene_animator.get_or_create_particles_overlay(
            vfx_dir=self.tmp_dir / "vfx", width=360, height=640, duration_sec=2, fps=24
        )
        intro_p, footer_p = image_builder.generate_hud_overlays(
            post_id=999,
            reference="Cristo Rei do Universo",
            badge_text="SANTO DO DIA",
            hook_title="Teste animado",
            output_dir=self.tmp_dir / "hud",
        )
        out_mp4 = self.tmp_dir / "animated_out.mp4"

        ok = video_builder._build_animated_scene_video_ffmpeg(
            scene_assets=[
                {"type": "video", "path": ai_clip, "motion": "zoom_in"},
                {"type": "image", "path": img1, "motion": "pan_left"},
                {"type": "image", "path": img2, "motion": "tilt_up"},
            ],
            out_file=out_mp4,
            dur=6,
            tts_audio=None,
            bg_music=None,
            subtitles_file=None,
            avatar_timeline=None,
            presentation_mode="integrated",
            particles_overlay=vfx_loop,
            hud_intro=intro_p,
            hud_footer=footer_p,
        )
        self.assertTrue(ok)
        self.assertTrue(out_mp4.is_file())
        self.assertGreater(out_mp4.stat().st_size, 15000)
        dur = video_builder._get_media_duration(out_mp4)
        self.assertGreaterEqual(dur, 5.5)
        self.assertLessEqual(dur, 6.5)


if __name__ == "__main__":
    unittest.main()
