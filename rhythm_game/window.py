"""Arcade 窗口：火锅主题 2×4 音符卡、判定动画与操作入口。

音频与判定由控制器负责；按键回调立即记录时间，不等待下一次画面更新。
默认由 LauncherStage 绘制；显式舞台模式使用 2560 × 800，设置页独立使用 1280 × 800。
"""

import math
from pathlib import Path
from time import perf_counter

import arcade

from .app import BG, PANEL, LINE, TEXT
from .i18n import toggle_language
from .settings import SettingsPage
from .hotpot_ui import NIGHT
from .launcher_ui import LauncherStage
from .stage_ui import Stage32x10
from .ui_theme import UI_FONTS


DESIGN_WIDTH = 1280
DESIGN_HEIGHT = 800
STAGE_WIDTH = 2560
FONT_NAMES = UI_FONTS


class RhythmWindow(arcade.Window):
    """承载 RhythmApp 控制器；run 返回本轮统计，close 可以重复调用。"""

    def __init__(self, controller, visible=True, *, stage=False, stage_output=None,
                 fullscreen=False, screen=None, audience=False):
        self.controller = controller
        self._closed_once = False
        self._window_ready = False
        self._held_keys = set()
        self._texts = {}
        self._text_sources = {}
        self._buttons = []
        self._settings = None
        self._stage_mode = stage
        self._projector_output = stage and stage_output != "native"
        self._lang_button = (2200, 42, 80, 54) if stage else (1056, 28, 60, 40)
        self._settings_button = (2296, 42, 176, 54) if stage else (1128, 28, 104, 40)
        self._camera = None
        self._scale = 1.0
        self._offset_x = 0.0
        self._offset_y = 0.0
        self._run_started = False
        self._demo_seconds = None
        self._screenshot = None
        self._started_at = None
        self._next_flush = perf_counter() + 1
        try:
            if audience and not stage:
                raise ValueError("audience 观众视图需要启用舞台模式")
            if stage_output is not None and (not stage or stage_output not in ("projector", "native")):
                raise ValueError("stage_output 需要启用舞台模式，并选择 projector 或 native")
            output = None
            if screen is not None:
                if not fullscreen:
                    raise ValueError("screen 需要配合 fullscreen")
                screens = arcade.get_screens()
                if not isinstance(screen, int) or not 0 <= screen < len(screens):
                    raise ValueError(f"输出屏编号 {screen} 无效；可用范围为 0～{len(screens) - 1}")
                output = screens[screen]
            width = controller.config.width
            height = controller.config.height
            if stage and not self._projector_output:
                height = max(1, round(width * DESIGN_HEIGHT / STAGE_WIDTH))
            super().__init__(
                width,
                height,
                "Rhythm Hotpot · 节奏火锅",
                fullscreen=fullscreen,
                screen=output,
                resizable=True,
                visible=visible,
                update_rate=1 / 120,
                draw_rate=1 / 60,
                vsync=False,
                enable_polling=False,
            )
            self._window_ready = True
            self.background_color = BG
            self._camera = arcade.Camera2D(
                position=(0, 0),
                projection=arcade.LRBT(0, self.width, 0, self.height),
                window=self,
            )
            self._resize_layout(self.width, self.height)
            if stage:
                self._buttons = [
                    ((80, 688, 144, 58), "播放", "start", True),
                    ((240, 688, 144, 58), "暂停", "toggle_pause", False),
                    ((400, 688, 144, 58), "重置", "reset_round", False),
                ]
                self.stage = Stage32x10(self)
                self.stage.audience_view = audience
            else:
                self._buttons = [
                    ((40, 730, 112, 44), "播放", "start", True),
                    ((164, 730, 112, 44), "暂停", "toggle_pause", False),
                    ((288, 730, 112, 44), "重置", "reset_round", False),
                ]
                self.stage = LauncherStage(self)
        except Exception:
            self.close()
            raise

    def _resize_layout(self, width, height):
        width, height = max(width, 1), max(height, 1)
        # 先在观众最终看到的画幅中排版，再由相机将整帧映射到投屏信号。
        # 字形、线宽、粒子和设置页也经过同一次水平变换。
        projection_width = height * STAGE_WIDTH / DESIGN_HEIGHT if self._projector_output else width
        self._output_scale_x = width / projection_width
        self._design_width = STAGE_WIDTH if self._stage_mode and self._settings is None else DESIGN_WIDTH
        self._scale = min(projection_width / self._design_width, height / DESIGN_HEIGHT)
        self._offset_x = (projection_width - self._design_width * self._scale) / 2
        self._offset_y = (height - DESIGN_HEIGHT * self._scale) / 2
        if self._camera is not None:
            self._camera.projection = arcade.LRBT(0, projection_width, 0, height)
            # Arcade 默认 framebuffer 会自行乘 Retina 像素比例；这里用逻辑尺寸，
            # 否则视口被二次放大，标题和右侧内容会落在实际屏幕之外。
            self._camera.viewport = arcade.LBWH(0, 0, width, height)
            if self._stage_mode:
                # 在非目标比例输出时也让飞散的彩纸和设置页装饰止于画幅边界。
                left = round(self._offset_x * self._output_scale_x)
                right = round((self._offset_x + self._design_width * self._scale) * self._output_scale_x)
                self._camera.scissor = arcade.LBWH(left, self._offset_y, right - left,
                                                   DESIGN_HEIGHT * self._scale)

    def on_resize(self, width, height):
        self._resize_layout(width, height)

    def _point(self, x, y):
        """将左上原点的设计坐标转为相机投影坐标。"""
        return (
            self._offset_x + x * self._scale,
            self._offset_y + (DESIGN_HEIGHT - y) * self._scale,
        )

    def _line(self, x1, y1, x2, y2, color, width=1):
        arcade.draw_line(*self._point(x1, y1), *self._point(x2, y2), color, width * self._scale)

    def _circle(self, x, y, radius, color):
        arcade.draw_circle_filled(*self._point(x, y), radius * self._scale, color, num_segments=32)

    def _rounded_fill(self, rect, color, radius):
        x, y, width, height = rect
        radius = max(0, min(radius, width / 2, height / 2))
        left, bottom = self._point(x, y + height)
        scale = self._scale
        if radius == 0:
            arcade.draw_lbwh_rectangle_filled(left, bottom, width * scale, height * scale, color)
            return
        arcade.draw_lbwh_rectangle_filled(
            left + radius * scale, bottom, (width - 2 * radius) * scale, height * scale, color
        )
        arcade.draw_lbwh_rectangle_filled(
            left, bottom + radius * scale, width * scale, (height - 2 * radius) * scale, color
        )
        for cx in (x + radius, x + width - radius):
            for cy in (y + radius, y + height - radius):
                self._circle(cx, cy, radius, color)

    def _card(self, rect, color=PANEL, radius=0, border=LINE):
        if border is not None:
            self._rounded_fill(rect, border, radius)
            x, y, width, height = rect
            self._rounded_fill((x + 1, y + 1, width - 2, height - 2), color, max(radius - 1, 0))
        else:
            self._rounded_fill(rect, color, radius)

    def _text(self, key, value, x, y, size=20, color=TEXT, max_width=None, anchor_x="left",
              font_name=None, bold=False, anchor_y="top"):
        """按稳定位置缓存标签，仅在内容、字重、缩放或位置改变时更新。"""
        value = str(value)
        if len(color) > 3:
            color = (*color[:3], 255)
        px, py = self._point(x, y)
        font_size = size * 0.75 * self._scale  # 设计字号为像素；Text 字号单位为点。
        bold_flag = bool(bold)
        cache_key = key if (not bold_flag and anchor_y == "top") else (key, bold_flag, anchor_y)
        label = self._texts.get(cache_key)
        if label is None:
            kwargs = {
                "font_size": font_size,
                "font_name": font_name or FONT_NAMES,
                "anchor_x": anchor_x,
                "anchor_y": anchor_y,
            }
            if bold_flag:
                kwargs["bold"] = True
            label = arcade.Text("", px, py, color, **kwargs)
            self._texts[cache_key] = label
        label.x, label.y = px, py
        if label.font_size != font_size:
            label.font_size = font_size
        if label.color != color:
            label.color = color
        source = (value, font_size, max_width, bold_flag)
        if self._text_sources.get(cache_key) != source:
            label.text = value
            if max_width is not None:
                truncated = value
                while truncated and label.content_width > max_width * self._scale:
                    truncated = truncated[:-1]
                    label.text = truncated + "…"
            self._text_sources[cache_key] = source
        label.draw()

    def on_draw(self):
        if self._closed_once:
            return
        if self._settings is not None:
            self.background_color = NIGHT if self._stage_mode else BG
            self.clear()
            self._camera.use()
            if self._stage_mode:
                self._card((0, 0, DESIGN_WIDTH, DESIGN_HEIGHT), PANEL, border=None)
            else:
                self.stage.draw_settings_backdrop()
            self._settings.draw()
            return
        self.background_color = NIGHT
        self.clear()
        self._camera.use()
        self.stage.draw()

    def _audience_view(self):
        return self._stage_mode and getattr(self.stage, "audience_view", False)

    def _game_buttons(self):
        app = self.controller
        started = getattr(app, "round_started", app.session.entry_time is not None)
        return [button for button in self._buttons
                if not (button[2] == "toggle_pause" and not (app.desired_playing or app.paused))
                and not (button[2] == "reset_round" and not started)]

    def on_key_press(self, symbol, modifiers):
        host_time = perf_counter()
        if self._closed_once or symbol in self._held_keys:
            return
        self._held_keys.add(symbol)
        if symbol == arcade.key.F2:
            toggle_language()
            return
        if self._settings is not None:
            self._settings.key_press(symbol, modifiers, host_time)
            return
        app = self.controller
        if symbol == arcade.key.TAB and self._stage_mode:
            # 观众视图只隐藏操作信息；所有快捷键在两种视图下都可用。
            self.stage.audience_view = not self.stage.audience_view
            return
        if symbol == arcade.key.F1:
            self.open_settings()
        elif symbol in (arcade.key.SPACE, arcade.key.A):
            app.clap(host_time=host_time)
        elif symbol == arcade.key.J:
            app.clap(host_time=host_time, player=0)
        elif symbol == arcade.key.K and getattr(app, "player_count", 1) >= 2:
            app.clap(host_time=host_time, player=1)
        elif symbol == arcade.key.L and getattr(app, "player_count", 1) >= 3:
            app.clap(host_time=host_time, player=2)
        elif symbol in (arcade.key.ENTER, arcade.key.NUM_ENTER):
            if app.paused:
                app.toggle_pause()
            elif not app.desired_playing:
                app.start()
        elif symbol == arcade.key.R:
            app.reset_round()
        elif symbol == arcade.key.P:
            app.toggle_pause()
        elif symbol == arcade.key.S:
            app.stop()
        elif symbol == arcade.key.BACKSPACE:
            app.start()
        elif symbol == arcade.key.F5:
            app.reload()
        elif symbol == arcade.key.ESCAPE:
            self.close()

    def open_settings(self):
        if self._settings is None and self.controller.reload():
            self.controller.auto_input = False
            self._settings = SettingsPage(self)
            self._resize_layout(self.width, self.height)

    def close_settings(self, saved=False):
        if self._settings is not None and not self._settings.leave(saved):
            return
        self._settings = None
        self._resize_layout(self.width, self.height)

    def on_text(self, text):
        if self._settings is not None:
            self._settings.text(text)

    def on_key_release(self, symbol, modifiers):
        self._held_keys.discard(symbol)

    def on_deactivate(self):
        self._held_keys.clear()

    def on_mouse_press(self, x, y, button, modifiers):
        if self._closed_once or button != arcade.MOUSE_BUTTON_LEFT:
            return
        design_x = (x / self._output_scale_x - self._offset_x) / self._scale
        design_y = DESIGN_HEIGHT - (y - self._offset_y) / self._scale
        if not (0 <= design_x <= self._design_width and 0 <= design_y <= DESIGN_HEIGHT):
            return
        if self._settings is not None:
            self._settings.mouse_press(design_x, design_y)
            return
        if self._audience_view():
            return  # 观众视图不画按钮，也不响应点击
        lang_btn = getattr(self, "_lang_button", None)
        if lang_btn is not None:
            left, top, width, height = lang_btn
            if left <= design_x <= left + width and top <= design_y <= top + height:
                toggle_language()
                return
        left, top, width, height = self._settings_button
        if left <= design_x <= left + width and top <= design_y <= top + height:
            self.open_settings()
            return
        for (left, top, width, height), label, action, primary in self._game_buttons():
            if left <= design_x <= left + width and top <= design_y <= top + height:
                getattr(self.controller, action)()
                break

    def on_update(self, delta_time):
        if self._closed_once:
            return
        app = self.controller
        if self._settings is None and app.auto_input and app.desired_playing:
            app.inject_due_targets()
        calibration_inputs = app.update()
        if self._settings is None:
            self.stage.update(delta_time)
        if self._settings is not None:
            for event in calibration_inputs:
                self._settings.tap(event.host_time, event.music_time, play_sound=False,
                                   source=event.source, settled=True)
            self._settings.update()
        now = perf_counter()
        if now >= self._next_flush:
            app.log.flush()
            self._next_flush = now + 1
        if self._demo_seconds is not None and now - self._started_at >= self._demo_seconds:
            try:
                if self._screenshot is not None:
                    self.switch_to()
                    self.on_draw()
                    self._screenshot.parent.mkdir(parents=True, exist_ok=True)
                    # 舞台截图记录观众看到的颜色；桌面截图沿用 RGBA 格式。
                    from PIL import Image, ImageOps
                    size = self.get_framebuffer_size()
                    mode, channels = ("RGB", 3) if self._stage_mode else ("RGBA", 4)
                    pixels = self.ctx.screen.read(viewport=(0, 0, *size), components=channels)
                    ImageOps.flip(Image.frombytes(mode, size, pixels)).save(self._screenshot)
            finally:
                self.close()

    def _stats(self):
        app = self.controller
        if getattr(app, "player_count", 1) <= 1:
            return {
                "hits": app.session.hits,
                "misses": app.session.misses,
                "mistakes": app.session.mistakes,
                "failed": app.session.failed,
                "accuracy": app.session.accuracy,
                "underruns": app.engine.underruns,
                "log": str(app.log_path),
            }
        players = [
            {
                "player": slot.index,
                "name": slot.name,
                "hits": slot.session.hits,
                "misses": slot.session.misses,
                "mistakes": slot.session.mistakes,
                "failed": slot.session.failed,
                "accuracy": slot.session.accuracy,
            }
            for slot in app.players
        ]
        hits = sum(item["hits"] for item in players)
        misses = sum(item["misses"] for item in players)
        mistakes = sum(item["mistakes"] for item in players)
        return {
            "hits": hits,
            "misses": misses,
            "mistakes": mistakes,
            "failed": app.round_all_failed,
            "accuracy": hits / (hits + mistakes) if (hits + mistakes) else None,
            "underruns": app.engine.underruns,
            "log": str(app.log_path),
            "players": players,
        }

    def run(self, demo_seconds=None, screenshot=None):
        """运行原生事件循环；自动验证到时可保存真实窗口 framebuffer PNG。"""
        if self._run_started:
            raise RuntimeError("同一窗口不能重复运行事件循环")
        if self._closed_once:
            return self._stats()
        if demo_seconds is not None and (not math.isfinite(demo_seconds) or demo_seconds <= 0):
            raise ValueError("demo_seconds 必须为有限正数")
        if screenshot is not None and demo_seconds is None:
            raise ValueError("自动截图需要指定 demo_seconds")
        self._run_started = True
        self._demo_seconds = demo_seconds
        self._screenshot = Path(screenshot) if screenshot is not None else None
        self._started_at = perf_counter()
        self._next_flush = self._started_at + 1
        try:
            if demo_seconds is not None:
                self.controller.auto_input = True
                self.controller.start()
            arcade.run()
            return self._stats()
        finally:
            self.close()

    def on_close(self):
        self.close()

    def close(self):
        """退出、外部关闭及异常路径共用一次资源清理。"""
        if self._closed_once:
            return
        self._closed_once = True
        self._held_keys.clear()
        try:
            self.controller.close()
        finally:
            if self._window_ready:
                super().close()
