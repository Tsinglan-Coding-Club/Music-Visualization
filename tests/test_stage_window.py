"""舞台窗口参数、坐标、设置页与 Retina 截图；用替身避免打开设备。"""

from pathlib import Path
from contextlib import redirect_stderr
import io
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import arcade
import beatgame

from rhythm_game.window import RhythmWindow


class StageWindowTests(unittest.TestCase):
    def make_window(self, config_width=1280, **options):
        app = SimpleNamespace(config=SimpleNamespace(width=config_width, height=800), close=Mock(),
                              reload=Mock(return_value=True), auto_input=False,
                              desired_playing=True, paused=False,
                              session=SimpleNamespace(entry_time=1), start=Mock(),
                              toggle_pause=Mock(), reset_round=Mock())
        self.stage_class = self.enterContext(patch("rhythm_game.window.Stage32x10"))
        self.base_init = self.enterContext(patch.object(arcade.Window, "__init__", return_value=None))
        self.enterContext(patch.object(arcade.Window, "get_size", return_value=(1280, 400)))
        self.enterContext(patch.object(arcade.Window, "close"))
        self.enterContext(patch("rhythm_game.window.arcade.Camera2D"))
        self.launcher_class = self.enterContext(patch("rhythm_game.window.LauncherStage"))
        window = RhythmWindow(app, **options)
        self.addCleanup(window.close)
        return window

    def test_default_preserves_config_and_launcher(self):
        window = self.make_window()
        self.assertEqual(self.base_init.call_args.args[:2], (1280, 800))
        self.launcher_class.assert_called_once_with(window)
        self.stage_class.assert_not_called()
        self.assertEqual(window._design_width, 1280)
        self.assertEqual(window._settings_button, (1128, 28, 104, 40))

    def test_stage_preview_and_buttons(self):
        window = self.make_window(stage=True)
        self.assertEqual(self.base_init.call_args.args[:2], (1280, 400))
        self.stage_class.assert_called_once_with(window)
        self.launcher_class.assert_not_called()
        self.assertEqual(window._settings_button, (2296, 42, 176, 54))
        self.assertEqual([button[0] for button in window._game_buttons()],
                         [(80, 688, 144, 58), (240, 688, 144, 58), (400, 688, 144, 58)])
        self.assertEqual(window._point(2560, 800), (1280, 0))

    def test_stage_preview_reuses_config_width(self):
        self.make_window(config_width=1920, stage=True)
        self.assertEqual(self.base_init.call_args.args[:2], (1920, 600))

    def test_cli_rejects_screen_without_fullscreen_and_negative_index(self):
        for args in (["--screen", "0"], ["--fullscreen", "--screen", "-1"],
                     ["--fullscreen", "--screen", "1.5"]):
            with self.subTest(args=args), patch.object(sys, "argv", ["beatgame.py", *args]), \
                 redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    beatgame.main()
                self.assertEqual(raised.exception.code, 2)

    def test_stage_letterbox_and_mouse(self):
        window = self.make_window(stage=True)
        window.on_resize(1920, 1080)
        self.assertEqual(window._scale, .75)
        self.assertEqual((window._offset_x, window._offset_y), (0, 240))
        self.assertEqual(window._camera.scissor.lbwh_int, (0, 240, 1920, 600))
        x, y = window._point(152, 717)
        window.on_mouse_press(x, y, arcade.MOUSE_BUTTON_LEFT, 0)
        window.controller.start.assert_called_once()
        window.on_mouse_press(10, 10, arcade.MOUSE_BUTTON_LEFT, 0)
        window.controller.start.assert_called_once()
        window.open_settings = Mock()
        window.on_mouse_press(*window._point(2384, 69), arcade.MOUSE_BUTTON_LEFT, 0)
        window.open_settings.assert_called_once()

    def test_f1_settings_resize_return_and_mouse(self):
        window = self.make_window(stage=True)
        page = Mock()
        with patch("rhythm_game.window.SettingsPage", return_value=page):
            window.on_key_press(arcade.key.F1, 0)
        self.assertIs(window._settings, page)
        self.assertEqual(window._design_width, 1280)
        self.assertEqual(window._scale, .5)
        self.assertEqual(window._offset_x, 320)
        window.on_resize(2560, 800)
        self.assertEqual(window._scale, 1)
        self.assertEqual(window._offset_x, 640)
        window.on_mouse_press(*window._point(100, 200), arcade.MOUSE_BUTTON_LEFT, 0)
        page.mouse_press.assert_called_once_with(100, 200)
        window.on_mouse_press(0, 400, arcade.MOUSE_BUTTON_LEFT, 0)
        page.mouse_press.assert_called_once()
        page.leave.return_value = False
        window.close_settings()
        self.assertIs(window._settings, page)
        page.leave.return_value = True
        window.close_settings(saved=True)
        self.assertIsNone(window._settings)
        self.assertEqual(window._design_width, 2560)
        self.assertEqual(window._offset_x, 0)

    def test_fullscreen_selects_screen_without_forcing_mode(self):
        screens = [object(), object()]
        with patch("rhythm_game.window.arcade.get_screens", return_value=screens):
            self.make_window(stage=True, fullscreen=True, screen=1)
        self.assertTrue(self.base_init.call_args.kwargs["fullscreen"])
        self.assertIs(self.base_init.call_args.kwargs["screen"], screens[1])
        self.assertNotIn("mode", self.base_init.call_args.kwargs)

    def test_invalid_screen_rejected_before_window_creation(self):
        for options in ({"screen": 0}, {"fullscreen": True, "screen": -1},
                        {"fullscreen": True, "screen": 2}):
            with self.subTest(options=options), \
                 patch("rhythm_game.window.arcade.get_screens", return_value=[object()]):
                with self.assertRaises(ValueError):
                    self.make_window(**options)
                self.base_init.assert_not_called()

    def test_retina_screenshot_reads_full_framebuffer(self):
        window = self.make_window(stage=True)
        app = window.controller
        app.update = Mock(return_value=[])
        app.log = Mock()
        window._demo_seconds = 1
        window._started_at = 0
        window._next_flush = float("inf")
        window._screenshot = Path("/tmp/stage-window-test.png")
        framebuffer = Mock()
        window._ctx = SimpleNamespace(screen=framebuffer)
        with patch.object(window, "switch_to"), patch.object(window, "on_draw"), \
             patch.object(window, "get_framebuffer_size", return_value=(2560, 800)), \
             patch("rhythm_game.window.perf_counter", return_value=2), \
             patch("pathlib.Path.mkdir"), patch("PIL.Image.frombytes") as frombytes, \
             patch("PIL.ImageOps.flip") as flip:
            window.on_update(.01)
        framebuffer.read.assert_called_once_with(viewport=(0, 0, 2560, 800), components=3)
        frombytes.assert_called_once_with("RGB", (2560, 800), framebuffer.read.return_value)
        flip.return_value.save.assert_called_once_with(window._screenshot)
        app.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
