"""浏览器 Pyodide 引导与宿主控制器：注入适配模块并连接 JS 前端与 RhythmApp/RhythmWindow。"""

from __future__ import annotations

import json
from pathlib import Path
import sys
from time import perf_counter
import types


def install_shims(js_canvas_bridge=None, js_audio_bridge=None) -> None:
    """在导入 rhythm_game.app/window 前注入浏览器兼容模块。"""
    from . import web_arcade, web_audio

    if js_canvas_bridge is not None:
        web_arcade.set_canvas_bridge(_JsCanvasProxy(js_canvas_bridge))
    if js_audio_bridge is not None:
        audio_proxy = _JsAudioProxy(js_audio_bridge)
        web_audio.set_audio_bridge(audio_proxy)
        web_arcade.set_sound_bridge(audio_proxy)

    sys.modules["arcade"] = web_arcade
    sys.modules["rhythm_game.audio"] = web_audio
    if "soundfile" not in sys.modules:
        sf_stub = types.ModuleType("soundfile")
        sf_stub.available_formats = lambda: {
            "WAV": "WAV",
            "MP3": "MP3",
            "OGG": "OGG",
            "FLAC": "FLAC",
            "AIFF": "AIFF",
        }
        sys.modules["soundfile"] = sf_stub


class _JsCanvasProxy:
    """将 JS canvasBridge 方法适配为 Python dict/tuple 参数。"""

    def __init__(self, js_bridge):
        self._js = js_bridge

    def clear(self, r, g, b, a, width, height):
        self._js.clear(r, g, b, a, width, height)

    def use_camera(self, vx, vy, vw, vh, p_left, p_right, p_bottom, p_top, scissor, win_w, win_h):
        if scissor is None:
            self._js.useCamera(vx, vy, vw, vh, p_left, p_right, p_bottom, p_top, False, 0, 0, 0, 0, win_w, win_h)
        else:
            sx, sy, sw, sh = scissor
            self._js.useCamera(vx, vy, vw, vh, p_left, p_right, p_bottom, p_top, True, sx, sy, sw, sh, win_w, win_h)

    def draw_line(self, x1, y1, x2, y2, r, g, b, a, width):
        self._js.drawLine(x1, y1, x2, y2, r, g, b, a, width)

    def draw_circle(self, cx, cy, rx, ry, r, g, b, a, filled, border_width):
        self._js.drawEllipse(cx, cy, rx, ry, 0.0, r, g, b, a, filled, border_width)

    def draw_ellipse(self, cx, cy, rx, ry, tilt_rad, r, g, b, a, filled, border_width):
        self._js.drawEllipse(cx, cy, rx, ry, tilt_rad, r, g, b, a, filled, border_width)

    def draw_arc_filled(self, cx, cy, rx, ry, tilt_rad, start_rad, end_rad, r, g, b, a):
        self._js.drawArcFilled(cx, cy, rx, ry, tilt_rad, start_rad, end_rad, r, g, b, a)

    def draw_rect_filled(self, cx, cy, w, h, tilt_rad, r, g, b, a):
        self._js.drawRectFilled(cx, cy, w, h, tilt_rad, r, g, b, a)

    def draw_polygon_filled(self, flat_points, r, g, b, a):
        self._js.drawPolygonFilled(flat_points, r, g, b, a)

    def draw_texture(self, image, cx, cy, w, h, angle_rad, alpha_norm):
        self._js.drawTexture(image, cx, cy, w, h, angle_rad, alpha_norm)

    def draw_text(self, text, x, y, font_css, r, g, b, a, align, baseline):
        self._js.drawText(text, x, y, font_css, r, g, b, a, align, baseline)

    def measure_text(self, text, font_css) -> float:
        return float(self._js.measureText(text, font_css))

    def get_image(self, path: str):
        info = self._js.getImage(path)
        if info is None:
            return None
        return {"image": info.image, "width": int(info.width), "height": int(info.height)}


class _JsAudioProxy:
    def __init__(self, js_bridge):
        self._js = js_bridge

    def get_track_info(self, path: str):
        info = self._js.getTrackInfo(path)
        if info is None:
            return None
        return {
            "duration": float(info.duration),
            "sample_rate": int(info.sampleRate),
            "channels": int(info.channels),
        }

    def play(self, path: str, offset: float, volume: float) -> float:
        return float(self._js.play(path, offset, volume))

    def stop_music(self) -> None:
        self._js.stopMusic()

    def trigger_clap(self, volume: float) -> None:
        self._js.triggerClap(volume)

    def play_sfx(self, path: str) -> None:
        self._js.playSfx(path)

    def current_time(self) -> float:
        return float(self._js.currentTime())

    def output_latency_seconds(self) -> float:
        return float(self._js.outputLatencySeconds())

    def latency_ms(self) -> float:
        return float(self._js.latencyMs())


def _format_toml_patterns(patterns) -> str:
    return json.dumps(patterns, ensure_ascii=False)


def build_config_toml(
    *,
    music_rel_path: str,
    title: str,
    bpm: float = 140.0,
    beat_start_seconds: float = 0.40,
    beat_offset_ms: float = 0.0,
    beats_per_bar: int = 4,
    game_bars: int = 0,
    max_mistakes: int = 50,
    player_count: int = 1,
    patterns=None,
    patterns_2=None,
    patterns_3=None,
    window_ms: float = 100.0,
    input_offset_ms: float = 0.0,
    music_volume: float = 0.65,
    clap_volume: float = 0.45,
) -> str:
    p1 = patterns or [[4, 8, 8, 4, "r4"], [8, 8, 8, 8, "r4", 4]]
    p2 = patterns_2 or [["r4", 4, 4, 8, 8], ["r4", 4, 4, 4]]
    p3 = patterns_3 or [[8, 8, 4, "r4", 4], [4, 4, "r8", 8, 8, 8]]
    filename = Path(music_rel_path).name
    titles_toml = f"{{ {json.dumps(filename, ensure_ascii=False)} = {json.dumps(title, ensure_ascii=False)} }}"
    return (
        "[music]\n"
        f"path = {json.dumps(music_rel_path, ensure_ascii=False)}\n"
        f"volume = {float(music_volume):g}\n"
        f"titles = {titles_toml}\n\n"
        "[rhythm]\n"
        f"bpm = {float(bpm):g}\n"
        f"beat_start_seconds = {float(beat_start_seconds):g}\n"
        f"beat_offset_ms = {float(beat_offset_ms):g}\n"
        f"beats_per_bar = {int(beats_per_bar)}\n"
        f"game_bars = {int(game_bars)}\n"
        f"note_values = {_format_toml_patterns(p1[0])}\n"
        f"patterns = {_format_toml_patterns(p1)}\n\n"
        "[judgment]\n"
        f"window_ms = {float(window_ms):g}\n"
        f"max_mistakes = {int(max_mistakes)}\n"
        f"input_offset_ms = {float(input_offset_ms):g}\n\n"
        "[audio]\n"
        'device = ""\n'
        "blocksize = 128\n"
        'clap_path = ""\n'
        f"clap_volume = {float(clap_volume):g}\n\n"
        "[display]\n"
        "width = 1280\n"
        "height = 800\n"
        "lookahead_seconds = 3.0\n\n"
        "[input]\n"
        "enabled = false\n"
        'socket_path = "tmp/joycon-clap.sock"\n'
        "max_age_ms = 250.0\n\n"
        "[players]\n"
        f"count = {int(player_count)}\n"
        'names = ["玩家 A", "玩家 B", "玩家 C"]\n'
        f"patterns_2 = {_format_toml_patterns(p2)}\n"
        f"patterns_3 = {_format_toml_patterns(p3)}\n"
    )


class WebGameHost:
    """网页端主宿主，包装 RhythmApp 与 WebRhythmWindow 供 JS 控制调用。"""

    def __init__(self, app_dir: str | Path, manifest: dict, default_track: dict, lang: str = "en"):
        import arcade
        from rhythm_game.app import RhythmApp
        from rhythm_game.configuration import prepare_config_update, save_config_text
        from rhythm_game.i18n import get_language, set_language
        from rhythm_game.window import RhythmWindow

        self._arcade = arcade
        self._get_language = get_language
        self._set_language = set_language
        self._set_language(lang)
        self._prepare_config_update = prepare_config_update
        self._save_config_text = save_config_text
        self.app_dir = Path(app_dir)
        self.music_dir = self.app_dir / "music"
        self.music_dir.mkdir(parents=True, exist_ok=True)
        (self.app_dir / "logs").mkdir(parents=True, exist_ok=True)

        # 为静态图片/音效创建 VFS 占位文件，保证 Path.exists() 成立。
        for rel in list(manifest.get("images", ())) + list(manifest.get("sounds", ())):
            target = self.app_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.touch(exist_ok=True)

        class _WebRhythmWindow(RhythmWindow):
            def run(self_win, demo_seconds=None, screenshot=None):
                # 网页端事件循环由 JS requestAnimationFrame 驱动，不能在 run() 返回时 close()。
                self_win._run_started = True
                self_win._started_at = perf_counter()
                self_win._next_flush = self_win._started_at + 1
                return self_win._stats()

            def on_key_press(self_win, symbol, modifiers):
                if (
                    symbol == arcade.key.ESCAPE
                    and self_win._settings is None
                    and not self_win._closed_once
                ):
                    self_win._held_keys.add(symbol)
                    if self_win.controller.desired_playing or self_win.controller.paused:
                        self_win.controller.stop()
                    return
                super().on_key_press(symbol, modifiers)

            def detach(self_win):
                # 切换桌面 / 舞台视图时只注销当前窗口，不关闭底层控制器。
                self_win._closed_once = True
                self_win._held_keys.clear()
                arcade.Window.close(self_win)

        self._WindowCls = _WebRhythmWindow
        self.config_path = self.app_dir / "config.toml"
        virtual_name = default_track.get("virtual_name") or "rhythm-hotpot.mp3"
        (self.music_dir / virtual_name).touch(exist_ok=True)
        self.config_path.write_text(
            build_config_toml(
                music_rel_path=f"music/{virtual_name}",
                title=default_track.get("title_en") or default_track.get("title", "Rhythm Hotpot"),
                bpm=default_track.get("bpm", 140.0),
                beat_start_seconds=default_track.get("beat_start_seconds", 0.40),
                beat_offset_ms=default_track.get("beat_offset_ms", 0.0),
                beats_per_bar=default_track.get("beats_per_bar", 4),
                game_bars=default_track.get("game_bars", 0),
                max_mistakes=default_track.get("max_mistakes", 50),
                player_count=1,
                patterns=default_track.get("patterns"),
                patterns_2=default_track.get("patterns_2"),
                patterns_3=default_track.get("patterns_3"),
            ),
            encoding="utf-8",
        )
        # 不传入 player_count，避免锁死 _player_count_override，方便网页顶栏自由切 1/2/3 人。
        self.app = RhythmApp(self.config_path, log_dir=self.app_dir / "logs", enable_input=False, player_count=None)
        self.stage_mode = False
        self.window = self._WindowCls(self.app, stage=False)
        self.window.run()

    def register_track_placeholder(self, virtual_name: str) -> str:
        target = self.music_dir / Path(virtual_name).name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.touch(exist_ok=True)
        return f"music/{target.name}"

    def frame(self, dt: float) -> str:
        if self.window is not None and not self.window._closed_once:
            self.window.on_update(float(dt))
            self.window.on_draw()
        return json.dumps(self.status(), ensure_ascii=False)

    def status(self) -> dict:
        cfg = self.app.config
        stage = getattr(self.window, "stage", None)
        return {
            "language": self._get_language(),
            "stage_mode": bool(self.stage_mode),
            "player_count": int(self.app.player_count),
            "audience_view": bool(self.stage_mode and getattr(stage, "audience_view", False)),
            "playing": bool(self.app.desired_playing),
            "paused": bool(self.app.paused),
            "round_started": bool(self.app.round_started),
            "settings_open": self.window._settings is not None,
            "track_file": cfg.music_path.name,
            "bpm": float(cfg.bpm),
            "design_width": 2560 if self.stage_mode and self.window._settings is None else 1280,
            "design_height": 800,
        }

    def resize(self, width: int, height: int) -> None:
        if self.window is None or self.window._closed_once:
            return
        w = max(1, int(width))
        h = max(1, int(height))
        self.window.width = w
        self.window.height = h
        self.window.on_resize(w, h)

    def key_down(self, symbol: int, modifiers: int) -> None:
        if self.window is not None and not self.window._closed_once:
            self.window.on_key_press(int(symbol), int(modifiers))

    def key_up(self, symbol: int, modifiers: int) -> None:
        if self.window is not None and not self.window._closed_once:
            self.window.on_key_release(int(symbol), int(modifiers))

    def text_input(self, text: str) -> None:
        if self.window is not None and not self.window._closed_once and text:
            self.window.on_text(str(text))

    def mouse_down(self, x: float, y: float, button: int = 1) -> None:
        if self.window is not None and not self.window._closed_once:
            self.window.on_mouse_press(float(x), float(y), int(button), 0)

    def blur(self) -> None:
        if self.window is not None:
            self.window.on_deactivate()

    def set_language(self, lang: str) -> str:
        self._set_language(lang)
        return json.dumps(self.status(), ensure_ascii=False)

    def set_mode(self, stage: bool) -> str:
        want_stage = bool(stage)
        if want_stage == self.stage_mode:
            return json.dumps(self.status(), ensure_ascii=False)
        if self.window is not None:
            if self.window._settings is not None:
                self.window.close_settings(saved=False)
            self.app.stop()
            self.window.detach()
        self.stage_mode = want_stage
        self.window = self._WindowCls(
            self.app,
            stage=want_stage,
            stage_output="native" if want_stage else None,
        )
        self.window.run()
        return json.dumps(self.status(), ensure_ascii=False)

    def set_players(self, count: int) -> str:
        n = max(1, min(3, int(count)))
        if self.window._settings is not None:
            self.window.close_settings(saved=False)
        self.app._player_count_override = None
        expected = self.config_path.read_text(encoding="utf-8")
        self.app.apply_settings({"player_count": n}, expected)
        return json.dumps(self.status(), ensure_ascii=False)

    def toggle_audience(self) -> str:
        if self.stage_mode and self.window is not None and self.window._settings is None:
            self.window.stage.audience_view = not self.window.stage.audience_view
        return json.dumps(self.status(), ensure_ascii=False)

    def select_track(self, track_json: str) -> str:
        meta = json.loads(track_json)
        if self.window._settings is not None:
            self.window.close_settings(saved=False)
        virtual_name = meta.get("virtual_name") or Path(meta.get("file") or "track.mp3").name
        rel_path = self.register_track_placeholder(virtual_name)
        title = str(meta.get("title_en") or meta.get("title") or Path(virtual_name).stem)

        if meta.get("uploaded"):
            # 用户上传曲目：更新曲目路径与显示名，尽量保留当前节奏设置（玩家可在 F1 自行调整）。
            expected = self.config_path.read_text(encoding="utf-8")
            updates = {"music_path": rel_path}
            self.app.apply_settings(updates, expected)
        else:
            cfg = self.app.config
            text = build_config_toml(
                music_rel_path=rel_path,
                title=title,
                bpm=meta.get("bpm", cfg.bpm),
                beat_start_seconds=meta.get("beat_start_seconds", cfg.beat_start_seconds),
                beat_offset_ms=meta.get("beat_offset_ms", cfg.beat_offset_ms),
                beats_per_bar=meta.get("beats_per_bar", cfg.beats_per_bar),
                game_bars=meta.get("game_bars", cfg.game_bars),
                max_mistakes=meta.get("max_mistakes", cfg.max_mistakes),
                player_count=cfg.player_count,
                patterns=meta.get("patterns") or [list(p) for p in cfg.patterns],
                patterns_2=meta.get("patterns_2"),
                patterns_3=meta.get("patterns_3"),
                window_ms=cfg.window_ms,
                input_offset_ms=cfg.input_offset_ms,
                music_volume=cfg.music_volume,
                clap_volume=cfg.clap_volume,
            )
            self.config_path.write_text(text, encoding="utf-8")
            self.app.reload()
        return json.dumps(self.status(), ensure_ascii=False)

    def play_or_resume(self) -> None:
        if self.window._settings is not None:
            return
        if self.app.paused:
            self.app.toggle_pause()
        elif not self.app.desired_playing:
            self.app.start()

    def toggle_pause(self) -> None:
        if self.window._settings is not None:
            return
        if self.app.desired_playing or self.app.paused:
            self.app.toggle_pause()
        else:
            self.app.start()

    def reset_round(self) -> None:
        if self.window._settings is not None:
            return
        if self.app.round_started:
            self.app.reset_round()
        else:
            self.app.start()

    def open_settings(self) -> None:
        if self.window is not None and not self.window._closed_once:
            if self.window._settings is None:
                self.window.open_settings()
            else:
                self.window.close_settings(saved=False)

    def clap(self, player: int = 0) -> None:
        host_time = perf_counter()
        if self.window is None or self.window._closed_once:
            return
        if self.window._settings is not None:
            if self.window._settings.calibrating or self.window._settings.focus is None:
                self.window._settings.tap(host_time)
            return
        self.app.clap(host_time=host_time, player=int(player))


def create_host(app_dir: str, manifest_json: str, default_track_json: str, js_canvas_bridge, js_audio_bridge, lang: str = "en") -> WebGameHost:
    install_shims(js_canvas_bridge, js_audio_bridge)
    manifest = json.loads(manifest_json)
    default_track = json.loads(default_track_json)
    return WebGameHost(app_dir, manifest, default_track, lang=lang)
