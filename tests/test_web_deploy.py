"""网页构建脚本、Canvas2D Arcade 适配层与 Web Audio 引擎单元测试。"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
import tempfile
import tomllib
import unittest
import zipfile

from tools.build_web import build_web
from web.runtime import bootstrap, web_arcade, web_audio


class _MockCanvasBridge:
    def __init__(self):
        self.calls = []
        self.images = {
            "assets/hotpot/knife.png": {"image": "IMG_KNIFE", "width": 320, "height": 180},
        }

    def clear(self, r, g, b, a, width, height):
        self.calls.append(("clear", r, g, b, a, width, height))

    def use_camera(self, vx, vy, vw, vh, p_left, p_right, p_bottom, p_top, scissor, win_w, win_h):
        self.calls.append(("use_camera", vx, vy, vw, vh, p_left, p_right, p_bottom, p_top, scissor, win_w, win_h))

    def draw_line(self, x1, y1, x2, y2, r, g, b, a, width):
        self.calls.append(("draw_line", x1, y1, x2, y2, r, g, b, a, width))

    def draw_circle(self, cx, cy, rx, ry, r, g, b, a, filled, border_width):
        self.calls.append(("draw_circle", cx, cy, rx, ry, filled, border_width))

    def draw_ellipse(self, cx, cy, rx, ry, tilt_rad, r, g, b, a, filled, border_width):
        self.calls.append(("draw_ellipse", cx, cy, rx, ry, tilt_rad, filled, border_width))

    def draw_arc_filled(self, cx, cy, rx, ry, tilt_rad, start_rad, end_rad, r, g, b, a):
        self.calls.append(("draw_arc_filled", cx, cy, rx, ry, tilt_rad, start_rad, end_rad))

    def draw_rect_filled(self, cx, cy, w, h, tilt_rad, r, g, b, a):
        self.calls.append(("draw_rect_filled", cx, cy, w, h, tilt_rad, r, g, b, a))

    def draw_polygon_filled(self, flat_points, r, g, b, a):
        self.calls.append(("draw_polygon_filled", flat_points))

    def draw_texture(self, image, cx, cy, w, h, angle_rad, alpha_norm):
        self.calls.append(("draw_texture", image, cx, cy, w, h, angle_rad, alpha_norm))

    def draw_text(self, text, x, y, font_css, r, g, b, a, align, baseline):
        self.calls.append(("draw_text", text, x, y, font_css, align, baseline))

    def measure_text(self, text, font_css) -> float:
        self.calls.append(("measure_text", text, font_css))
        return len(text) * 12.5

    def get_image(self, path):
        return self.images.get(path)


class _MockAudioBridge:
    def __init__(self):
        self.now = 10.0
        self.out_lat = 0.02
        self.played = []
        self.stopped = 0
        self.claps = []

    def get_track_info(self, path: str):
        return {"duration": 50.0, "sample_rate": 48000, "channels": 2}

    def play(self, path: str, offset: float, volume: float) -> float:
        self.played.append((path, offset, volume))
        return self.now

    def stop_music(self) -> None:
        self.stopped += 1

    def trigger_clap(self, volume: float) -> None:
        self.claps.append(volume)

    def play_sfx(self, path: str) -> None:
        pass

    def current_time(self) -> float:
        return self.now

    def output_latency_seconds(self) -> float:
        return self.out_lat

    def latency_ms(self) -> float:
        return self.out_lat * 1000.0


@dataclass
class _FakeConfig:
    music_path: Path = Path("music/rhythm-hotpot.mp3")
    music_volume: float = 0.65
    clap_volume: float = 0.45


class WebDeployBuildTests(unittest.TestCase):
    def test_build_web_produces_complete_static_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = build_web(Path(tmp) / "web_out")
            self.assertTrue((out / ".nojekyll").is_file())
            self.assertTrue((out / "index.html").is_file())
            self.assertTrue((out / "style.css").is_file())
            self.assertTrue((out / "js" / "app.js").is_file())
            self.assertTrue((out / "js" / "audio_bridge.js").is_file())
            self.assertTrue((out / "js" / "canvas_bridge.js").is_file())
            self.assertTrue((out / "tracks" / "tracks.json").is_file())
            self.assertTrue((out / "tracks" / "rhythm-hotpot.mp3").is_file())
            self.assertTrue((out / "tracks" / "rhythm-hotpot-game2.mp3").is_file())
            self.assertTrue((out / "tracks" / "rhythm-hotpot-game3.mp3").is_file())
            self.assertTrue((out / "assets" / "NotoMusic-Regular.ttf").is_file())

            manifest = json.loads((out / "asset_manifest.json").read_text(encoding="utf-8"))
            self.assertIn("assets/hotpot/knife.png", manifest["images"])
            self.assertIn("assets/sounds/freesound_community-goodresult-82807.mp3", manifest["sounds"])

            tracks = json.loads((out / "tracks" / "tracks.json").read_text(encoding="utf-8"))
            self.assertEqual(tracks["default_track_id"], "rhythm-hotpot")
            self.assertEqual(
                [t["id"] for t in tracks["tracks"]],
                ["rhythm-hotpot", "rhythm-hotpot-game2", "rhythm-hotpot-game3", "synth-hotpot-140"],
            )

            with zipfile.ZipFile(out / "app_bundle.zip") as zf:
                names = set(zf.namelist())
            self.assertIn("rhythm_game/app.py", names)
            self.assertIn("rhythm_game/i18n.py", names)
            self.assertIn("rhythm_game/ui_theme.py", names)
            self.assertIn("rhythm_game/window.py", names)
            self.assertIn("web_runtime/bootstrap.py", names)
            self.assertNotIn("rhythm_game/glove.py", names)
            self.assertNotIn("rhythm_game/glove_input.py", names)

    def test_build_config_toml_is_valid_toml_for_rhythm_game(self):
        text = bootstrap.build_config_toml(
            music_rel_path="music/rhythm-hotpot.mp3",
            title="《节奏火锅》",
            bpm=140.0,
            beat_start_seconds=0.40,
        )
        parsed = tomllib.loads(text)
        self.assertEqual(parsed["music"]["titles"]["rhythm-hotpot.mp3"], "《节奏火锅》")
        self.assertEqual(parsed["players"]["count"], 1)
        self.assertFalse(parsed["input"]["enabled"])


class WebArcadeAdapterTests(unittest.TestCase):
    def setUp(self):
        self.bridge = _MockCanvasBridge()
        web_arcade.set_canvas_bridge(self.bridge)
        self.win = web_arcade.Window(1280, 800, "test")

    def tearDown(self):
        self.win.close()
        web_arcade.set_canvas_bridge(None)

    def test_window_ctx_is_truthy_for_png_sprites(self):
        self.assertIsNotNone(self.win.ctx)

    def test_coordinate_flip_and_angle_conventions(self):
        cam = web_arcade.Camera2D(
            projection=web_arcade.LRBT(0, 2560, 0, 800),
            viewport=web_arcade.LBWH(0, 0, 1280, 800),
            window=self.win,
        )
        cam.scissor = web_arcade.LBWH(100, 50, 800, 600)
        cam.use()
        use_call = self.bridge.calls[-1]
        self.assertEqual(use_call[0], "use_camera")
        self.assertEqual(use_call[9], (100.0, 50.0, 800.0, 600.0))

        # 椭圆接收直径 (width, height)，倾斜角顺时针
        web_arcade.draw_ellipse_filled(200, 700, 80, 40, (255, 0, 0), tilt_angle=-22.0)
        call = self.bridge.calls[-1]
        self.assertEqual(call[0], "draw_ellipse")
        self.assertAlmostEqual(call[2], 100.0)  # 800 - 700 = 100
        self.assertAlmostEqual(call[3], 40.0)   # rx = width / 2
        self.assertAlmostEqual(call[4], 20.0)   # ry = height / 2
        self.assertAlmostEqual(call[5], math.radians(-22.0))

        # 圆弧起始/结束角在 y 向上坐标系逆时针扫过 -> Canvas 取负
        web_arcade.draw_arc_filled(300, 200, 20, 20, (255, 255, 255), 35, 320)
        arc_call = self.bridge.calls[-1]
        self.assertAlmostEqual(arc_call[6], -math.radians(35))
        self.assertAlmostEqual(arc_call[7], -math.radians(320))

        # 贴图旋转顺时针度数
        tex = web_arcade.load_texture("assets/hotpot/knife.png")
        rect = web_arcade.LBWH(100, 100, 64, 36)
        web_arcade.draw_texture_rect(tex, rect, angle=10.0, alpha=128)
        tex_call = self.bridge.calls[-1]
        self.assertEqual(tex_call[1], "IMG_KNIFE")
        self.assertAlmostEqual(tex_call[6], math.radians(10.0))
        self.assertAlmostEqual(tex_call[7], 128 / 255.0)

    def test_text_measure_cache_and_alignment(self):
        label = web_arcade.Text("你好", 100, 600, (10, 20, 30), font_size=18,
                                anchor_x="center", anchor_y="top")
        w1 = label.content_width
        w2 = label.content_width
        self.assertEqual(w1, w2)
        measure_calls = [c for c in self.bridge.calls if c[0] == "measure_text"]
        self.assertEqual(len(measure_calls), 1)

        label.draw()
        draw_call = self.bridge.calls[-1]
        self.assertEqual(draw_call[0], "draw_text")
        self.assertAlmostEqual(draw_call[3], 200.0)  # 800 - 600
        self.assertEqual(draw_call[5], "center")
        self.assertEqual(draw_call[6], "top")

        bold_label = web_arcade.Text("Combo", 100, 500, (255, 255, 255), font_size=14,
                                     bold=True, anchor_x="center", anchor_y="center")
        bold_label.draw()
        bold_call = self.bridge.calls[-1]
        self.assertTrue(bold_call[4].startswith("600 "))
        self.assertEqual(bold_call[6], "middle")


class WebAudioEngineTests(unittest.TestCase):
    def setUp(self):
        self.bridge = _MockAudioBridge()
        web_audio.set_audio_bridge(self.bridge)
        self.engine = web_audio.AudioEngine(_FakeConfig())
        self.engine.open()

    def tearDown(self):
        self.engine.close()
        web_audio.set_audio_bridge(None)

    def test_play_pause_resume_stop_and_tail_semantics(self):
        gen1 = self.engine.play(0.0)
        self.assertEqual(gen1, 1)
        # 10.0s 起播，outputLatency=0.02s -> 在 now=12.02s 时位于 2.0s
        self.bridge.now = 12.02
        r1 = self.engine.reading()
        self.assertTrue(r1.playing)
        self.assertAlmostEqual(r1.position, 2.0, places=3)

        # pause 冻结在 ~2.0s，resume 不递增 generation
        self.engine.pause()
        self.bridge.now = 15.0
        r_paused = self.engine.reading()
        self.assertFalse(r_paused.playing)
        self.assertEqual(r_paused.generation, 1)
        self.assertAlmostEqual(r_paused.position, 2.0, places=3)

        self.engine.resume()
        self.bridge.now = 16.02  # 从 15.0 起播 +1.02s (-0.02 latency) -> 2.0 + 1.0 = 3.0s
        r_resumed = self.engine.reading()
        self.assertTrue(r_resumed.playing)
        self.assertEqual(r_resumed.generation, 1)
        self.assertAlmostEqual(r_resumed.position, 3.0, places=3)

        # 超过 duration 后进入 tail_seconds
        self.bridge.now = 64.12  # 2.0 + (64.12 - 15.0 - 0.02) = 51.1s (tail 1.1s)
        r_tail = self.engine.reading()
        self.assertFalse(r_tail.playing)
        self.assertAlmostEqual(r_tail.position, 50.0, places=3)
        self.assertAlmostEqual(r_tail.tail_seconds, 1.1, places=3)

        self.engine.trigger_clap()
        self.assertEqual(self.bridge.claps, [0.45])
        summary = self.engine.latency_summary()
        self.assertEqual(summary["count"], 1)

        gen2 = self.engine.stop()
        self.assertEqual(gen2, 2)
        self.assertFalse(self.engine.reading().playing)


class WebGameHostIntegrationTests(unittest.TestCase):
    def test_host_lifecycle_modes_players_and_settings(self):
        import sys

        def _is_isolated_mod(name: str) -> bool:
            return (
                name in ("arcade", "soundfile")
                or name == "rhythm_game"
                or name.startswith("rhythm_game.")
            )

        saved_modules = {
            name: mod for name, mod in sys.modules.items() if _is_isolated_mod(name)
        }
        for name in list(saved_modules):
            sys.modules.pop(name, None)

        try:
            canvas_mock = _MockCanvasBridge()
            audio_mock = _MockAudioBridge()

            class _JsImgInfo:
                def __init__(self, d):
                    self.image = d["image"]
                    self.width = d["width"]
                    self.height = d["height"]

            class _JsCanvasWrapper:
                def clear(self, *a): canvas_mock.clear(*a)
                def useCamera(self, vx, vy, vw, vh, pl, pr, pb, pt, hs, sx, sy, sw, sh, ww, wh):
                    canvas_mock.use_camera(vx, vy, vw, vh, pl, pr, pb, pt, (sx, sy, sw, sh) if hs else None, ww, wh)
                def drawLine(self, *a): canvas_mock.draw_line(*a)
                def drawEllipse(self, cx, cy, rx, ry, tr, r, g, b, al, fl, bw):
                    canvas_mock.draw_ellipse(cx, cy, rx, ry, tr, r, g, b, al, fl, bw)
                def drawArcFilled(self, *a): canvas_mock.draw_arc_filled(*a)
                def drawRectFilled(self, *a): canvas_mock.draw_rect_filled(*a)
                def drawPolygonFilled(self, *a): canvas_mock.draw_polygon_filled(*a)
                def drawTexture(self, *a): canvas_mock.draw_texture(*a)
                def drawText(self, *a): canvas_mock.draw_text(*a)
                def measureText(self, t, f): return canvas_mock.measure_text(t, f)
                def getImage(self, p):
                    info = canvas_mock.get_image(p)
                    return _JsImgInfo(info) if info else None

            class _JsTrackInfo:
                def __init__(self, d):
                    self.duration = d["duration"]
                    self.sampleRate = d["sample_rate"]
                    self.channels = d["channels"]

            class _JsAudioWrapper:
                def getTrackInfo(self, p): return _JsTrackInfo(audio_mock.get_track_info(p))
                def play(self, p, o, v): return audio_mock.play(p, o, v)
                def stopMusic(self): audio_mock.stop_music()
                def triggerClap(self, v): audio_mock.trigger_clap(v)
                def playSfx(self, p): audio_mock.play_sfx(p)
                def currentTime(self): return audio_mock.current_time()
                def outputLatencySeconds(self): return audio_mock.output_latency_seconds()
                def latencyMs(self): return audio_mock.latency_ms()

            with tempfile.TemporaryDirectory() as tmp:
                manifest = {
                    "images": ["assets/hotpot/knife.png"],
                    "sounds": ["assets/sounds/freesound_community-goodresult-82807.mp3"],
                }
                default_track = {
                    "id": "rhythm-hotpot",
                    "title": "《节奏火锅》",
                    "virtual_name": "rhythm-hotpot.mp3",
                    "bpm": 140.0,
                    "beat_start_seconds": 0.40,
                }
                host = bootstrap.create_host(
                    tmp,
                    json.dumps(manifest),
                    json.dumps(default_track),
                    _JsCanvasWrapper(),
                    _JsAudioWrapper(),
                )
                self.assertFalse(host.window._closed_once)
                self.assertFalse(host.app.log.closed)
                s0 = json.loads(host.frame(0.016))
                self.assertEqual(s0["language"], "en")
                self.assertFalse(s0["stage_mode"])
                self.assertEqual(s0["player_count"], 1)
                self.assertFalse(s0["round_started"])
                initial_texts = [c[1] for c in canvas_mock.calls if c[0] == "draw_text"]
                self.assertIn("Rhythm Hotpot", initial_texts)
                self.assertIn("Press Play or Enter to start music", initial_texts)
                self.assertEqual(host.window.stage._timeline(host.app, 0.0)[0], [])

                canvas_mock.calls.clear()
                s_zh = json.loads(host.set_language("zh"))
                self.assertEqual(s_zh["language"], "zh")
                host.frame(0.016)
                zh_texts = [c[1] for c in canvas_mock.calls if c[0] == "draw_text"]
                self.assertIn("节奏火锅", zh_texts)
                self.assertIn("点击「播放」或按 Enter 开始音乐", zh_texts)
                host.set_language("en")

                host.toggle_pause()
                audio_mock.now = 10.6
                host.clap(0)
                s_play = json.loads(host.frame(0.016))
                self.assertTrue(s_play["playing"])
                self.assertTrue(s_play["round_started"])

                s_3p = json.loads(host.set_players(3))
                self.assertEqual(s_3p["player_count"], 3)

                s_stage = json.loads(host.set_mode(True))
                self.assertTrue(s_stage["stage_mode"])
                self.assertEqual(s_stage["design_width"], 2560)
                host.resize(2560, 800)
                host.frame(0.016)

                s_aud = json.loads(host.toggle_audience())
                self.assertTrue(s_aud["audience_view"])

                s_game2 = json.loads(host.select_track(json.dumps({
                    "id": "rhythm-hotpot-game2",
                    "title": "Rhythm Hotpot (Game 2)",
                    "title_en": "Rhythm Hotpot (Game 2)",
                    "title_zh": "《节奏火锅》游戏2",
                    "virtual_name": "rhythm-hotpot-game2.mp3",
                    "bpm": 144.6,
                    "beat_start_seconds": 0.265,
                })))
                self.assertEqual(s_game2["bpm"], 144.6)
                self.assertEqual(s_game2["track_file"], "rhythm-hotpot-game2.mp3")
                canvas_mock.calls.clear()
                host.frame(0.016)
                g2_texts = [c[1] for c in canvas_mock.calls if c[0] == "draw_text"]
                self.assertIn("♪  Rhythm Hotpot (Game 2)", g2_texts)
                self.assertIn("144.6 BPM", g2_texts)

                s_game3 = json.loads(host.select_track(json.dumps({
                    "id": "rhythm-hotpot-game3",
                    "title": "Rhythm Hotpot (Game 3)",
                    "title_en": "Rhythm Hotpot (Game 3)",
                    "title_zh": "《节奏火锅》游戏3",
                    "virtual_name": "rhythm-hotpot-game3.mp3",
                    "bpm": 143.0,
                    "beat_start_seconds": 0.13,
                })))
                self.assertEqual(s_game3["bpm"], 143.0)
                self.assertEqual(s_game3["track_file"], "rhythm-hotpot-game3.mp3")
                canvas_mock.calls.clear()
                host.frame(0.016)
                g3_texts = [c[1] for c in canvas_mock.calls if c[0] == "draw_text"]
                self.assertIn("♪  Rhythm Hotpot (Game 3)", g3_texts)
                self.assertIn("143 BPM", g3_texts)

                canvas_mock.calls.clear()
                host.set_language("zh")
                host.frame(0.016)
                g3_zh_texts = [c[1] for c in canvas_mock.calls if c[0] == "draw_text"]
                self.assertIn("♪  《节奏火锅》游戏3", g3_zh_texts)
                host.set_language("en")

                host.open_settings()
                s_set = json.loads(host.frame(0.016))
                self.assertTrue(s_set["settings_open"])
                s_game2 = json.loads(host.select_track(json.dumps({
                    "id": "rhythm-hotpot-game2",
                    "title": "Rhythm Hotpot (Game 2)",
                    "title_en": "Rhythm Hotpot (Game 2)",
                    "title_zh": "《节奏火锅》游戏2",
                    "virtual_name": "rhythm-hotpot-game2.mp3",
                    "bpm": 144.6,
                    "beat_start_seconds": 0.265,
                })))
                self.assertEqual(s_game2["bpm"], 144.6)
                self.assertEqual(s_game2["track_file"], "rhythm-hotpot-game2.mp3")
                canvas_mock.calls.clear()
                host.frame(0.016)
                g2_texts = [c[1] for c in canvas_mock.calls if c[0] == "draw_text"]
                self.assertIn("♪  Rhythm Hotpot (Game 2)", g2_texts)
                self.assertIn("144.6 BPM", g2_texts)

                s_game3 = json.loads(host.select_track(json.dumps({
                    "id": "rhythm-hotpot-game3",
                    "title": "Rhythm Hotpot (Game 3)",
                    "title_en": "Rhythm Hotpot (Game 3)",
                    "title_zh": "《节奏火锅》游戏3",
                    "virtual_name": "rhythm-hotpot-game3.mp3",
                    "bpm": 143.0,
                    "beat_start_seconds": 0.13,
                })))
                self.assertEqual(s_game3["bpm"], 143.0)
                self.assertEqual(s_game3["track_file"], "rhythm-hotpot-game3.mp3")
                canvas_mock.calls.clear()
                host.frame(0.016)
                g3_texts = [c[1] for c in canvas_mock.calls if c[0] == "draw_text"]
                self.assertIn("♪  Rhythm Hotpot (Game 3)", g3_texts)
                self.assertIn("143 BPM", g3_texts)

                canvas_mock.calls.clear()
                host.set_language("zh")
                host.frame(0.016)
                g3_zh_texts = [c[1] for c in canvas_mock.calls if c[0] == "draw_text"]
                self.assertIn("♪  《节奏火锅》游戏3", g3_zh_texts)
                host.set_language("en")

                host.open_settings()
                host.app.close()
        finally:
            web_arcade.set_canvas_bridge(None)
            web_arcade.set_sound_bridge(None)
            web_audio.set_audio_bridge(None)
            for name in [k for k in sys.modules if _is_isolated_mod(k)]:
                sys.modules.pop(name, None)
            sys.modules.update(saved_modules)
