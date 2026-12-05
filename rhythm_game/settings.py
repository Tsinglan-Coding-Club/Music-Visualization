"""白底 demo 设置：曲目、可编辑节奏与两种跟拍校准。"""

import math
import os
from pathlib import Path
import subprocess
import sys
import textwrap
from time import perf_counter

import arcade

from .app import BG, PANEL, LINE, TEXT, MUTED, GREEN, PURPLE, RED
from .calibration import BeatCalibrator, TempoCalibrator
from .configuration import HOTPOT_DEFAULT_PATTERNS
from .music_library import discover_music
from .notation import parse_pattern, normalize_pattern, format_pattern


_INPUT_FONTS = ("PingFang SC", "Microsoft YaHei", "Noto Sans CJK SC", "Heiti SC", "Arial")


def _clipboard_get():
    """读取系统剪贴板；没有可用工具时返回空字符串。"""
    try:
        if sys.platform == "darwin":
            result = subprocess.run(["pbpaste"], capture_output=True, text=True, timeout=.5)
        elif os.name == "nt":
            result = subprocess.run(
                ["powershell", "-NoProfile", "-Command", "Get-Clipboard"],
                capture_output=True, text=True, timeout=.8,
            )
        else:
            result = subprocess.run(
                ["xclip", "-selection", "clipboard", "-o"],
                capture_output=True, text=True, timeout=.5,
            )
            if result.returncode != 0:
                result = subprocess.run(
                    ["wl-paste", "--no-newline"],
                    capture_output=True, text=True, timeout=.5,
                )
        return result.stdout if result.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _clipboard_set(text):
    """写入系统剪贴板；失败时静默，不影响游戏。"""
    try:
        if sys.platform == "darwin":
            subprocess.run(["pbcopy"], input=text, text=True, timeout=.5, check=False)
        elif os.name == "nt":
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", "Set-Clipboard"],
                input=text, text=True, timeout=.8, check=False,
            )
        else:
            result = subprocess.run(
                ["xclip", "-selection", "clipboard"], input=text, text=True,
                timeout=.5, check=False,
            )
            if result.returncode != 0:
                subprocess.run(["wl-copy"], input=text, text=True, timeout=.5, check=False)
    except (OSError, subprocess.SubprocessError):
        pass


# name, title, unit, step; 无步进的字段直接输入。
FIELDS = (
    ("bpm", "速度", "BPM", 1),
    ("beats_per_bar", "每小节拍数", "四分拍", 1),
    ("note_values", "节奏时值", "分母", None),
    ("patterns_2", "玩家 B 节奏时值", "分母", None),
    ("patterns_3", "玩家 C 节奏时值", "分母", None),
    ("beat_start_seconds", "初始拍位置", "秒", .1),
    ("beat_offset_ms", "拍点微调", "ms", 5),
    ("player_count", "玩家人数", "人", 1),
    ("game_bars", "正式游戏长度", "小节", 1),
    ("max_mistakes", "输掉所需错误拍数", "拍", 1),
    ("input_offset_ms", "输入补偿", "ms", 5),
    ("window_ms", "判定容差", "ms", 5),
    ("blocksize", "音频缓冲", "帧", 64),
    ("music_volume", "音乐音量", "%", 5),
    ("clap_volume", "拍手音量", "%", 5),
)
FIELD_MAP = {field[0]: field for field in FIELDS}
TAB_FIELDS = {
    "music": ("bpm", "beats_per_bar", "note_values", "beat_start_seconds", "beat_offset_ms"),
    "game": ("player_count", "game_bars", "max_mistakes"),
    "audio": ("input_offset_ms", "window_ms", "blocksize", "music_volume", "clap_volume"),
    "calibration": (),
}
PATTERN_FIELDS = ("note_values", "patterns_2", "patterns_3")
class SettingsPage:
    def __init__(self, window):
        self.window = window
        self.app = window.controller
        self.original_text = self.app.config_path.read_text(encoding="utf-8")
        self.values = {}
        for name, *_ in FIELDS:
            if name in ("patterns_2", "patterns_3"):
                continue
            value = getattr(self.app.config, name)
            if name == "note_values":
                self.values[name] = format_pattern(self.app.config.patterns or (value,))
            else:
                if name.endswith("volume"):
                    value *= 100
                self.values[name] = f"{value:g}"
        cfg = self.app.config
        default_b = (format_pattern(cfg.patterns_for_player(1)) if cfg.player_count >= 2
                     else format_pattern(HOTPOT_DEFAULT_PATTERNS[1]) if cfg.beats_per_bar == 4
                     else self.values["note_values"])
        default_c = (format_pattern(cfg.patterns_for_player(2)) if cfg.player_count >= 3
                     else format_pattern(HOTPOT_DEFAULT_PATTERNS[2]) if cfg.beats_per_bar == 4
                     else self.values["note_values"])
        self.values["patterns_2"] = default_b
        self.values["patterns_3"] = default_c
        self.values["music_path"] = str(self.app.config.music_path)
        self.tab = "music"
        self.focus = None
        self.cursor = 0
        self.anchor = 0
        self._ignore_text_until = 0.0
        self.calibrator = None
        self.calibration_kind = "tempo"
        self.calibrating = False
        self.previewed = False
        self.status = ""
        self.status_color = MUTED
        self._buttons = []
        self._field_rects = {}
        self.music_choices = ()
        self.choosing_music = False
        self.music_page = 0

    def _number(self, name):
        try:
            value = float(self.values[name])
        except ValueError as exc:
            raise ValueError(f"{FIELD_MAP[name][1]}尚未填写完整") from exc
        if not math.isfinite(value):
            raise ValueError("请输入有限数字")
        return value

    def _draft_player_count(self):
        try:
            count = float(self.values["player_count"])
        except (KeyError, ValueError):
            return 1
        if not math.isfinite(count):
            return 1
        return max(1, min(3, round(count)))

    def updates(self):
        values = {
            name: self._number(name)
            for name, *_ in FIELDS
            if name not in PATTERN_FIELDS
        }
        for name in ("beats_per_bar", "game_bars", "max_mistakes", "blocksize", "player_count"):
            if not values[name].is_integer():
                raise ValueError(f"{FIELD_MAP[name][1]}必须为整数")
            values[name] = int(values[name])
        player_count = values["player_count"]
        if not 1 <= player_count <= 3:
            raise ValueError("玩家人数必须为 1～3")
        patterns = parse_pattern(self.values["note_values"])
        patterns = tuple(normalize_pattern(bar, values["beats_per_bar"]) for bar in patterns)
        values["note_values"] = list(patterns[0])
        values["patterns"] = [list(bar) for bar in patterns]
        if player_count >= 2:
            p2 = tuple(normalize_pattern(bar, values["beats_per_bar"])
                       for bar in parse_pattern(self.values["patterns_2"]))
            values["patterns_2"] = [list(bar) for bar in p2]
        if player_count >= 3:
            p3 = tuple(normalize_pattern(bar, values["beats_per_bar"])
                       for bar in parse_pattern(self.values["patterns_3"]))
            values["patterns_3"] = [list(bar) for bar in p3]
        if player_count == 1 and self.app.config.player_count == 1:
            values.pop("player_count", None)
        values["music_path"] = self.values["music_path"]
        for name in ("music_volume", "clap_volume"):
            values[name] /= 100
        return values

    def _message(self, text, color=MUTED):
        self.status, self.status_color = str(text), color

    def _edited(self, name):
        if name in ("music_path", "bpm", "beat_start_seconds", "input_offset_ms", "beat_offset_ms"):
            self.calibrator = None
        self._message("")

    def _focus(self, name, select_all=False, cursor=None):
        self.focus = name
        value = self.values[name]
        if select_all:
            self.anchor, self.cursor = 0, len(value)
        elif cursor is not None:
            self.cursor = max(0, min(len(value), cursor))
            self.anchor = self.cursor
        else:
            self.cursor = self.anchor = len(value)

    def _clamp_edit(self):
        if self.focus is None:
            return
        length = len(self.values[self.focus])
        self.cursor = max(0, min(length, self.cursor))
        self.anchor = max(0, min(length, self.anchor))

    def _selection(self):
        return tuple(sorted((self.anchor, self.cursor)))

    def _has_selection(self):
        return self.anchor != self.cursor

    @property
    def select_all(self):
        if self.focus is None:
            return False
        return (self.anchor != self.cursor
                and self._selection() == (0, len(self.values[self.focus])))

    @select_all.setter
    def select_all(self, value):
        if self.focus is None:
            return
        if value:
            self.anchor, self.cursor = 0, len(self.values[self.focus])
        else:
            self.anchor = self.cursor

    def _sanitize(self, name, value):
        value = str(value).replace("\r", "").replace("\n", " ").replace("\t", " ")
        if name == "music_path":
            return "".join(char for char in value if char.isprintable())
        if name in PATTERN_FIELDS:
            return "".join(char for char in value if char in "0123456789,， .|rR")
        return "".join(char for char in value if char in "0123456789.-+")

    def _insert_text(self, value):
        if self.focus is None:
            return
        name = self.focus
        value = self._sanitize(name, value)
        if not value:
            return
        start, end = self._selection()
        old = self.values[name]
        limit = 4096 if name == "music_path" or name in PATTERN_FIELDS else 16
        new = (old[:start] + value + old[end:])[:limit]
        self.values[name] = new
        self.cursor = self.anchor = min(start + len(value), len(new))
        self._edited(name)

    def _delete_edit(self, backwards):
        if self.focus is None:
            return
        name = self.focus
        value = self.values[name]
        start, end = self._selection()
        if start == end:
            if backwards:
                if start == 0:
                    return
                start -= 1
            else:
                if end >= len(value):
                    return
                end += 1
        self.values[name] = value[:start] + value[end:]
        self.cursor = self.anchor = start
        self._edited(name)

    def _move_cursor(self, delta=None, to=None, select=False):
        if self.focus is None:
            return
        length = len(self.values[self.focus])
        new = max(0, min(length, self.cursor + delta)) if to is None else max(0, min(length, to))
        if not select:
            self.anchor = new
        elif self.anchor == self.cursor:
            self.anchor = self.cursor
        self.cursor = new

    def _copy(self, cut=False):
        if self.focus is None:
            return
        name = self.focus
        value = self.values[name]
        start, end = self._selection()
        if start == end:
            start, end = 0, len(value)
        _clipboard_set(value[start:end])
        if cut:
            self.values[name] = value[:start] + value[end:]
            self.cursor = self.anchor = start
            self._edited(name)
        self._message("已剪切" if cut else "已复制", GREEN)

    def _paste(self):
        if self.focus is None:
            return
        text = _clipboard_get().strip("\r\n")
        if text:
            self._insert_text(text)
            # 某些平台会同时派发 Cmd+V 键事件和文本事件；只插入一次。
            self._ignore_text_until = perf_counter() + .08

    def _text_width(self, text, size):
        if not text:
            return 0.0
        return arcade.Text(text, 0, 0, font_size=size * .75,
                           font_name=_INPUT_FONTS).content_width

    def _view_start(self, text, cursor, size, max_width):
        if self._text_width(text[:cursor], size) <= max_width - 16:
            return 0
        budget = max(4, max_width - 30)
        for start in range(0, cursor + 1):
            if self._text_width(text[start:cursor], size) <= budget:
                return start
        return cursor

    def _caret_index(self, name, click_x, text_x, size, max_width):
        text = self.values[name]
        target = max(0.0, click_x - text_x)
        view = self._view_start(text, self.cursor, size, max_width)
        prefix = "…" if view else ""
        best = view
        best_error = target
        for index in range(view, len(text) + 1):
            width = self._text_width(prefix + text[view:index], size)
            error = abs(width - target)
            if error <= best_error:
                best, best_error = index, error
        return best

    def _draw_edit(self, name, text_x, text_y, size, max_width, placeholder="", key=None):
        text = self.values[name]
        focused = self.focus == name
        caret_top = text_y - 3
        view = self._view_start(text, self.cursor, size, max_width) if focused else 0
        prefix = "…" if view else ""
        shown = prefix + text[view:]
        if focused:
            start, end = self._selection()
            start, end = max(start, view), min(end, len(text))
            if start < end:
                left = self._text_width(prefix + text[view:start], size)
                right = self._text_width(prefix + text[view:end], size)
                self.window._rounded_fill((text_x + left, caret_top,
                                           max(2, right - left), 24), (238, 228, 248), 4)
        color = PURPLE if focused else (TEXT if text else MUTED)
        self.window._text(key or ("field-value", name), shown or placeholder,
                          text_x, text_y, size, color, max_width=max_width)
        if focused:
            caret = self._text_width(prefix + text[view:self.cursor], size)
            self.window._line(text_x + caret, caret_top, text_x + caret,
                              caret_top + 30, PURPLE, 2)

    def _step(self, name, direction):
        try:
            step = FIELD_MAP[name][3]
            value = self._number(name) + step * direction
            limits = {"bpm": (1, 600), "beats_per_bar": (1, 32), "beat_start_seconds": (0, math.inf),
                      "player_count": (1, 3),
                      "game_bars": (0, 128), "max_mistakes": (0, 999), "input_offset_ms": (-1000, 1000), "window_ms": (1, 1000),
                      "blocksize": (0, 8192), "music_volume": (0, 100), "clap_volume": (0, 100)}
            if name in limits:
                lower, upper = limits[name]
                value = max(lower, min(upper, value))
            self.values[name] = f"{round(value, 3):g}"
            self._edited(name)
            self._focus(name, select_all=True)
        except ValueError as exc:
            self._message(exc, RED)

    def switch_tab(self, tab):
        if self.calibrating:
            return
        self.tab, self.focus = tab, None
        self.choosing_music = False

    def choose_music(self):
        self.music_choices = discover_music(self.app.config_path, self.values["music_path"])
        self.choosing_music = True
        self.music_page = 0
        self.focus = None

    def select_music(self, path):
        self.values["music_path"] = str(path)
        self.choosing_music = False
        self._edited("music_path")
        self._message("已选择曲目；请检查或校准它的 BPM 和初始拍位置。")

    def select_calibration(self, kind):
        if not self.calibrating and kind != self.calibration_kind:
            self.calibration_kind, self.calibrator = kind, None
            self._message("")

    def start_calibration(self):
        try:
            values = self.updates()
            calibrator = (TempoCalibrator() if self.calibration_kind == "tempo" else
                          BeatCalibrator(values["bpm"], values["beat_start_seconds"],
                                         values["beat_offset_ms"], values["input_offset_ms"]))
            if not self.app.preview_settings(values, self.original_text, tempo_only=self.calibration_kind == "tempo"):
                self._message(self.app.feedback[1], RED)
                return
        except ValueError as exc:
            self._message(exc, RED)
            return
        self.previewed = True
        self.calibrator = calibrator
        self.focus = None
        self.calibrating = True
        self.app.start(input_mode="calibration")
        self.app.record("calibration_start", kind=self.calibration_kind, music_path=values["music_path"],
                        bpm=values["bpm"], beat_offset_ms=values["beat_offset_ms"],
                        input_offset_ms=values["input_offset_ms"])
        self._message("")

    def tap(self, host_time, music_time=None, play_sound=True, source="keyboard", settled=False):
        if not self.calibrating:
            return
        reading = self.app.engine.reading(host_time)
        if not settled and (reading.generation != self.app.expected_generation or not reading.playing):
            return
        if play_sound:
            self.app.engine.trigger_clap()
        position = reading.position if music_time is None else music_time
        if not settled and self.app.queue_calibration_input(host_time, position, source):
            return
        self._sample(host_time, position, source)

    def _sample(self, host_time, position, source, auto_finish=True):
        accepted = self.calibrator.add(position)
        self.app.record("calibration_tap", kind=self.calibration_kind, source=source,
                        host_time=host_time, music_time=position, accepted=accepted)
        estimate = self.calibrator.estimate()
        if auto_finish and (estimate.count >= 16 and estimate.ready or estimate.count >= 32):
            self.finish_calibration()

    def finish_calibration(self):
        if not self.calibrating:
            return
        for event in self.app.take_calibration_inputs():
            self._sample(event.host_time, event.music_time, event.source, auto_finish=False)
        self.calibrating = False
        self.app.stop()
        estimate = self.calibrator.estimate()
        self.app.record("calibration_result", kind=self.calibration_kind, **vars(estimate))
        self._message("请核对结果，再采用并保存。" if estimate.ready else estimate.message,
                      GREEN if estimate.ready else RED)

    def use_estimate(self):
        if self.calibrator is None or self.calibrating:
            return
        estimate = self.calibrator.estimate()
        if estimate.ready:
            if self.calibration_kind == "tempo":
                self.values["bpm"] = f"{estimate.average_bpm:.3f}".rstrip("0").rstrip(".")
                self._message("已采用 BPM；接下来可切换到初始拍校准。保存后生效。", GREEN)
            else:
                self.values["beat_offset_ms"] = f"{estimate.offset_ms:g}"
                self._message("已采用初始拍校准结果，保存后生效。", GREEN)

    def save(self):
        if self.calibrating:
            return
        try:
            values = self.updates()
        except ValueError as exc:
            self._message(exc, RED)
            return
        if self.app.apply_settings(values, self.original_text):
            self.window.close_settings(saved=True)
        else:
            self._message(self.app.feedback[1], RED)

    def leave(self, saved=False):
        if self.calibrating:
            self.calibrating = False
            self.app.stop()
            self.app.record("calibration_cancel", kind=self.calibration_kind)
        if self.previewed and not saved and not self.app.reload():
            self._message(self.app.feedback[1], RED)
            return False
        return True

    def update(self):
        if self.calibrating and not self.app.desired_playing and not self.app.paused:
            self.finish_calibration()

    def key_press(self, symbol, modifiers, host_time):
        command = modifiers & (arcade.key.MOD_CTRL | getattr(arcade.key, "MOD_COMMAND", 0))
        shift = modifiers & arcade.key.MOD_SHIFT
        if symbol == arcade.key.ESCAPE:
            if self.choosing_music:
                self.choosing_music = False
            else:
                self.window.close_settings()
        elif self.choosing_music:
            return
        elif self.focus is not None and not self.calibrating:
            name = self.focus
            if command:
                if symbol == arcade.key.A:
                    self._focus(name, select_all=True)
                    return
                if symbol == arcade.key.C:
                    self._copy()
                    return
                if symbol == arcade.key.X:
                    self._copy(cut=True)
                    return
                if symbol == arcade.key.V:
                    self._paste()
                    return
            if symbol == arcade.key.LEFT:
                self._move_cursor(-1, select=bool(shift))
                return
            if symbol == arcade.key.RIGHT:
                self._move_cursor(1, select=bool(shift))
                return
            if symbol == arcade.key.HOME:
                self._move_cursor(to=0, select=bool(shift))
                return
            if symbol == arcade.key.END:
                self._move_cursor(to=len(self.values[name]), select=bool(shift))
                return
            if symbol == arcade.key.BACKSPACE:
                self._delete_edit(True)
                return
            if symbol == arcade.key.DELETE:
                self._delete_edit(False)
                return
            if symbol in (arcade.key.UP, arcade.key.DOWN) and FIELD_MAP[name][3]:
                self._step(name, 1 if symbol == arcade.key.UP else -1)
                return
        if symbol in (arcade.key.SPACE, arcade.key.A) and (self.calibrating or self.focus is None):
            self.tap(host_time)
        elif symbol == arcade.key.TAB and not self.calibrating:
            if self.tab == "music":
                count = self._draft_player_count()
                extra = tuple(f for idx, f in ((2, "patterns_2"), (3, "patterns_3")) if count >= idx)
                names = ("music_path", "bpm", "beats_per_bar", "note_values") + extra + ("beat_start_seconds", "beat_offset_ms")
            else:
                names = TAB_FIELDS[self.tab]
            if names:
                direction = -1 if modifiers & arcade.key.MOD_SHIFT else 1
                index = names.index(self.focus) if self.focus in names else -1
                self._focus(names[(index + direction) % len(names)], select_all=True)
        elif symbol in (arcade.key.ENTER, arcade.key.NUM_ENTER):
            if self.calibrating:
                self.finish_calibration()
            else:
                self.focus = None

    def text(self, value):
        if (self.focus is None or self.calibrating or self.choosing_music
                or perf_counter() < self._ignore_text_until):
            return
        value = self._sanitize(self.focus, value)
        if value:
            self._insert_text(value)

    def mouse_press(self, x, y):
        for rect, action, enabled in reversed(self._buttons):
            left, top, width, height = rect
            if left <= x <= left + width and top <= y <= top + height:
                if enabled:
                    action()
                return
        if self.choosing_music:
            return
        if not self.calibrating:
            for name, (left, top, width, height) in self._field_rects.items():
                if left <= x <= left + width and top <= y <= top + height:
                    text_x = 60 if name == "music_path" else left + 10
                    size = 17 if name == "music_path" else 19
                    self._focus(name, cursor=self._caret_index(name, x, text_x, size, width - 20))
                    return
        self.focus = None

    def _button(self, key, label, rect, action, primary=False, enabled=True):
        self.window._card(rect, PANEL if enabled else BG, border=TEXT if primary and enabled else LINE)
        self.window._text(("settings-button", key), label, rect[0] + 12, rect[1] + 11,
                          17, TEXT if enabled else MUTED, max_width=rect[2] - 20)
        self._buttons.append((rect, action, enabled))

    def _field(self, name, x, y, width=500, title_override=None):
        w = self.window
        title, unit, step = FIELD_MAP[name][1:]
        w._text(("field-title", name), title_override or title, x, y, 18)
        rect = (x, y + 29, width - 112, 42)
        self._field_rects[name] = rect
        w._card(rect, BG, border=PURPLE if self.focus == name else LINE)
        self._draw_edit(name, x + 10, y + 39, 19, rect[2] - 20, placeholder="—")
        if step:
            self._button((name, "minus"), "−", (x + width - 102, y + 29, 36, 42),
                         lambda: self._step(name, -1), enabled=not self.calibrating)
            self._button((name, "plus"), "+", (x + width - 58, y + 29, 36, 42),
                         lambda: self._step(name, 1), enabled=not self.calibrating)
        w._text(("field-unit", name), unit, x + width - 12, y + 42, 13, MUTED)

    def _draw_music(self):
        w = self.window
        count = self._draft_player_count()
        if count <= 1:
            w._text("music-label", "音乐文件", 48, 153, 18)
            rect = (48, 184, 1012, 42)
            self._field_rects["music_path"] = rect
            w._card(rect, BG, border=PURPLE if self.focus == "music_path" else LINE)
            self._draw_edit("music_path", 60, 195, 17, 986, placeholder="输入文件路径", key="music-path")
            self._button("music-select", "选择音乐", (1080, 184, 152, 42), self.choose_music)
            w._text("music-hint", "列表读取 music/ 目录；也可直接输入完整路径。音乐按原速播放，BPM 用于拍点与判定。",
                    48, 240, 15, MUTED)
            self._field("bpm", 48, 292, 532)
            self._field("beats_per_bar", 654, 292, 532)
            self._field("note_values", 48, 401, 1184)
            w._text("rhythm-help", "16 十六分，8. 附点八分；r4/r8/r16 为四分/八分/十六分休止（0=r4）；| 分小节。",
                    48, 486, 15, MUTED)
            w._text("rhythm-rest-help", "休止拍内不要敲：空过绿勾，敲了红叉；每小节总时值须填满。",
                    48, 510, 15, MUTED)
            self._field("beat_start_seconds", 48, 532, 532)
            self._field("beat_offset_ms", 654, 532, 532)
            self._button("triple-example", "三拍示例", (48, 626, 124, 40), lambda: self.use_pattern_example(3))
            self._button("quadruple-example", "四拍示例", (188, 626, 124, 40), lambda: self.use_pattern_example(4))
            self._button("hotpot-defaults", "火锅三人默认", (328, 626, 144, 40), self.use_hotpot_defaults)
            w._text("pattern-cycle", "多个谱面小节循环使用；正式游戏长度与玩家人数在“游戏规则”设置。", 492, 638, 15, MUTED)
            return

        w._text("music-label", "音乐文件", 48, 146, 17)
        rect = (48, 173, 1012, 38)
        self._field_rects["music_path"] = rect
        w._card(rect, BG, border=PURPLE if self.focus == "music_path" else LINE)
        self._draw_edit("music_path", 60, 182, 16, 986, placeholder="输入文件路径", key="music-path")
        self._button("music-select", "选择音乐", (1080, 173, 152, 38), self.choose_music)
        self._field("bpm", 48, 224, 532)
        self._field("beats_per_bar", 654, 224, 532)
        self._field("note_values", 48, 308, 1184, title_override="玩家 A 节奏时值")
        self._field("patterns_2", 48, 390, 1184)
        if count >= 3:
            self._field("patterns_3", 48, 472, 1184)
            timing_y, btn_y = 556, 638
        else:
            timing_y, btn_y = 482, 574
            w._text("rhythm-help", "16 十六分，8. 附点八分；r4/r8/r16 为休止（0=r4）；| 分小节，各玩家须填满相同拍数。",
                    48, 628, 14, MUTED)
        self._field("beat_start_seconds", 48, timing_y, 532)
        self._field("beat_offset_ms", 654, timing_y, 532)
        self._button("triple-example", "三拍示例", (48, btn_y, 124, 38), lambda: self.use_pattern_example(3))
        self._button("quadruple-example", "四拍示例", (188, btn_y, 124, 38), lambda: self.use_pattern_example(4))
        self._button("hotpot-defaults", "火锅三人默认", (328, btn_y, 144, 38), self.use_hotpot_defaults)
        w._text("pattern-cycle", "A/B/C 各自循环使用小节谱面；| 分小节，r4/r8 为休止，须填满相同拍数。",
                492, btn_y + 10, 14, MUTED, max_width=740)

    def use_hotpot_defaults(self):
        self.values["player_count"] = "3"
        self.values["beats_per_bar"] = "4"
        self.values["note_values"] = format_pattern(HOTPOT_DEFAULT_PATTERNS[0])
        self.values["patterns_2"] = format_pattern(HOTPOT_DEFAULT_PATTERNS[1])
        self.values["patterns_3"] = format_pattern(HOTPOT_DEFAULT_PATTERNS[2])
        self._focus("note_values", select_all=True)
        self._message("已填入《节奏火锅》三人默认谱面，保存后生效。")

    def use_pattern_example(self, beats):
        self.values["beats_per_bar"] = str(beats)
        if beats == 3:
            self.values["note_values"] = "8,16,16,8.,r16,4 | 16,16,8,16,8.,4"
            self.values["patterns_2"] = "r4, 4, 8, 8 | 4, r4, 4"
            self.values["patterns_3"] = "8, 8, 4, r4 | 4, 8, 8, 4"
        else:
            self.values["note_values"] = "8,16,16,8.,16,r16,16,8,4 | 16,16,8,16,8.,8,16,16,4"
            self.values["patterns_2"] = format_pattern(HOTPOT_DEFAULT_PATTERNS[1])
            self.values["patterns_3"] = format_pattern(HOTPOT_DEFAULT_PATTERNS[2])
        self._focus("note_values", select_all=True)
        self._message("已填入节奏示例，可继续修改；保存后生效。")

    def _draw_game(self):
        w = self.window
        self._field("player_count", 48, 170, 360)
        self._field("game_bars", 444, 170, 360)
        self._field("max_mistakes", 840, 170, 360)
        w._text("game-players-help", "玩家人数支持 1～3 人；多人模式下可在“音乐与节奏”为每位玩家分别设置节奏时值。", 48, 266, 17)
        w._text("game-errors-help", "出错的四分拍累计到上限即出局；同一拍内最多计 1 次错误，0 表示不设上限。", 48, 304, 17)
        w._text("game-errors-dedupe", "多人游玩时单人出局不影响其他玩家继续和音乐播放；全部结束才结算本轮。", 48, 342, 16, MUTED)
        w._text("game-start-help", "任一玩家拍手启动 → 等归属小节结束 → 一个完整小节逐拍预备、倒计时 → 全员同步开始", 48, 392, 17)
        w._text("game-last-beat-help", "最后一拍的启动归入下一小节；三拍子的第 3 拍、四拍子的第 4 拍同样处理。", 48, 434, 16, MUTED)
        w._text("game-bars-auto", "正式游戏长度填 0：自动用满剩余音乐中的完整小节。", 48, 466, 15, MUTED)
        w._text("game-retry-help", "全部玩家完成或出局后音乐继续；任一玩家再次拍手可重新开始。", 48, 496, 17)

    def _draw_audio(self):
        w = self.window
        for index, name in enumerate(TAB_FIELDS["audio"]):
            self._field(name, 48 + (index % 2) * 606, 170 + (index // 2) * 112, 532)
        w._text("audio-help", "输入补偿：正值从拍掌时间扣除；判定容差：目标前后的允许误差；缓冲 0 表示自动。",
                48, 526, 15, MUTED)
        w._text("audio-keys-help", "键盘备用：单人使用空格，多人使用 J / K / L（分别对应玩家 A / B / C，空格=A）。",
                48, 550, 14, MUTED)
        latency = self.app.engine.latency_ms
        warning = latency > 30
        latency_text = (f"当前输出延迟 {latency:.1f} ms"
                        + (" · 蓝牙通常较大，建议改用内置扬声器或有线耳机" if warning else " · 低延迟"))
        w._text("audio-latency", latency_text, 48, 574, 14,
                RED if warning else GREEN, max_width=1184)
        source = self.app.clap_input
        if source is not None:
            statuses = {"starting": "拍掌输入启动中", "waiting": "等待 Joy-Con 脚本连接",
                        "connected": source.detail or "Joy-Con 脚本已连接",
                        "error": "拍掌输入监听失败", "stopped": "拍掌输入已关闭"}
            w._text("settings-input", statuses.get(source.status, "拍掌输入未连接"), 48, 608, 17, MUTED, max_width=520)
            self._button("input-restart", "重启监听", (590, 596, 110, 42), self.app.reconnect_input)
        else:
            w._text("settings-input", "外部拍掌输入已关闭（config.toml 的 [input] enabled=false）",
                    48, 608, 16, MUTED)

    def _draw_calibration(self):
        w = self.window
        for index, (kind, title) in enumerate((("tempo", "速度校准"), ("phase", "初始拍校准"))):
            self._button(kind, title, (48 + index * 190, 162, 172, 42),
                         lambda k=kind: self.select_calibration(k), primary=self.calibration_kind == kind,
                         enabled=not self.calibrating)
        w._text("calibration-track", Path(self.values["music_path"]).name, 48, 228, 18, max_width=1184)
        summary = f'设定 {self.values["bpm"]} BPM · 初始拍 {self.values["beat_start_seconds"]} 秒 · 微调 {self.values["beat_offset_ms"]} ms'
        w._text("calibration-settings", summary, 48, 263, 17, MUTED, max_width=1184)
        instructions = ("听音乐，连续按每个四分音符拍手；至少 8 拍，稳定 16 拍自动结束。" if self.calibration_kind == "tempo"
                        else "先确定 BPM 和大致初始拍位置，再听音乐逐拍拍手；至少 8 拍。")
        w._text("calibration-instruction", instructions + " 空格可备用。", 48, 309, 18, max_width=1184)
        caveat = ("请自行核对半速／倍速；漏拍、多拍和个人跟拍偏差会影响结果。" if self.calibration_kind == "tempo"
                  else "此项微调当前起点附近 ±半拍；整拍／整小节偏差需先手动改初始拍位置。")
        w._text("calibration-caveat", caveat, 48, 344, 15, MUTED)
        self._button("start", "重新采样" if self.calibrator else "开始采样", (48, 391, 152, 42),
                     self.start_calibration, enabled=not self.calibrating)
        self._button("finish", "完成", (216, 391, 104, 42), self.finish_calibration, enabled=self.calibrating)
        self._button("use", "采用结果", (336, 391, 152, 42), self.use_estimate,
                     enabled=self.calibrator is not None and self.calibrator.estimate().ready and not self.calibrating)
        estimate = self.calibrator.estimate() if self.calibrator else None
        w._line(48, 464, 1232, 464, LINE)
        w._text("calibration-heading", "采样中" if self.calibrating else "采样结果", 48, 488, 21)
        if estimate:
            w._text("calibration-count", f"采集 {estimate.count} 拍 · 有效 {estimate.used} · 排除 {estimate.rejected}",
                    48, 530, 17, MUTED)
            bpm = f"{estimate.average_bpm:.2f}" if estimate.average_bpm is not None else "—"
            difference = (f" · 与设定差 {estimate.average_bpm - self._number('bpm'):+.2f}"
                          if estimate.average_bpm is not None else "")
            w._text("calibration-bpm", f"跟拍速度 {bpm} BPM" + difference, 48, 568, 24, max_width=1184)
            if self.calibration_kind == "phase":
                result = f"建议微调 {estimate.offset_ms:+.2f} ms · 首拍 {estimate.first_beat_seconds:.3f} 秒"
                w._text("calibration-result", result, 48, 612, 18)
        else:
            w._text("calibration-empty", "等待采样", 48, 540, 18, MUTED)

    def _draw_music_chooser(self):
        w = self.window
        self._buttons.clear()
        w._card((32, 135, 1216, 557), BG, border=TEXT)
        w._text("chooser-title", "选择音乐", 52, 153, 23)
        self._button("chooser-close", "关闭", (1126, 148, 100, 40), lambda: setattr(self, "choosing_music", False))
        start = self.music_page * 7
        for index, path in enumerate(self.music_choices[start:start + 7]):
            try:
                label = str(path.relative_to(self.app.config_path.resolve().parent))
            except ValueError:
                label = str(path)
            self._button(("song", index), label, (52, 207 + index * 55, 1174, 44), lambda p=path: self.select_music(p))
        if not self.music_choices:
            w._text("chooser-empty", "music/ 内没有可选音频。放入文件后重开列表，或直接输入音乐路径。", 52, 240, 18, MUTED)
        self._button("previous", "上一页", (52, 622, 104, 42),
                     lambda: setattr(self, "music_page", self.music_page - 1), enabled=self.music_page > 0)
        self._button("next", "下一页", (172, 622, 104, 42),
                     lambda: setattr(self, "music_page", self.music_page + 1), enabled=start + 7 < len(self.music_choices))
        w._text("chooser-page", f"{self.music_page + 1} / {max(1, (len(self.music_choices) + 6) // 7)}", 300, 635, 16, MUTED)

    def draw(self):
        w = self.window
        self._buttons.clear()
        self._field_rects.clear()
        w._text("settings-title", "设置", 48, 26, 26)
        self._button("return", "取消并返回", (1072, 24, 160, 42), w.close_settings, enabled=not self.calibrating)
        for index, (tab, title) in enumerate((("music", "音乐与节奏"), ("game", "游戏规则"), ("calibration", "校准"), ("audio", "声音与输入"))):
            self._button(("tab", tab), title, (48 + index * 180, 88, 164, 42),
                         lambda t=tab: self.switch_tab(t), primary=self.tab == tab, enabled=not self.calibrating)
        {"music": self._draw_music, "game": self._draw_game, "calibration": self._draw_calibration, "audio": self._draw_audio}[self.tab]()
        for index, line in enumerate(textwrap.wrap(self.status, width=68)[:2]):
            w._text(("settings-status", index), line, 48, 686 + index * 22, 15, self.status_color, max_width=1184)
        self._button("save", "保存并返回", (48, 744, 160, 42), self.save, primary=True, enabled=not self.calibrating)
        if self.choosing_music:
            self._draw_music_chooser()
