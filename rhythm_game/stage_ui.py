"""32:10 演出画面。锅、食材和谱面沿用发射台的音乐时钟与判定事件。"""

import math

from .hotpot_ui import CORAL, CREAM, CREAM_2, GOLD, JADE, MINT, MUTED, NIGHT, mix
from .launcher_ui import LauncherStage
from .presentation import preparation_indicator


SEAM = (100, 58, 53)
PAPER = (41, 22, 27)
OPERATOR_ERRORS = {"配置未加载", "设置未应用", "设置未保存", "音频设备无法停止",
                   "音频设备无法打开", "音频输出已中断"}


class Stage32x10(LauncherStage):
    """2560 × 800 逻辑画布，左侧记分，中间接锅，右侧读谱。"""

    pot_x = 752
    launch_x = 1060
    belt_right = 2472
    food_scale = 1.45
    notation_scale = 1.4
    clip_belt = True

    def _draw_background(self):
        self._rect((0, 0, 2560, 800), NIGHT)
        self._rect((0, 116, 2560, 530), PAPER)
        # 灶火的同心光晕只占锅后方，谱面保持低对比背景。
        for diameter in range(480, 160, -32):
            warmth = (480 - diameter) / 400
            self._ellipse(self.pot_x, 461, diameter, diameter * .76,
                          mix((48, 25, 29), (111, 49, 36), warmth))
        for x, y, _, _, size, color in self._embers:
            if 132 < y < 631:
                self.w._circle(80 + x * 1.92, y, size, (*color, 82))
        for y in (116, 646):
            self._line(80, y, self.belt_right, y, SEAM, 2)
        self._line(464, 162, 464, 602, SEAM, 2)

    def _draw_header(self):
        # 用锅与双筷作曲目标志，线条与游戏里的发射臂呼应。
        self._ellipse(110, 77, 60, 21, CORAL)
        self._rect((80, 65, 60, 12), CORAL)
        self._line(84, 59, 137, 59, CREAM, 3)
        self._line(108, 54, 138, 30, GOLD, 4)
        self._line(122, 54, 149, 36, GOLD, 4)
        self._text("stage-title", "节奏火锅", 168, 24, 56, CREAM)
        config = self.w.controller.config
        self._text("stage-track", config.music_path.stem, self.launch_x, 43, 33, CREAM_2,
                   max_width=920)
        self._text("stage-bpm", f"{config.bpm:g} BPM", 2228, 45, 30, GOLD,
                   anchor_x="right")
        self._button(self.w._settings_button, "设置", "settings")

    def _button(self, rect, label, key, primary=False):
        left, top, width, height = rect
        self._pill(rect, CORAL if primary else PAPER, CORAL if primary else SEAM, radius=14)
        self._text(("stage-button", key), label, left + width / 2, top + (height - 32) / 2,
                   24, NIGHT if primary else CREAM_2, anchor_x="center")

    def _draw_stats_card(self):
        session = self.w.controller.session
        indicator = preparation_indicator(session, self._position)
        if indicator:
            self._text("stage-count-label", "预备倒数", 80, 155, 30, CREAM_2)
            self._text("stage-count", indicator.remaining, 76, 193, 96, GOLD)
            self._line(80, 335, 414, 335, SEAM, 2)
            self._text("stage-prep-action", "每一拍都拍手", 80, 365, 32, CREAM)
            self._text("stage-prep-score", "预备拍不计分", 80, 428, 26, MUTED)
            return
        self._text("stage-combo-label", "连击", 80, 155, 30, CREAM_2)
        self._text("stage-combo", f"×{self._combo}", 76, 193, 96, GOLD, max_width=352)
        self._line(80, 335, 414, 335, SEAM, 2)
        accuracy = f"{session.accuracy:.0%}" if session.accuracy is not None else "—"
        for row, (label, value) in enumerate((
            ("命中", session.hits), ("漏拍", session.misses),
            ("错误", session.mistakes), ("正确率", accuracy),
        )):
            y = 363 + row * 60
            self._text(("stage-stat", row), label, 80, y, 26, MUTED)
            self._text(("stage-value", row), str(value), 414, y - 5, 34, CREAM,
                       anchor_x="right", max_width=206)

    def _draw_feedback(self):
        app = self.w.controller
        session = app.session
        title, detail, color = app.feedback
        if app.paused or session.finished or title in OPERATOR_ERRORS:
            return
        size = 48
        if not app.desired_playing:
            if title in ("准备就绪", "当前未播放"):
                title, detail, color = "准备就绪", "按 Enter 播放音乐", CREAM
        elif session.entry_time is None and title == "等待启动拍手":
            title, color = "等待拍手", GOLD
            if not session.start_rejection:
                detail = "音乐进入首拍后，拍手加入"
        elif session.entry_time is not None:
            content = self._feedback_content()
            if content is None:
                return
            title, detail, color, age = content
            size += 6 * math.exp(-age * 12)
        self._text("stage-feedback", title, self.pot_x, 153, size, color,
                   anchor_x="center", max_width=512)
        self._text("stage-detail", detail, self.pot_x, 224, 22, MUTED,
                   anchor_x="center", max_width=506)

    def _draw_status_strip(self):
        """阶段、预备灯与时间线使用同一音乐位置。"""
        app = self.w.controller
        session = app.session
        phase = session.phase_at(self._position)
        indicator = preparation_indicator(session, self._position)
        if indicator is not None:
            caption = "预备跟拍"
            for index, light in enumerate(indicator.lights):
                color = (JADE if light in ("hit", "current_hit")
                         else GOLD if light == "current" else SEAM)
                self.w._circle(self.launch_x + 240 + index * 32, 171, 9, color)
        elif phase == "playing":
            bar = self._top[0].bar if self._top else 1
            caption = f"第 {bar} / {session.round_game_bars} 小节"
        else:
            caption = {"lead_in": "即将预备", "failed": "本轮结束",
                       "completed": "本轮完成", "waiting": "谱面预览"}[phase]
        self._text("stage-phase", caption, self.launch_x, 146, 33, CREAM_2)

    def _draw_belt_labels(self, session, position):
        # 连接谱面与带面上的同一个时刻，远处也能找到拍掌位置。
        for y in range(282, self._belt_rect[1] + 30, 16):
            self._line(self.launch_x, y, self.launch_x, y + 7, GOLD, 3)
        self._text("stage-lane-hint", "食材到金线时拍手", self.launch_x, 540, 32, GOLD)
        self._text("stage-rest-hint", "休止符处停拍", self.belt_right, 547, 25, MUTED,
                   anchor_x="right")

    def _draw_footer(self):
        app = self.w.controller
        for rect, label, action, primary in self.w._game_buttons():
            if action == "start" and (app.desired_playing or app.paused):
                label = "重播"
            elif action == "toggle_pause" and app.paused:
                label = "继续"
            self._button(rect, label, action, primary)
        self._text("stage-keys", "A / 空格　拍手", self.launch_x, 697, 26, CREAM_2)
        source = app.clap_input
        status, color = ("键盘输入", MUTED) if source is None else {
            "connected": ("Joy-Con 已连接", JADE), "waiting": ("等待 Joy-Con", GOLD),
            "starting": ("Joy-Con 连接中", GOLD), "error": ("Joy-Con 异常", CORAL),
            "stopped": ("Joy-Con 已停止", MUTED),
        }.get(source.status, ("Joy-Con 状态未知", MUTED))
        self._text("stage-input", status, self.belt_right, 698, 25, color, anchor_x="right")

    def _draw_overlays(self):
        app = self.w.controller
        session = app.session
        if app.feedback[0] in OPERATOR_ERRORS:
            title, detail, _ = app.feedback
            color = CORAL
        elif app.paused:
            title, detail, color = "已暂停", "按 P 或点「继续」", GOLD
        elif session.finished:
            title, color = ("本轮失败", CORAL) if session.failed else ("本轮完成", MINT)
            replay = (session.failed or not app.desired_playing
                      or session.start_rejection == "insufficient_music")
            detail = "按 Backspace 重新播放" if replay else "拍手再来"
        else:
            return
        # 仅覆盖锅与发射台，成绩、设置与恢复按钮在终态仍可见。
        self._rect((482, 118, 2078, 526), (16, 8, 13, 212))
        center = (482 + self.belt_right) / 2
        self._text("stage-overlay", title, center, 271, 78, color, anchor_x="center")
        self._text("stage-overlay-detail", detail, center, 395, 34, CREAM,
                   anchor_x="center", max_width=1880)
