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

from rhythm_game.settings import SettingsPage
from rhythm_game.window import RhythmWindow


class StageWindowTests(unittest.TestCase):
    def make_window(self, config_width=1280, config_height=800,
                    screen_size=(1920, 1080), **options):
        app = SimpleNamespace(config=SimpleNamespace(width=config_width, height=config_height), close=Mock(),
                              reload=Mock(return_value=True), auto_input=False,
                              desired_playing=True, paused=False,
                              session=SimpleNamespace(entry_time=1), start=Mock(),
                              toggle_pause=Mock(), reset_round=Mock())
        self.stage_class = self.enterContext(patch("rhythm_game.window.Stage32x10"))

        def initialize(width, height, *args, **kwargs):
            self.window_size = screen_size if kwargs.get("fullscreen") else (width, height)

        self.base_init = self.enterContext(patch.object(
            arcade.Window, "__init__", side_effect=initialize))
        self.enterContext(patch.object(
            arcade.Window, "get_size", side_effect=lambda: self.window_size))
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
        window = self.make_window(stage=True, stage_output="native")
        self.assertEqual(self.base_init.call_args.args[:2], (1280, 400))
        self.stage_class.assert_called_once_with(window)
        self.launcher_class.assert_not_called()
        self.assertEqual(window._settings_button, (2296, 42, 176, 54))
        self.assertEqual([button[0] for button in window._game_buttons()],
                         [(80, 688, 144, 58), (240, 688, 144, 58), (400, 688, 144, 58)])
        self.assertEqual(window._point(2560, 800), (1280, 0))

    def test_stage_preview_reuses_config_width(self):
        self.make_window(config_width=1920, stage=True, stage_output="native")
        self.assertEqual(self.base_init.call_args.args[:2], (1920, 600))

    def device_point(self, window, x, y):
        """把绘图投影坐标映射到鼠标使用的窗口坐标，避免混用两者。"""
        px, py = window._point(x, y)
        projection = window._camera.projection
        viewport = window._camera.viewport
        return (viewport.left + (px - projection.left) / projection.width * viewport.width,
                viewport.bottom + (py - projection.bottom) / projection.height * viewport.height)

    def assert_pair_almost_equal(self, actual, expected):
        for value, target in zip(actual, expected, strict=True):
            self.assertAlmostEqual(value, target)

    def assert_projector_layout(self, window, width, height):
        self.assertEqual(window._camera.viewport.lbwh_int, (0, 0, width, height))
        self.assertAlmostEqual(window._camera.projection.width, height * 3.2)
        self.assertAlmostEqual(window._camera.projection.height, height)
        self.assert_pair_almost_equal(window._point(2560, 0), (height * 3.2, height))
        self.assert_pair_almost_equal(self.device_point(window, 0, 800), (0, 0))
        self.assert_pair_almost_equal(self.device_point(window, 2560, 0), (width, height))
        self.assertEqual(window._camera.scissor.lbwh_int, (0, 0, width, height))

    def test_projector_default_uses_config_dimensions(self):
        for size in ((1920, 1080), (1920, 1200), (2560, 800)):
            with self.subTest(size=size):
                window = self.make_window(config_width=size[0], config_height=size[1], stage=True)
                self.assertEqual(self.base_init.call_args.args[:2], size)
                self.assert_projector_layout(window, *size)

    def test_projector_resize_fills_both_axes_and_buttons_use_device_coordinates(self):
        window = self.make_window(stage=True, stage_output="projector")
        for width, height in ((1920, 1080), (1920, 1200), (2560, 800), (1280, 720)):
            with self.subTest(size=(width, height)):
                self.window_size = (width, height)
                window.on_resize(width, height)
                self.assert_projector_layout(window, width, height)
                window.controller.start.reset_mock()
                # 独立按源窗口百分比给出鼠标位置，不能直接把 _point 当鼠标坐标。
                window.on_mouse_press(width * 152 / 2560, height * 83 / 800,
                                      arcade.MOUSE_BUTTON_LEFT, 0)
                window.controller.start.assert_called_once_with()
                with patch.object(window, "open_settings") as open_settings:
                    window.on_mouse_press(width * 2384 / 2560, height * 731 / 800,
                                          arcade.MOUSE_BUTTON_LEFT, 0)
                open_settings.assert_called_once_with()

    def test_projector_settings_margins_clicks_resize_and_escape_return(self):
        window = self.make_window(stage=True)
        page = Mock()
        page.key_press.side_effect = lambda *args: SettingsPage.key_press(page, *args)
        page.window = window
        page.choosing_music = False
        page.focus = None
        page.calibrating = False
        page.leave.return_value = True
        with patch("rhythm_game.window.SettingsPage", return_value=page):
            window.on_key_press(arcade.key.F1, 0)
        window.on_key_release(arcade.key.F1, 0)
        self.assertIs(window._settings, page)
        for width, height in ((1920, 1080), (1920, 1200), (2560, 800)):
            with self.subTest(size=(width, height)):
                self.window_size = (width, height)
                window.on_resize(width, height)
                self.assertEqual(window._camera.viewport.lbwh_int, (0, 0, width, height))
                self.assertAlmostEqual(window._camera.projection.width, height * 3.2)
                self.assert_pair_almost_equal(self.device_point(window, 0, 800), (width / 4, 0))
                self.assert_pair_almost_equal(self.device_point(window, 1280, 0),
                                              (width * 3 / 4, height))
                self.assertEqual(window._camera.scissor.lbwh_int,
                                 (width // 4, 0, width // 2, height))
                page.mouse_press.reset_mock()
                window.on_mouse_press(width / 4 + width * 100 / 2560, height * 600 / 800,
                                      arcade.MOUSE_BUTTON_LEFT, 0)
                self.assertEqual(page.mouse_press.call_count, 1)
                self.assert_pair_almost_equal(page.mouse_press.call_args.args, (100, 200))
                for x in (width / 8, width * 7 / 8):
                    window.on_mouse_press(x, height / 2, arcade.MOUSE_BUTTON_LEFT, 0)
                self.assertEqual(page.mouse_press.call_count, 1)
        window.on_key_press(arcade.key.ESCAPE, 0)
        self.assertIsNone(window._settings)
        page.leave.assert_called_once()
        self.assert_projector_layout(window, *self.window_size)

    def test_projector_fullscreen_uses_actual_screen_dimensions(self):
        for size in ((1920, 1080), (1920, 1200), (2560, 800)):
            with self.subTest(size=size), patch("rhythm_game.window.arcade.get_screens",
                                                return_value=[object(), object()]):
                window = self.make_window(config_width=1280, config_height=720, stage=True,
                                          fullscreen=True, screen=1, screen_size=size)
                self.assertTrue(self.base_init.call_args.kwargs["fullscreen"])
                self.assertNotIn("mode", self.base_init.call_args.kwargs)
                self.assert_projector_layout(window, *size)

    def test_cli_stage_output_requires_stage_and_valid_choice(self):
        for args in (["--stage-output", "projector"], ["--stage-output", "native"],
                     ["--stage", "--stage-output", "stretch"]):
            with self.subTest(args=args), patch.object(sys, "argv", ["beatgame.py", *args]), \
                 redirect_stderr(io.StringIO()), patch("rhythm_game.app.RhythmApp") as app:
                with self.assertRaises(SystemExit) as raised:
                    beatgame.main()
                self.assertEqual(raised.exception.code, 2)
                app.assert_not_called()

    def test_cli_forwards_default_and_explicit_stage_output(self):
        for output in (None, "projector", "native"):
            args = ["beatgame.py", "--stage"]
            if output is not None:
                args.extend(["--stage-output", output])
            with self.subTest(output=output), patch.object(sys, "argv", args), \
                 patch("rhythm_game.app.RhythmApp") as app, \
                 patch("rhythm_game.window.RhythmWindow") as window_class, \
                 patch("builtins.print"):
                window_class.return_value.run.return_value = dict(
                    hits=0, misses=0, mistakes=0, failed=False, underruns=0, log="test")
                app.return_value.engine.latency_summary.return_value = {"count": 0}
                self.assertEqual(beatgame.main(), 0)
                self.assertTrue(window_class.call_args.kwargs["stage"])
                forwarded = window_class.call_args.kwargs.get("stage_output")
                if output is None:
                    # None 可交给窗口选择默认值；默认投屏行为由窗口测试验证。
                    self.assertIn(forwarded, (None, "projector"))
                else:
                    self.assertEqual(forwarded, output)

    def test_cli_rejects_screen_without_fullscreen_and_negative_index(self):
        for args in (["--screen", "0"], ["--fullscreen", "--screen", "-1"],
                     ["--fullscreen", "--screen", "1.5"]):
            with self.subTest(args=args), patch.object(sys, "argv", ["beatgame.py", *args]), \
                 redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    beatgame.main()
                self.assertEqual(raised.exception.code, 2)

    def test_stage_letterbox_and_mouse(self):
        window = self.make_window(stage=True, stage_output="native")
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
        window = self.make_window(stage=True, stage_output="native")
        page = Mock()
        with patch("rhythm_game.window.SettingsPage", return_value=page):
            window.on_key_press(arcade.key.F1, 0)
        self.assertIs(window._settings, page)
        self.assertEqual(window._design_width, 1280)
        self.assertEqual(window._scale, .5)
        self.assertEqual(window._offset_x, 320)
        self.window_size = (2560, 800)
        window.on_resize(*self.window_size)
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
