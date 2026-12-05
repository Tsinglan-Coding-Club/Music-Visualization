"""32:10 演出画面：上方节拍框谱面，下方同一时间轴的食材传送带，锅在左下接住食材。

锅、食材飞行与判定事件沿用发射台的音乐时钟与回调；本类只改变布局与样式。
"""

import math

from .configuration import music_display_title
from .i18n import (
    joycon_status, player_display_name, player_short_tag, resolve_language,
    stage_detail, stage_label, t, track_display_title,
    translate_operator_error, translate_start_rejection,
)
from .beat_lane import (
    HEAD_W, PLAYER_COLORS, PLAYER_KEY_HINTS, PLAYER_SHORT_LABELS,
    beam_groups, build_beat_boxes, note_beats,
)
from .hotpot_ui import (
    BROTH, CORAL, CREAM, CREAM_2, CREAM_3, GOLD, JADE, MINT, MUTED, NIGHT, NIGHT_3, mix,
)
from .launcher_ui import (
    BELT_RECT, BROTH_RX, BROTH_RY, PERFECT_RX, PERFECT_RY, POT_R,
    LauncherStage, RowSpec,
)
from .presentation import preparation_indicator
from .ui_theme import draw_lang_icon_button

SEAM = (100, 58, 53)
PAPER = (41, 22, 27)
BOX_FILL = (54, 29, 33)
BOX_FILL_HI = (72, 38, 38)
# 舞台统一使用中文判定反馈；桌面模式仍沿用基类的英文标签。
STAGE_LABELS = {
    "PERFECT!": "完美", "HIT!": "命中", "MISS": "漏拍", "EARLY": "早了", "LATE": "晚了",
    "DUPLICATE": "多拍了", "PREP HIT!": "预备 ✓", "PREP": "预备", "PREP AGAIN": "多拍了",
    "LET'S COOK!": "开锅！", "READY": "准备", "SUCCESS!": "完成", "FAILED": "再来一次",
    "PAUSED": "已暂停", "READY TO COOK": "准备就绪", "FINISHED": "播放结束",
    "STOPPED": "已停止", "GO!": "开始！",
}
STAGE_DETAILS = {"ON BEAT": "正拍", "MISSED · DROPPED": "", "MISSED": ""}
OPERATOR_ERRORS = {"配置未加载", "设置未应用", "设置未保存", "音频设备无法停止",
                   "音频设备无法打开", "音频输出已中断"}

# 节拍框（设计坐标，y 向下）；下方传送带沿用 BELT_RECT 的纵向位置。
HEADER_Y = 100
LANE_LEFT = 920          # 已过判定线的拍框淡出到这里
LANE_TOP = 150
LANE_H = 190
LANE_BOTTOM = LANE_TOP + LANE_H
HEAD_Y = LANE_TOP + 136  # 符头中心
REST_Y = LANE_TOP + 92
DURATION_Y = LANE_BOTTOM - 20
BOX_LEAD = HEAD_W * .5 + 20   # 拍框左缘到该拍起点符头中心的距离
BOX_GAP = 14
BOX_RADIUS = 16


class Stage32x10(LauncherStage):
    """2560 × 800 逻辑画布：左侧记分，左下火锅，右侧上谱面、下传送带（多人时为多行）。"""

    pot_x = 700
    pot_y = 486
    pot_scale = .9
    launch_x = 1060
    belt_right = 2472
    food_scale = 1.45
    notation_scale = 1.4
    clip_belt = True
    belt_notation = False
    # 观众视图隐藏操作按钮、按键提示、毫秒误差与次要统计；Tab 在两种视图间切换。
    audience_view = False

    def __init__(self, window):
        super().__init__(window)
        self._box_flash = {}
        self._target_box = {}

    # ---------- 通用 ----------

    def _frame(self, rect, fill, border, width=2.0, radius=BOX_RADIUS):
        x, y, w, h = rect
        if w <= 2 * width or h <= 2 * width:
            return
        self.w._rounded_fill(rect, border, radius)
        self.w._rounded_fill((x + width, y + width, w - 2 * width, h - 2 * width), fill,
                             max(0, radius - width))

    # ---------- 背景与页眉 ----------

    def _draw_background(self):
        self._rect((0, 0, 2560, 800), NIGHT)
        self._rect((0, HEADER_Y, 2560, 646 - HEADER_Y), PAPER)
        # 锅后方的暖光：细步长同心椭圆，避免明显色阶。
        for diameter in range(520, 180, -8):
            warmth = ((520 - diameter) / 340) ** 1.6
            self._ellipse(self.pot_x, self.pot_y, diameter, diameter * .6,
                          mix(PAPER, (104, 44, 34), warmth))
        for x, y, _, _, size, color in self._embers:
            if HEADER_Y + 16 < y < 631:
                self.w._circle(80 + x * 1.92, y, size * .8, (*color, 70))
        for y in (HEADER_Y, 646):
            self._line(80, y, self.belt_right, y, SEAM, 2)
        progress = self._round_progress()
        if progress > 0:
            # 页眉下缘兼作本轮进度条，代替“第 n / 总数 小节”中的总数。
            self.w._rounded_fill((80, HEADER_Y - 2, (self.belt_right - 80) * progress, 5), GOLD, 2)
        self._line(464, HEADER_Y + 46, 464, 602, SEAM, 2)

    def _round_progress(self):
        session = self.w.controller.session
        start, end = session.entry_time, session.round_end_time
        if start is None or end is None or end <= start:
            return 0.0
        return max(0.0, min(1.0, (self._position - start) / (end - start)))

    def _draw_header(self):
        lang = resolve_language(getattr(self, "w", None))
        # 用锅与菜刀作曲目标志，线条与游戏里的切菜刀呼应。
        self._ellipse(110, 70, 60, 21, CORAL)
        self._rect((80, 58, 60, 12), CORAL)
        self._line(84, 52, 137, 52, CREAM, 3)
        self._polygon(((98, 42), (112, 34), (115, 39), (101, 47)), GOLD)
        self._polygon(((112, 34), (144, 17), (153, 35), (121, 51)), CREAM)
        self._line(120, 49, 152, 33, GOLD, 2.5)
        self._text("stage-title", t("title", lang=lang), 168, 50, 48, CREAM,
                   anchor_y="center", bold=True)
        config = self.w.controller.config
        track_title = track_display_title(music_display_title(config), lang=lang)
        self._text("stage-track", f"♪  {track_title}", self.launch_x, 50, 28, CREAM_2,
                   anchor_y="center", max_width=860)
        bpm_right = self.belt_right if self.audience_view else 2176
        self._text("stage-bpm", f"{config.bpm:g} BPM", bpm_right, 50, 28, GOLD,
                   anchor_x="right", anchor_y="center", bold=True)
        if not self.audience_view:
            lang_btn = getattr(self.w, "_lang_button", None)
            if lang_btn is not None:
                draw_lang_icon_button(self, lang_btn, lang, dark=True, scale=1.35, key_prefix="stage-lang")
            self._button(self.w._settings_button, t("settings", lang=lang), "settings")

    def _button(self, rect, label, key, primary=False):
        left, top, width, height = rect
        self._pill(rect, CORAL if primary else PAPER, CORAL if primary else SEAM, radius=14)
        self._text(("stage-button", key), label, left + width / 2, top + height / 2,
                   24, NIGHT if primary else CREAM_2,
                   anchor_x="center", anchor_y="center", bold=True)

    # ---------- 记分 ----------

    def _draw_stats_card(self):
        lang = resolve_language(getattr(self, "w", None))
        session = self.w.controller.session
        indicator = preparation_indicator(session, self._position)
        if indicator:
            self._text("stage-count-label", t("get_ready", lang=lang), 80, 150, 30, CREAM_2, bold=True)
            self._text("stage-count", indicator.remaining, 76, 188, 96, GOLD, bold=True)
            self._line(80, 335, 414, 335, SEAM, 2)
            self._text("stage-prep-action", t("clap_every_beat", lang=lang), 80, 365, 32, CREAM,
                       bold=True, max_width=340)
            return
        self._text("stage-combo-label", t("combo", lang=lang), 80, 150, 30, CREAM_2, bold=True)
        pop = 1 + .12 * math.exp(-(self._now - self._combo_pop) * 10) if self._combo_pop else 1
        self._text("stage-combo", f"×{self._combo}", 76, 188, 96 * pop, GOLD, bold=True, max_width=352)
        self._line(80, 335, 414, 335, SEAM, 2)
        accuracy = f"{session.accuracy:.0%}" if session.accuracy is not None else "—"
        rows = (((t("accuracy", lang=lang), accuracy),) if self.audience_view else (
            (t("hits", lang=lang), session.hits),
            (t("misses", lang=lang), session.misses),
            (t("errors", lang=lang), session.mistakes),
            (t("accuracy", lang=lang), accuracy),
        ))
        for row, (label, value) in enumerate(rows):
            y = 363 + row * 60
            self._text(("stage-stat", row), label, 80, y, 26, MUTED)
            self._text(("stage-value", row), str(value), 414, y - 5, 34, CREAM,
                       anchor_x="right", max_width=206)

    # ---------- 节拍框谱面 ----------

    def _box_rect(self, box, belt_pos):
        left = self._belt_x(box.start, belt_pos) - BOX_LEAD
        right = self._belt_x(box.end, belt_pos) - BOX_LEAD - BOX_GAP
        return left, right

    def _lane_fade(self, left, right):
        fade = 1.0
        if right < self.launch_x:
            fade = (right - LANE_LEFT) / max(1.0, self.launch_x - LANE_LEFT)
        fade = min(fade, (self.belt_right - left) / 180)
        return max(0.0, min(1.0, fade))

    def _item_state(self, session, item, source):
        if source == "prep":
            return session.preparation_states.get(item.index)
        if source == "formal":
            return session.states.get(item.index)
        return None

    def _box_state(self, session, box):
        states = [self._item_state(session, item, source)
                  for item, source in box.notes + box.sustain]
        if session.entry_time is not None:
            states += [session.rest_states.get(rest.index) for rest in box.rests]
        states = [state for state in states if state is not None]
        if not states:
            return None
        return "miss" if "miss" in states else "hit"

    def _draw_stage_waiting_lane(self, app, session):
        lang = resolve_language(getattr(self, "w", None))
        playing = getattr(app, "desired_playing", False)
        rect = (self.launch_x, LANE_TOP, self.belt_right - self.launch_x, LANE_H)
        cx = (self.launch_x + self.belt_right) / 2
        self._frame(rect, BOX_FILL, GOLD if playing else SEAM, 3.0 if playing else 2.0)
        if not playing:
            title = t("ready_to_play", lang=lang)
            sub = t("wait_for_music", lang=lang) if self.audience_view else t("enter_to_play", lang=lang)
            title_color, sub_color = CREAM, MUTED
        else:
            title = t("waiting_clap", lang=lang)
            if self.audience_view:
                sub = t("clap_hint_audience", lang=lang)
            elif getattr(session, "start_rejection", None):
                sub = translate_start_rejection(session.start_rejection, app.feedback[1], lang=lang)
            else:
                sub = t("clap_hint_stage_playing", lang=lang)
            title_color, sub_color = GOLD, CREAM_2
        self._text("stage-wait-title", title, cx, LANE_TOP + 36, 42, title_color,
                   anchor_x="center", max_width=self.belt_right - self.launch_x - 80)
        self._text("stage-wait-sub", sub, cx, LANE_TOP + 106, 24, sub_color,
                   anchor_x="center", max_width=self.belt_right - self.launch_x - 80)

    def _draw_beat_lane(self, app, position):
        session = app.session
        if session.entry_time is None:
            self._target_box = {}
            self._draw_stage_waiting_lane(app, session)
            return
        events, rests, chart = self._timeline(app, position)
        belt_pos = self._belt_position(app, position, chart)
        span_left = belt_pos - (self.launch_x - LANE_LEFT + BOX_LEAD) / self._speed
        span_right = belt_pos + (self.belt_right + BOX_LEAD - self.launch_x) / self._speed
        boxes = build_beat_boxes(events, rests, chart, span_left, span_right)
        self._target_box = {(source, item.index): box.beat
                            for box in boxes for item, source in box.notes}
        preview = session.entry_time is None
        for box in boxes:
            self._draw_beat_box(session, box, belt_pos, chart, preview)
        self._draw_judgment_line()

    def _draw_beat_box(self, session, box, belt_pos, chart, preview):
        left, right = self._box_rect(box, belt_pos)
        if right < LANE_LEFT or left > self.belt_right:
            return
        clipped_left, clipped_right = max(left, LANE_LEFT), min(right, self.belt_right)
        fade = self._lane_fade(left, right) * (.66 if preview else 1.0)
        if fade <= 0.02 or clipped_right - clipped_left < 24:
            return

        def ink(color, amount=1.0):
            return mix(PAPER, color, fade * amount)

        rect = (clipped_left, LANE_TOP, clipped_right - clipped_left, LANE_H)
        if not box.has_content:
            self._frame(rect, PAPER, ink(SEAM, .6), 2)
            return
        current = left <= self.launch_x <= right + BOX_GAP and not preview
        state = self._box_state(session, box)
        flash = math.exp(-max(0.0, self._now - self._box_flash.get(box.beat, -10)) * 6)
        fill, border, note, width = BOX_FILL, SEAM, CREAM, 2.0
        if state == "hit":
            fill, border, note = mix(BOX_FILL, JADE, .16 + .24 * flash), mix(SEAM, JADE, .75), MINT
        elif state == "miss":
            fill, border, note = mix(BOX_FILL, CORAL, .18 + .24 * flash), CORAL, CREAM_3
        elif current:
            fill, border, width = BOX_FILL_HI, GOLD, 3.5
        self._frame(rect, ink(fill), ink(border), width)
        box_fill = ink(fill)
        if box.downbeat and left - BOX_GAP / 2 > LANE_LEFT:
            self._line(left - BOX_GAP / 2 - 1, LANE_TOP - 10, left - BOX_GAP / 2 - 1,
                       LANE_BOTTOM + 10, ink(CREAM_3, .7), 2)
        label = box.bar_label
        if label is not None and left > LANE_LEFT:
            self._text(("lane-bar", box.beat), label, left + 14, LANE_TOP + 10, 22, ink(MUTED))
        if any(source == "prep" for _, source in box.notes) and left >= LANE_LEFT:
            self.w._circle(left + 20, LANE_TOP + 20, 6, ink(JADE))
        visible = lambda x: clipped_left + 4 <= x <= clipped_right - 24
        self._draw_durations(session, box, belt_pos, chart, clipped_left, clipped_right, ink, note)
        beams = beam_groups(box)
        beamed = {(item.index, source) for group in beams for item, source in group}
        for item, source in box.notes:
            x = self._belt_x(item.time, belt_pos)
            if visible(x):
                item_state = self._item_state(session, item, source)
                color = MINT if item_state == "hit" else CORAL if item_state == "miss" else note
                self.draw_note(item, x, HEAD_Y, ink(color), box_fill,
                               beamed=(item.index, source) in beamed)
        for group in beams:
            xs = [self._belt_x(item.time, belt_pos) for item, _ in group]
            if all(visible(x) for x in xs):
                self.draw_beam(group, xs, HEAD_Y, ink(note))
        for rest in box.rests:
            x = self._belt_x(rest.time, belt_pos) + 6
            if visible(x):
                rest_state = session.rest_states.get(rest.index) if not preview else None
                self.draw_rest(rest, x, REST_Y, 92, ink(CORAL if rest_state == "miss" else note, .9))

    def _draw_durations(self, session, box, belt_pos, chart, left, right, ink, note):
        """每个音符下方一条细时值条，长音延续进后面的拍框。"""
        for item, source in box.notes + box.sustain:
            start = self._belt_x(item.time, belt_pos)
            end = self._belt_x(item.time + note_beats(item) * chart.beat_seconds, belt_pos) - 16
            x1, x2 = max(start, left + 12), min(end, right - 12)
            if x2 - x1 < 6:
                continue
            state = self._item_state(session, item, source)
            color = MINT if state == "hit" else CORAL if state == "miss" else GOLD
            self.w._rounded_fill((x1, DURATION_Y - 3, x2 - x1, 6), ink(color, .45), 3)

    def _draw_judgment_line(self):
        flick = math.exp(-max(0.0, self._now - self._flick_at) * 8)
        color = mix(GOLD, CREAM, .5 * flick)
        x, top, bottom = self.launch_x, LANE_TOP - 16, LANE_BOTTOM + 8
        self._bar(x - 2.5 - flick, x + 2.5 + flick, top, bottom - top, color)
        self._polygon(((x - 11, top - 12), (x + 11, top - 12), (x, top)), color)

    def _draw_belt_labels(self, session, position):
        lang = resolve_language(getattr(self, "w", None))
        if session.entry_time is None:
            if not self.audience_view:
                self._text("stage-lane-hint", t("waiting_strip_hint", lang=lang),
                           self.launch_x, 532, 26, MUTED, max_width=1300)
            return
        # 连接谱面与带面上的同一个时刻：符头、金线与食材在同一竖线上。
        for y in range(LANE_BOTTOM + 14, BELT_RECT[1] + 30, 14):
            self._line(self.launch_x, y, self.launch_x, y + 7, GOLD, 3)
        self._text("stage-lane-hint", t("lane_hint", lang=lang), self.launch_x, 532, 30, GOLD)
        self._text("stage-rest-hint", t("rest_hint", lang=lang), self.belt_right, 538, 24, MUTED,
                   anchor_x="right")

    # ---------- 锅 ----------

    def _draw_pot(self):
        k = self.pot_scale
        cx, cy, r = self.pot_x, self.pot_y, POT_R * k
        # 灶台与火
        self.w._rounded_fill((cx - 150 * k, cy + r * .7, 300 * k, 44 * k), NIGHT_3, 16)
        base_y = cy + r * .7 + 34 * k
        for index, (offset, width, height, outer, phase) in enumerate((
            (-70, 32, 62, CORAL, .2), (-35, 38, 78, GOLD, 1.1), (0, 44, 92, CORAL, 2.4),
            (38, 36, 72, GOLD, 3.3), (72, 30, 58, CORAL, 4.1),
        )):
            sway = math.sin(self._now * 5.5 + phase) * (3 if index % 2 else 2)
            x = cx + offset * k + sway
            w, h = width * k, height * k
            self._ellipse(x, base_y - h * .2, w, h * .72, outer)
            self._ellipse(x + sway * .25, base_y - h * .38, w * .44, h * .42,
                          GOLD if outer == CORAL else CREAM_2)
        # 锅体：外影、铜色锅沿、内壁
        self._ellipse(cx, cy + 16 * k, r * 2.06, r * 1.52, (52, 26, 26))
        self._ellipse(cx, cy, r * 2, r * 1.4, (110, 58, 44))
        self._ellipse(cx, cy - 3 * k, r * 1.98, r * 1.36, (134, 74, 52), outline=True)
        self._ellipse(cx, cy - 8 * k, r * 1.86, r * 1.24, (58, 30, 30))
        for side in (-1, 1):  # 双耳
            self.w._rounded_fill((cx + side * r * 1.0 - 16, cy - 12, 32, 20), (110, 58, 44), 9)
        # 红汤与靶心
        broth_cy = self._broth_cy
        self._ellipse(cx, broth_cy, BROTH_RX * 2 * k, BROTH_RY * 2 * k, BROTH)
        self._ellipse(cx - 22 * k, broth_cy - 16 * k, BROTH_RX * 1.1 * k, BROTH_RY * .68 * k,
                      (228, 92, 62))
        for index in range(7):  # 红油里的花椒与辣椒段
            ang = index * 2.4 + .6
            px = cx + math.cos(ang) * BROTH_RX * k * (.35 + .08 * (index % 3))
            py = broth_cy + math.sin(ang) * BROTH_RY * k * (.5 + .1 * (index % 2))
            self._ellipse(px, py, 9 if index % 2 else 6, 4 if index % 2 else 6,
                          (150, 30, 24) if index % 2 else (90, 40, 28))
        pulse = .5 + .5 * math.sin(self._now * 4)
        self._ellipse(cx, broth_cy, BROTH_RX * 1.34 * k, BROTH_RY * 1.34 * k, (*CREAM, 60),
                      outline=True)
        self._ellipse(cx, broth_cy, PERFECT_RX * 2 * k * (1 + .07 * pulse),
                      PERFECT_RY * 2 * k * (1 + .07 * pulse), (*GOLD, 210), outline=True)
        for item in self._landed:
            fade = 1 - (item.age / item.life) ** 2
            bob = math.sin(self._now * 2.2 + item.x * .05) * 2
            self._draw_food(
                item.kind, item.x, item.y + bob, item.size * .96,
                alpha=int(255 * fade),
                sliced=getattr(item, "sliced", True),
                angle=getattr(item, "angle", 0.0),
            )
        for splat in self._splats:
            fade = 1 - splat.age / splat.life
            for index in range(4):
                ang = splat.seed + index * 1.7
                rad = 6 + (index % 3) * 4
                self._ellipse(splat.x + math.cos(ang) * 8, splat.y + math.sin(ang) * 5,
                              rad, rad * .7, (*splat.color, int(200 * fade)))
        for index in range(4):
            travel = (self._now * 26 + index * 48) % 150
            sx = cx - 50 + index * 34 + math.sin(self._now * .6 + index * 1.5) * 12
            self._ellipse(sx, broth_cy - 70 * k - travel, 22 + index * 4, 10,
                          (255, 235, 210, int(26 * (1 - travel / 150))))

    def _on_hit(self, index, prep):
        super()._on_hit(index, prep)
        self._flash_box("prep" if prep else "formal", index)

    def _on_miss(self, index, prep):
        super()._on_miss(index, prep)
        self._flash_box("prep" if prep else "formal", index)

    def _flash_box(self, source, index):
        beat = self._target_box.get((source, index))
        if beat is not None:
            self._box_flash[beat] = self._now

    def _reset_visual(self, session):
        super()._reset_visual(session)
        self._box_flash.clear()

    # ---------- 反馈、状态、页脚 ----------

    def _draw_feedback(self):
        lang = resolve_language(getattr(self, "w", None))
        app = self.w.controller
        session = app.session
        title, detail, color = app.feedback
        if app.paused or session.finished or title in OPERATOR_ERRORS:
            return
        size = 48
        if not app.desired_playing:
            if title in ("准备就绪", "当前未播放"):
                title, detail, color = (
                    t("ready_to_play", lang=lang),
                    t("wait_for_music", lang=lang) if self.audience_view else t("enter_to_play_short", lang=lang),
                    CREAM,
                )
        elif session.entry_time is None and title == "等待启动拍手":
            title, color = t("waiting_clap_join", lang=lang), GOLD
            if not session.start_rejection:
                detail = ""
            else:
                detail = translate_start_rejection(session.start_rejection, detail, lang=lang)
        elif session.entry_time is not None:
            content = self._feedback_content()
            if content is None:
                return
            title, detail, color, age = content
            title = stage_label(title, lang=lang)
            detail = stage_detail(detail, lang=lang)
            # 弹出 15%，0.5 秒内回落。
            size *= 1 + .15 * math.exp(-age * 9)
        if self.audience_view:
            detail = ""
        self._text("stage-feedback", title, self.pot_x, 140, size, color,
                   anchor_x="center", bold=True, max_width=400)
        if detail:
            self._text("stage-detail", detail, self.pot_x, 208, 22, MUTED,
                       anchor_x="center", max_width=400)

    def _draw_status_strip(self):
        """阶段、预备灯与时间线使用同一音乐位置。"""
        lang = resolve_language(getattr(self, "w", None))
        app = self.w.controller
        session = app.session
        phase = session.phase_at(self._position)
        indicator = preparation_indicator(session, self._position)
        x = self.launch_x + 40
        if indicator is not None:
            caption = t("phase_prep", lang=lang)
            for index, light in enumerate(indicator.lights):
                color = (JADE if light in ("hit", "current_hit")
                         else GOLD if light == "current" else SEAM)
                self.w._circle(x + 90 + index * 30, 123, 8, color)
        elif phase == "playing":
            bar = self._top[0].bar if self._top else 1
            caption = t("bar_n", lang=lang, bar=bar)
        else:
            caption = {
                "lead_in": t("phase_ready", lang=lang),
                "failed": t("phase_ended", lang=lang),
                "completed": t("complete", lang=lang),
                "waiting": t("phase_ready", lang=lang),
            }[phase]
        self._text("stage-phase", caption, x, 108, 26, CREAM_2)

    def _draw_footer(self):
        if self.audience_view:
            return
        lang = resolve_language(getattr(self, "w", None))
        app = self.w.controller
        action_keys = {"start": "play", "toggle_pause": "pause", "reset_round": "reset"}
        for rect, label, action, primary in self.w._game_buttons():
            if action == "start" and (app.desired_playing or app.paused):
                label = t("replay", lang=lang)
            elif action == "toggle_pause" and app.paused:
                label = t("resume", lang=lang)
            else:
                label = t(action_keys.get(action, label), lang=lang)
            self._button(rect, label, action, primary)
        self._text("stage-keys", t("keys_stage_1p", lang=lang), self.launch_x, 697, 26, CREAM_2)
        source = app.clap_input
        status, token = joycon_status(source, lang=lang)
        color = {"JADE": JADE, "GOLD": GOLD, "CORAL": CORAL}.get(token, MUTED)
        self._text("stage-input", status, self.belt_right, 698, 25, color, anchor_x="right")
        self._text("stage-view-hint", t("tab_audience", lang=lang), self.belt_right - 420, 701, 22, MUTED,
                   anchor_x="right")

    def _draw_overlays(self):
        lang = resolve_language(getattr(self, "w", None))
        app = self.w.controller
        session = app.session
        if app.feedback[0] in OPERATOR_ERRORS:
            title, detail = translate_operator_error(app.feedback[0], app.feedback[1], lang=lang)
            color = CORAL
        elif app.paused:
            title, color = t("paused", lang=lang), GOLD
            detail = "" if self.audience_view else t("pause_hint", lang=lang)
        elif session.finished:
            title, color = ((t("try_again", lang=lang), CORAL) if session.failed
                            else (t("complete", lang=lang), MINT))
            replay = (session.failed or not app.desired_playing
                      or session.start_rejection == "insufficient_music")
            if not replay:
                detail = t("clap_next_round", lang=lang)
            else:
                detail = "" if self.audience_view else t("backspace_replay", lang=lang)
        else:
            return
        # 仅覆盖锅、谱面与传送带，成绩、设置与恢复按钮在终态仍可见。
        self._rect((482, HEADER_Y + 2, 2078, 542), (16, 8, 13, 212))
        center = (482 + self.belt_right) / 2
        self._text("stage-overlay", title, center, 271, 78, color, anchor_x="center", bold=True)
        if detail:
            self._text("stage-overlay-detail", detail, center, 395, 34, CREAM,
                       anchor_x="center", max_width=1880)

    def _lookahead_multiplier(self):
        app = self.w.controller
        if not self._is_multiplayer(app):
            return 1.0
        return 1.38 if len(self._player_slots(app)) == 2 else 1.85

    def _active_pot_center(self):
        if self._is_multiplayer(self.w.controller):
            return 648.0, 464.0
        return float(self.pot_x), float(self.pot_y)

    def _active_pot_scale(self):
        if self._is_multiplayer(self.w.controller):
            return 0.80
        return float(self.pot_scale)

    def _active_lane_bounds(self):
        if self._is_multiplayer(self.w.controller):
            return 964.0, 1084.0, 2480.0
        return float(LANE_LEFT), float(self.launch_x), float(self.belt_right)

    def _active_rows(self, count):
        if count <= 2:
            rows = []
            for idx in range(count):
                row_top = 132.0 + idx * 256.0
                box_h = 128.0
                belt_top = row_top + 136.0
                belt_h = 78.0
                rows.append(RowSpec(
                    index=idx, row_top=row_top, box_top=row_top, box_h=box_h,
                    head_y=row_top + 90.0, rest_y=row_top + 60.0, duration_y=row_top + 116.0,
                    belt_top=belt_top, belt_h=belt_h, belt_item_y=belt_top + belt_h / 2,
                    notation_scale=0.66, rest_size=60.0, food_scale=1.12,
                ))
            return tuple(rows)
        rows = []
        for idx in range(count):
            row_top = 114.0 + idx * 169.0
            box_h = 94.0
            belt_top = row_top + 99.0
            belt_h = 52.0
            rows.append(RowSpec(
                index=idx, row_top=row_top, box_top=row_top, box_h=box_h,
                head_y=row_top + 69.0, rest_y=row_top + 46.0, duration_y=row_top + 84.0,
                belt_top=belt_top, belt_h=belt_h, belt_item_y=belt_top + belt_h / 2,
                notation_scale=0.54, rest_size=48.0, food_scale=0.88,
            ))
        return tuple(rows)

    def _draw_multi_background(self, pot_x, pot_y):
        self._rect((0, 0, 2560, 800), NIGHT)
        self._rect((0, HEADER_Y, 2560, 646 - HEADER_Y), PAPER)
        for diameter in range(460, 160, -8):
            warmth = ((460 - diameter) / 300) ** 1.6
            self._ellipse(pot_x, pot_y, diameter, diameter * .6,
                          mix(PAPER, (104, 44, 34), warmth))
        for x, y, _, _, size, color in self._embers:
            if HEADER_Y + 16 < y < 631:
                self.w._circle(80 + x * 1.92, y, size * .8, (*color, 70))
        _, _, belt_right = self._active_lane_bounds()
        for y in (HEADER_Y, 646):
            self._line(64, y, belt_right, y, SEAM, 2)
        progress = self._round_progress()
        if progress > 0:
            self.w._rounded_fill((64, HEADER_Y - 2, (belt_right - 64) * progress, 5), GOLD, 2)
        self._line(456, HEADER_Y + 26, 456, 622, SEAM, 2)

    def _draw_multi_stats_card(self, slots, visuals):
        lang = resolve_language(getattr(self, "w", None))
        first_active = next((s for s in slots if not s.session.finished), slots[0])
        indicator = preparation_indicator(first_active.session, self._position)
        if indicator is not None:
            self._text("stage-mp-count-label", t("get_ready", lang=lang), 64, 122, 26, CREAM_2)
            self._text("stage-mp-count", indicator.remaining, 60, 158, 84, GOLD)
            self._text("stage-mp-prep-action", t("clap_every_beat", lang=lang), 64, 258, 24, CREAM,
                       max_width=360)
            self._line(64, 304, 438, 304, SEAM, 2)
            for slot in slots:
                accent = PLAYER_COLORS[slot.index % len(PLAYER_COLORS)]
                y = 324 + slot.index * 96
                self.w._rounded_fill((64, y, 376, 80), BOX_FILL, 14)
                self.w._rounded_fill((66, y + 8, 7, 64), accent, 3.5)
                pname = player_display_name(slot.name, slot.index, lang=lang)
                self._text(("stage-mp-prep-name", slot.index), pname, 86, y + 10, 24, CREAM)
                p_ind = preparation_indicator(slot.session, self._position)
                if p_ind is not None:
                    for idx, light in enumerate(p_ind.lights):
                        lcolor = (JADE if light in ("hit", "current_hit")
                                  else GOLD if light == "current" else SEAM)
                        self.w._circle(100 + idx * 30, y + 58, 7, lcolor)
            return

        card_x, card_w = 64, 376
        card_h = 152 if len(slots) == 3 else 220
        card_y0 = 114 if len(slots) == 3 else 136
        card_gap = 17 if len(slots) == 3 else 28
        for slot, vis in zip(slots, visuals):
            accent = PLAYER_COLORS[slot.index % len(PLAYER_COLORS)]
            cy = card_y0 + slot.index * (card_h + card_gap)
            border = CORAL if slot.session.failed else mix(SEAM, accent, .5)
            self._frame((card_x, cy, card_w, card_h), BOX_FILL, border, 2.0, radius=16)
            self.w._rounded_fill((card_x + 3, cy + 12, 8, card_h - 24), accent, 4)
            pname = player_display_name(slot.name, slot.index, lang=lang)
            self._text(("stage-mp-name", slot.index), pname, card_x + 22, cy + 12, 26, CREAM,
                       max_width=card_w - 170)
            if not self.audience_view:
                key_hint = PLAYER_KEY_HINTS[slot.index % len(PLAYER_KEY_HINTS)]
                self._text(("stage-mp-key", slot.index), t("player_clap_badge", lang=lang, key=key_hint),
                           card_x + 22, cy + 44, 17, MUTED)
            if slot.session.failed:
                self._text(("stage-mp-combo", slot.index), t("out", lang=lang), card_x + card_w - 18,
                           cy + 14, 30, CORAL, anchor_x="right")
            elif slot.session.finished:
                self._text(("stage-mp-combo", slot.index), t("done", lang=lang), card_x + card_w - 18,
                           cy + 14, 30, MINT, anchor_x="right")
            else:
                pop = 1 + .12 * math.exp(-(self._now - vis.combo_pop) * 10) if vis.combo_pop else 1
                self._text(("stage-mp-combo", slot.index), f"×{vis.combo}",
                           card_x + card_w - 18, cy + 9, 42 * pop,
                           GOLD if vis.combo else MUTED, anchor_x="right", max_width=160)
            div_y = cy + (72 if len(slots) == 3 else 96)
            self._line(card_x + 20, div_y, card_x + card_w - 18, div_y, SEAM, 1.5)
            acc = f"{slot.session.accuracy:.0%}" if slot.session.accuracy is not None else "—"
            if self.audience_view:
                self._text(("stage-mp-acc-label", slot.index), t("accuracy", lang=lang),
                           card_x + 22, div_y + 20, 24, MUTED)
                self._text(("stage-mp-acc-val", slot.index), acc,
                           card_x + card_w - 18, div_y + 15, 34, CREAM, anchor_x="right")
            else:
                self._text(("stage-mp-hme", slot.index),
                           t("desktop_hme", lang=lang, hits=slot.session.hits,
                             misses=slot.session.misses, mistakes=slot.session.mistakes),
                           card_x + 22, div_y + 10, 19, MUTED, max_width=card_w - 38)
                self._text(("stage-mp-acc-label", slot.index), t("accuracy", lang=lang),
                           card_x + 22, div_y + 39, 20, MUTED)
                self._text(("stage-mp-acc-val", slot.index), acc,
                           card_x + card_w - 18, div_y + 35, 28, CREAM, anchor_x="right")

    def _draw_multi_pot_header(self, slots, pot_x):
        lang = resolve_language(getattr(self, "w", None))
        app = self.w.controller
        if app.paused or getattr(app, "round_finished", False) or app.feedback[0] in OPERATOR_ERRORS:
            return
        if not app.desired_playing and not getattr(app, "round_started", False):
            self._text("stage-mp-pot-title", t("ready_to_play", lang=lang), pot_x, 146, 40, CREAM, anchor_x="center")
            if not self.audience_view:
                self._text("stage-mp-pot-sub", t("enter_to_play_short", lang=lang), pot_x, 204, 22, MUTED,
                           anchor_x="center", max_width=360)
            return
        if not getattr(app, "round_started", False):
            self._text("stage-mp-pot-title", t("waiting_clap_join", lang=lang), pot_x, 146, 38, GOLD,
                       anchor_x="center", max_width=360)
            rejection = next((s.session.start_rejection for s in slots if s.session.start_rejection), None)
            if rejection and not self.audience_view:
                self._text("stage-mp-pot-sub",
                           translate_start_rejection(rejection, app.feedback[1], lang=lang),
                           pot_x, 204, 20, MUTED, anchor_x="center", max_width=360)
            return
        phase = app.round_phase_at(self._position) if hasattr(app, "round_phase_at") else "playing"
        first_active = next((s for s in slots if not s.session.finished), slots[0])
        indicator = preparation_indicator(first_active.session, self._position)
        if indicator is not None:
            self._text("stage-mp-pot-title", t("phase_prep", lang=lang), pot_x - 60, 144, 28, CREAM_2, anchor_x="center")
            for idx, light in enumerate(indicator.lights):
                lcolor = (JADE if light in ("hit", "current_hit")
                          else GOLD if light == "current" else SEAM)
                self.w._circle(pot_x + 16 + idx * 30, 158, 8, lcolor)
        elif phase == "playing":
            bar = self._top[0].bar if self._top else 1
            self._text("stage-mp-pot-title", t("bar_n", lang=lang, bar=bar), pot_x, 144, 30, CREAM_2,
                       anchor_x="center")
        else:
            caption = {
                "lead_in": t("phase_ready", lang=lang),
                "failed": t("phase_ended", lang=lang),
                "completed": t("complete", lang=lang),
                "waiting": t("phase_ready", lang=lang),
            }.get(phase, "")
            self._text("stage-mp-pot-title", caption, pot_x, 144, 30, CREAM_2, anchor_x="center")

    def _draw_multi_footer(self, slots):
        if self.audience_view:
            return
        lang = resolve_language(getattr(self, "w", None))
        app = self.w.controller
        _, launch_x, belt_right = self._active_lane_bounds()
        action_keys = {"start": "play", "toggle_pause": "pause", "reset_round": "reset"}
        for rect, label, action, primary in self.w._game_buttons():
            if action == "start" and (app.desired_playing or app.paused):
                label = t("replay", lang=lang)
            elif action == "toggle_pause" and app.paused:
                label = t("resume", lang=lang)
            else:
                label = t(action_keys.get(action, label), lang=lang)
            self._button(rect, label, action, primary)
        keys = " / ".join(PLAYER_KEY_HINTS[:len(slots)])
        self._text("stage-keys", t("keys_multi", lang=lang, keys=keys), launch_x, 697, 25, CREAM_2)
        source = app.clap_input
        status, token = joycon_status(source, lang=lang, show_players=True)
        color = {"JADE": JADE, "GOLD": GOLD, "CORAL": CORAL}.get(token, MUTED)
        self._text("stage-input", status, belt_right, 698, 25, color, anchor_x="right")
        self._text("stage-view-hint", t("tab_audience", lang=lang), belt_right - 450, 701, 22, MUTED,
                   anchor_x="right")

    def _draw_multi_overlays(self, slots):
        lang = resolve_language(getattr(self, "w", None))
        app = self.w.controller
        if app.feedback[0] in OPERATOR_ERRORS:
            title, detail = translate_operator_error(app.feedback[0], app.feedback[1], lang=lang)
            color = CORAL
        elif app.paused:
            title, color = t("paused", lang=lang), GOLD
            detail = "" if self.audience_view else t("pause_hint", lang=lang)
        elif getattr(app, "round_finished", False):
            success = getattr(app, "round_any_succeeded", False)
            title, color = ((t("complete", lang=lang), MINT) if success
                            else (t("try_again", lang=lang), CORAL))
            out_label = t("out", lang=lang) if lang == "en" else "出局"
            summary = "   ".join(
                f"{player_display_name(s.name, s.index, lang=lang)}: "
                f"{out_label if s.session.failed else (f'{s.session.accuracy:.0%}' if s.session.accuracy is not None else '—')}"
                for s in slots
            )
            replay = not app.desired_playing or any(
                s.session.start_rejection == "insufficient_music" for s in slots
            )
            if not replay:
                detail = f"{summary}   ·   {t('any_player_next_round', lang=lang)}"
            else:
                detail = summary if self.audience_view else f"{summary}   ·   {t('backspace_replay', lang=lang)}"
        else:
            return
        self._rect((472, HEADER_Y + 2, 2088, 542), (16, 8, 13, 212))
        center = (472 + 2480) / 2
        self._text("stage-overlay", title, center, 265, 78, color, anchor_x="center")
        if detail:
            self._text("stage-overlay-detail", detail, center, 392, 32, CREAM,
                       anchor_x="center", max_width=1920)

    def _draw_multi_stage_waiting(self, app, slots, lang):
        _, _, belt_right = self._active_lane_bounds()
        card_left = 964.0
        card_top = 150.0
        card_w = belt_right - card_left
        card_h = 434.0
        cx = card_left + card_w / 2
        playing = getattr(app, "desired_playing", False)
        self._frame((card_left, card_top, card_w, card_h), BOX_FILL,
                    GOLD if playing else SEAM, 3.0 if playing else 2.0, radius=18)
        chip_w = 270.0
        chip_gap = 32.0
        total_w = len(slots) * chip_w + max(0, len(slots) - 1) * chip_gap
        x0 = cx - total_w / 2
        for idx, slot in enumerate(slots):
            accent = PLAYER_COLORS[slot.index % len(PLAYER_COLORS)]
            pname = player_display_name(slot.name, slot.index, lang=lang)
            key_hint = PLAYER_KEY_HINTS[slot.index % len(PLAYER_KEY_HINTS)]
            label = pname if self.audience_view else f"{pname} [{key_hint}]"
            rx = x0 + idx * (chip_w + chip_gap)
            self._pill((rx, 212, chip_w, 52), mix(PAPER, accent, .24), accent, radius=14)
            self._text(("stage-mp-wait-chip", idx), label, rx + chip_w / 2, 224,
                       24, CREAM, anchor_x="center", max_width=chip_w - 20)
        rejection = next((s.session.start_rejection for s in slots if s.session.start_rejection), None)
        if not playing:
            headline = t("ready_to_play", lang=lang)
            subline = t("wait_for_music", lang=lang) if self.audience_view else t("enter_to_play", lang=lang)
            hcolor = CREAM
        else:
            headline = t("multi_waiting_clap", lang=lang)
            if self.audience_view:
                subline = t("clap_hint_multi_audience", lang=lang)
            elif rejection:
                subline = translate_start_rejection(rejection, app.feedback[1], lang=lang)
            else:
                subline = t("clap_hint_multi", lang=lang)
            hcolor = GOLD
        self._text("stage-mp-wait-title", headline, cx, 316, 48, hcolor,
                   anchor_x="center", max_width=card_w - 80)
        self._text("stage-mp-wait-sub", subline, cx, 396, 26, CREAM_2 if playing else MUTED,
                   anchor_x="center", max_width=card_w - 80)
        if not self.audience_view:
            keys = " / ".join(PLAYER_KEY_HINTS[:len(slots)])
            self._text("stage-mp-wait-keys", t("keys_multi_card", lang=lang, keys=keys),
                       cx, 472, 24, GOLD, anchor_x="center", max_width=card_w - 80)

    def _draw_multi_stage(self):
        lang = resolve_language(getattr(self, "w", None))
        app = self.w.controller
        slots = self._player_slots(app)
        visuals = self._ensure_player_visuals(len(slots))
        rows = self._active_rows(len(slots))
        pot_x, pot_y = self._active_pot_center()
        pot_scale = self._active_pot_scale()
        _, launch_x, belt_right = self._active_lane_bounds()

        self._draw_multi_background(pot_x, pot_y)
        self._draw_header()
        started = getattr(app, "round_started", any(s.session.entry_time is not None for s in slots))
        if not started:
            self._draw_multi_stage_waiting(app, slots, lang)
        else:
            for slot, vis, row in zip(slots, visuals, rows):
                accent = PLAYER_COLORS[slot.index % len(PLAYER_COLORS)]
                self._draw_compact_belt(app, slot, vis, row, self._position, accent)
                self._draw_compact_beat_lane(app, slot, vis, row, self._position, accent, paper_bg=PAPER)
                badge_mid = row.row_top + (row.belt_top + row.belt_h - row.row_top) / 2
                pname = player_short_tag(slot.index, lang=lang)
                self._pill((832, badge_mid - 42, 120, 32), mix(PAPER, accent, .24), accent, radius=12)
                self._text(("stage-mp-row-tag", slot.index), pname, 892, badge_mid - 37,
                           20, CREAM, anchor_x="center", max_width=108)
                if vis.event_text and self._now - vis.event_time < 0.9:
                    fb_title = stage_label(vis.event_text, lang=lang, failed_as_out=True)
                    age = self._now - vis.event_time
                    pop = 1 + .15 * math.exp(-age * 9)
                    self._text(("stage-mp-row-fb", slot.index), fb_title, 892, badge_mid + 2,
                               28 * pop, vis.event_color, anchor_x="center", max_width=116)
                    if vis.event_detail and not self.audience_view:
                        fb_detail = stage_detail(vis.event_detail, lang=lang)
                        if fb_detail:
                            self._text(("stage-mp-row-detail", slot.index), fb_detail, 892,
                                       badge_mid + 36, 17, MUTED, anchor_x="center", max_width=116)

            self._draw_multi_judgment_line(rows)
            self._text("stage-lane-hint", t("lane_hint", lang=lang), launch_x, 612, 24, GOLD)
            self._text("stage-rest-hint", t("rest_hint", lang=lang), belt_right, 615, 20, MUTED, anchor_x="right")
        self._draw_pot_at(pot_x, pot_y, pot_scale, details=True)
        self._draw_flying()
        self._draw_multi_stats_card(slots, visuals)
        self._draw_multi_pot_header(slots, pot_x)
        self._draw_multi_footer(slots)
        self._draw_effects()
        self._draw_multi_overlays(slots)
        self._draw_confetti()

    def draw(self):
        app = self.w.controller
        if self._is_multiplayer(app):
            self._draw_multi_stage()
            return
        self._draw_background()
        self._draw_header()
        self._draw_belt(app, self._position)
        self._draw_beat_lane(app, self._position)
        self._draw_pot()
        self._draw_launcher()
        self._draw_flying()
        self._draw_stats_card()
        self._draw_status_strip()
        self._draw_feedback()
        self._draw_footer()
        self._draw_effects()
        self._draw_overlays()
        self._draw_confetti()
