"""传送带发射台舞台：火锅在左，食材从右侧传送带滑向发射线，拍手把食材弹进锅心。

只负责画面呈现，不改变音频、判定或输入；判定事件沿用 HotpotStage 的控制器接口。
判定隐喻：落点距锅心的远近＝时间误差大小，早＝欠火候落在右侧，晚＝飞过锅心偏左。
默认坐标沿用 1280×800 设计坐标（y 向下）；子类可覆盖横向布局，元素尺寸与纵坐标不变。
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from time import perf_counter
from types import SimpleNamespace

import arcade

from .configuration import music_display_title
from .i18n import (
    joycon_status, player_display_name, player_short_tag, resolve_language,
    stage_detail, stage_label, t, track_display_title, translate_start_rejection,
)
from .beat_lane import (
    HEAD_W, PLAYER_COLORS, PLAYER_KEY_HINTS, PLAYER_SHORT_LABELS,
    NotationPainter, beam_groups, build_beat_boxes, note_beats,
)
from .food_sprites import (
    FOOD_JUICE_COLORS, FOOD_KINDS, KNIFE_ASPECT, KNIFE_PIVOT,
    draw_food_fallback, draw_knife_fallback, knife_chop_pose,
    knife_draw_center, load_hotpot_sprites,
)
from .hotpot_ui import (
    BROTH, CORAL, CREAM, CREAM_2, CREAM_3, GOLD, JADE, JUDGE_COLOR, JUDGE_TEXT,
    MINT, MUTED, NIGHT, NIGHT_2, NIGHT_3, PINK, PLUM, HotpotStage, Ring, dim, max_bar, mix,
)
from .presentation import preparation_indicator
from .ui_theme import (
    DESKTOP_FOOTER_CENTER_Y, DESKTOP_FOOTER_Y, DESKTOP_HEADER_CENTER_Y,
    DESKTOP_HEADER_H, DESKTOP_MARGIN_X, DESKTOP_RIGHT_X,
    TYPE_BODY, TYPE_CAPTION, TYPE_H1, TYPE_H2, TYPE_H3, TYPE_KPI, TYPE_LABEL,
    draw_lang_icon_button,
)

# 布局（设计坐标，y 向下）
POT_CX, POT_CY = 300, 460
POT_R = 196
BROTH_RX, BROTH_RY = 150, 102
BROTH_CY = POT_CY - 6
PERFECT_RX, PERFECT_RY = 34, 23
LAUNCH_X = 540
BELT_RECT = (540, 360, 716, 152)
BELT_ITEM_Y = 444
PERFECT_MS = 35.0
BELT_REST_SYMBOLS = {
    1: "𝄻",
    2: "𝄼",
    4: "𝄽",
    8: "𝄾",
    16: "𝄿",
    32: "𝅀",
    64: "𝅁",
}


@dataclass
class Flying:
    kind: str
    size: float
    x0: float
    y0: float
    x1: float
    y1: float
    arc: float
    duration: float
    age: float
    color: tuple
    perfect: bool
    sliced: bool = True
    angle: float = 0.0
    spin: float = 0.0


@dataclass
class Landed:
    kind: str
    size: float
    x: float
    y: float
    color: tuple
    perfect: bool
    age: float
    life: float
    sliced: bool = True
    angle: float = 0.0


@dataclass
class Dropped:
    kind: str
    size: float
    x: float
    y: float
    vy: float
    age: float
    life: float
    angle: float = 0.0
    spin: float = 0.0


@dataclass
class Slash:
    x: float
    y: float
    size: float
    color: tuple
    perfect: bool
    age: float
    life: float


@dataclass
class CutPiece:
    kind: str
    size: float
    x: float
    y: float
    vx: float
    vy: float
    angle: float
    spin: float
    age: float
    life: float


@dataclass
class Splat:
    x: float
    y: float
    color: tuple
    age: float
    life: float
    seed: float


@dataclass(frozen=True)
class RowSpec:
    index: int
    row_top: float
    box_top: float
    box_h: float
    head_y: float
    rest_y: float
    duration_y: float
    belt_top: float
    belt_h: float
    belt_item_y: float
    notation_scale: float
    rest_size: float
    food_scale: float


@dataclass
class PlayerVisual:
    index: int
    seen_formal: set = field(default_factory=set)
    seen_prep: set = field(default_factory=set)
    last_mistakes: int = 0
    last_feedback: tuple | None = None
    combo: int = 0
    combo_pop: float = 0.0
    flick_at: float = -10.0
    event_text: str | None = None
    event_color: tuple = CREAM
    event_detail: str = ""
    event_time: float = 0.0
    box_flash: dict = field(default_factory=dict)
    target_box: dict = field(default_factory=dict)
    ghosts: list = field(default_factory=list)
    belt_snapshot: tuple = ()
    prev_mode: tuple | None = None


MULTI_BOX_FILL = (54, 29, 33)
MULTI_BOX_FILL_HI = (72, 38, 38)
MULTI_SEAM = (100, 58, 53)
DESKTOP_PAPER = (41, 22, 27)
DESKTOP_HEADER_Y = DESKTOP_HEADER_H
MULTI_LABELS_ZH = {
    "PERFECT!": "完美", "HIT!": "命中", "MISS": "漏拍", "EARLY": "早了", "LATE": "晚了",
    "DUPLICATE": "多拍了", "PREP HIT!": "预备 ✓", "PREP": "预备", "PREP AGAIN": "多拍了",
    "LET'S COOK!": "开锅！", "READY": "准备", "SUCCESS!": "完成", "FAILED": "再来一次",
    "PAUSED": "已暂停", "READY TO COOK": "准备就绪", "FINISHED": "播放结束",
    "STOPPED": "已停止", "GO!": "开始！",
}


class LauncherStage(NotationPainter, HotpotStage):
    """传送带＋发射台呈现；判定、配置、反馈文本全部复用 HotpotStage 的基类逻辑。"""

    # 子类只需覆盖横向锚点；带宽变化仅改变时间轴带速，不拉伸食材或锅。
    pot_x = POT_CX
    pot_y = POT_CY
    pot_scale = 1.0          # 锅与汤面半径的缩放；落点、砸痕和结算光环随之缩放
    belt_item_y = BELT_ITEM_Y
    launch_arc = 150.0       # 食材飞向锅心时的弧高基数
    launch_x = LAUNCH_X
    belt_right = BELT_RECT[0] + BELT_RECT[2]
    belt_right_padding = 26
    food_scale = 1.0
    notation_scale = 1.0
    clip_belt = False
    belt_notation = False    # 桌面与舞台统一使用节拍框谱面；保留开关供测试旧带面逻辑

    def _player_slots(self, app):
        players = getattr(app, "players", None)
        if players:
            return tuple(players)
        return (SimpleNamespace(
            index=0,
            name="玩家 A",
            chart=getattr(app, "chart", None),
            session=app.session,
            feedback=getattr(app, "feedback", ("", "", MUTED)),
            feedback_time=getattr(app, "feedback_time", 0.0),
            last_error_ms=None,
        ),)

    def _is_multiplayer(self, app):
        players = getattr(app, "players", None)
        return players is not None and len(players) > 1

    def _active_pot_center(self):
        app = self.w.controller
        if self._is_multiplayer(app):
            return 204.0, 532.0
        return float(self.pot_x), float(self.pot_y)

    def _active_pot_scale(self):
        app = self.w.controller
        if self._is_multiplayer(app):
            return 0.70
        return float(self.pot_scale)

    def _active_lane_bounds(self):
        app = self.w.controller
        if self._is_multiplayer(app):
            return 468.0, 540.0, 1256.0
        return 468.0, float(self.launch_x), float(self.belt_right)

    def _single_desktop_row(self):
        return RowSpec(
            index=0,
            row_top=212.0,
            box_top=212.0,
            box_h=136.0,
            head_y=308.0,
            rest_y=276.0,
            duration_y=334.0,
            belt_top=float(BELT_RECT[1]),
            belt_h=float(BELT_RECT[3]),
            belt_item_y=float(BELT_ITEM_Y),
            notation_scale=0.72,
            rest_size=66.0,
            food_scale=float(self.food_scale),
        )

    def _active_rows(self, count):
        if count <= 2:
            rows = []
            for idx in range(count):
                row_top = 136.0 + idx * 264.0
                box_h = 128.0
                belt_top = row_top + 136.0
                belt_h = 80.0
                rows.append(RowSpec(
                    index=idx, row_top=row_top, box_top=row_top, box_h=box_h,
                    head_y=row_top + 90.0, rest_y=row_top + 60.0, duration_y=row_top + 114.0,
                    belt_top=belt_top, belt_h=belt_h, belt_item_y=belt_top + belt_h / 2,
                    notation_scale=0.66, rest_size=60.0, food_scale=1.08,
                ))
            return tuple(rows)
        rows = []
        for idx in range(count):
            row_top = 132.0 + idx * 176.0
            box_h = 92.0
            belt_top = row_top + 98.0
            belt_h = 56.0
            rows.append(RowSpec(
                index=idx, row_top=row_top, box_top=row_top, box_h=box_h,
                head_y=row_top + 68.0, rest_y=row_top + 45.0, duration_y=row_top + 82.0,
                belt_top=belt_top, belt_h=belt_h, belt_item_y=belt_top + belt_h / 2,
                notation_scale=0.50, rest_size=46.0, food_scale=0.88,
            ))
        return tuple(rows)

    def _ensure_player_visuals(self, count):
        visuals = getattr(self, "_player_visuals", None)
        if visuals is None or len(visuals) != count:
            self._player_visuals = [PlayerVisual(index=i) for i in range(count)]
        return self._player_visuals

    def _reset_multi_visuals(self, slots):
        visuals = self._ensure_player_visuals(len(slots))
        for slot, vis in zip(slots, visuals):
            vis.seen_formal.clear()
            vis.seen_prep.clear()
            vis.last_mistakes = slot.session.mistakes
            vis.last_feedback = None
            vis.combo = 0
            vis.combo_pop = 0.0
            vis.flick_at = -10.0
            vis.event_text = None
            vis.event_color = CREAM
            vis.event_detail = ""
            vis.event_time = 0.0
            vis.box_flash.clear()
            vis.target_box.clear()
        self._flying = []
        self._landed = []
        self._dropped = []
        self._splats = []
        self._slashes = []
        self._cut_pieces = []
        self._particles = []
        self._confetti = []
        self._rings = []
        self._result_time = None

    @property
    def _belt_event_right(self):
        return self._belt_content_right if self.clip_belt else self.belt_right + 64

    @property
    def _belt_tick_right(self):
        return self._belt_content_right if self.clip_belt else self.belt_right + 54

    @property
    def _notation_top(self):
        return 270 - 40 * self.notation_scale

    def _belt_stem_x(self, event, x):
        return x + (0 if event.beat_offset == 0 else 6 * self.notation_scale)

    @property
    def _belt_rect(self):
        return (self.launch_x, BELT_RECT[1],
                self.belt_right - self.launch_x, BELT_RECT[3])

    @property
    def _belt_content_right(self):
        return self.belt_right - self.belt_right_padding

    def _lookahead_multiplier(self):
        app = self.w.controller
        if not self._is_multiplayer(app):
            return 1.0
        return 1.08 if len(self._player_slots(app)) == 2 else 1.15

    def _set_belt_speed(self):
        lookahead = max(0.5, float(self.w.controller.config.lookahead_seconds))
        # 与旧版保持相同时间范围，让该范围填满当前带宽。
        _, launch_x, belt_right = self._active_lane_bounds()
        span = max(1.2, lookahead - 0.8) * self._lookahead_multiplier()
        self._speed = (belt_right - self.belt_right_padding - launch_x) / span

    def __init__(self, window):
        super().__init__(window)
        self._food_sprites = load_hotpot_sprites()
        self._flying: list[Flying] = []
        self._landed: list[Landed] = []
        self._dropped: list[Dropped] = []
        self._splats: list[Splat] = []
        self._slashes: list[Slash] = []
        self._cut_pieces: list[CutPiece] = []
        self._flick_at = -10.0
        self._set_belt_speed()
        self._ghosts: list[list] = []      # 开播／启动瞬间淡出的旧传送带内容
        self._belt_snapshot: list[tuple] = ()
        self._prev_mode = None
        self._player_visuals: list[PlayerVisual] = []
        self._multi_marker = None

    # ---------- 状态与动画 ----------

    def _reset_visual(self, session):
        super()._reset_visual(session)
        self._flying = []
        self._landed = []
        self._dropped = []
        self._splats = []
        self._slashes = []
        self._cut_pieces = []
        self._flick_at = -10.0
        for vis in getattr(self, "_player_visuals", ()) or ():
            vis.box_flash.clear()
            vis.target_box.clear()

    def _update_physics(self, dt):
        for item in self._flying:
            item.age += dt
            item.angle += item.spin * dt
        landed = [item for item in self._flying if item.age >= item.duration]
        self._flying = [item for item in self._flying if item.age < item.duration]
        for item in landed:
            self._land(item)
        for drop in self._dropped:
            drop.vy += 1900 * dt
            drop.y += drop.vy * dt
            drop.angle += drop.spin * dt
            drop.age += dt
        self._dropped = [drop for drop in self._dropped if drop.age < drop.life]
        for item in self._landed:
            item.age += dt
        self._landed = [item for item in self._landed if item.age < item.life]
        for splat in self._splats:
            splat.age += dt
        self._splats = [splat for splat in self._splats if splat.age < splat.life]
        slashes = getattr(self, "_slashes", ())
        for slash in slashes:
            slash.age += dt
        if hasattr(self, "_slashes"):
            self._slashes = [slash for slash in self._slashes if slash.age < slash.life]
        pieces = getattr(self, "_cut_pieces", ())
        for piece in pieces:
            piece.vy += 1250 * dt
            piece.x += piece.vx * dt
            piece.y += piece.vy * dt
            piece.angle += piece.spin * dt
            piece.age += dt
        if hasattr(self, "_cut_pieces"):
            self._cut_pieces = [piece for piece in self._cut_pieces if piece.age < piece.life]

    def update(self, delta_time):
        # 基类 update 会触发命中／漏拍，必须先更新带速，避免使用上一帧配置。
        self._set_belt_speed()
        app = self.w.controller
        if self._is_multiplayer(app):
            self._update_multi(delta_time)
            return
        super().update(delta_time)
        dt = min(max(delta_time, 0.0), 0.05)
        # 待机预览盘 → 正式时间线切换时，旧内容作为残影淡出，避免硬切
        mode = (app.desired_playing, app.session.entry_time is not None)
        if self._prev_mode is not None and mode != self._prev_mode and self._belt_snapshot:
            self._ghosts = [[x, y, kind, size, 0.0]
                            for x, y, kind, size in self._belt_snapshot]
        self._prev_mode = mode
        for ghost in self._ghosts:
            ghost[4] += dt
        self._ghosts = [ghost for ghost in self._ghosts if ghost[4] < 0.6]
        self._update_physics(dt)

    def _update_multi(self, delta_time):
        self._now = perf_counter()
        dt = min(max(delta_time, 0.0), 0.05)
        app = self.w.controller
        slots = self._player_slots(app)
        reading = app.engine.reading()
        position = reading.position if reading.generation == app.expected_generation else 0.0
        self._position = position

        marker = (app.expected_generation, getattr(app, "round_started", False),
                  tuple(s.session.entry_time for s in slots),
                  tuple(s.session.round_end_time for s in slots))
        if marker != self._multi_marker:
            self._multi_marker = marker
            self._reset_multi_visuals(slots)

        active_slot = next((s for s in slots if not s.session.finished), slots[0])
        # 取任一活跃玩家小节信息供状态条显示
        from .hotpot_ui import stage_cards, current_beat
        proxy = SimpleNamespace(
            session=active_slot.session,
            chart=active_slot.chart,
            config=app.config,
        )
        self._top, self._bottom, self._top_label, self._bottom_label = stage_cards(proxy, position)
        self._current = current_beat(self._top, proxy, position)

        visuals = self._ensure_player_visuals(len(slots))
        rows = self._active_rows(len(slots))
        _, launch_x, _ = self._active_lane_bounds()
        pot_x, pot_y = self._active_pot_center()
        pot_scale = self._active_pot_scale()
        broth_cy = pot_y + (BROTH_CY - POT_CY) * pot_scale

        for slot, vis, row in zip(slots, visuals, rows):
            accent = PLAYER_COLORS[slot.index % len(PLAYER_COLORS)]
            mode = (app.desired_playing, slot.session.entry_time is not None)
            if vis.prev_mode is not None and mode != vis.prev_mode and vis.belt_snapshot:
                vis.ghosts = [[x, y, kind, size, 0.0]
                              for x, y, kind, size in vis.belt_snapshot]
            vis.prev_mode = mode
            for ghost in vis.ghosts:
                ghost[4] += dt
            vis.ghosts = [ghost for ghost in vis.ghosts if ghost[4] < 0.6]

            for index, state in list(slot.session.states.items()):
                if index in vis.seen_formal:
                    continue
                if state in ("hit", "miss"):
                    vis.seen_formal.add(index)
                    self._multi_target_event(slot, vis, row, index, prep=False,
                                             hit=(state == "hit"), accent=accent,
                                             launch_x=launch_x, pot_x=pot_x,
                                             broth_cy=broth_cy, pot_scale=pot_scale)

            for index, state in list(slot.session.preparation_states.items()):
                if index in vis.seen_prep:
                    continue
                if state in ("hit", "miss"):
                    vis.seen_prep.add(index)
                    self._multi_target_event(slot, vis, row, index, prep=True,
                                             hit=(state == "hit"), accent=accent,
                                             launch_x=launch_x, pot_x=pot_x,
                                             broth_cy=broth_cy, pot_scale=pot_scale)

            if slot.session.mistakes > vis.last_mistakes:
                vis.combo = 0
                vis.last_mistakes = slot.session.mistakes

            fb_key = (slot.feedback[0], slot.feedback[1], slot.feedback_time)
            if fb_key != vis.last_feedback:
                vis.last_feedback = fb_key
                title = slot.feedback[0]
                if title in ("", "休止错误"):
                    vis.event_text = None
                elif title in ("太早了", "太晚了", "重复拍掌", "跟拍预备", "预备重复拍掌"):
                    vis.event_text = JUDGE_TEXT.get(title, title)
                    vis.event_color = JUDGE_COLOR.get(title, MUTED)
                    vis.event_detail = slot.feedback[1]
                    vis.event_time = self._now
                    vis.flick_at = self._now
                    if hasattr(self, "_slashes"):
                        self._slashes.append(Slash(launch_x, row.belt_item_y, 32 * row.food_scale,
                                                   vis.event_color, False, 0.0, 0.16))
                    if title in ("太早了", "跟拍预备"):
                        angle = self.rng.uniform(-0.6, 0.6)
                    elif title == "太晚了":
                        angle = math.pi + self.rng.uniform(-0.6, 0.6)
                    else:
                        angle = self.rng.uniform(0, math.tau)
                    radius = POT_R * pot_scale
                    sx = pot_x + (radius * 0.92 + 10) * math.cos(angle)
                    sy = pot_y + (radius * 0.62 + 10) * math.sin(angle)
                    self._splats.append(Splat(sx, sy, accent, 0.0, 1.4, self.rng.uniform(0, 10)))
                    self._spawn_particles(sx, sy, 8, (accent, CORAL, CREAM_3), 130)
                elif title in ("已出局", "完成"):
                    vis.event_text = "FAILED" if title == "已出局" else "SUCCESS!"
                    vis.event_color = CORAL if title == "已出局" else MINT
                    vis.event_detail = ""
                    vis.event_time = self._now

        if getattr(app, "round_finished", False) and self._result_time is None:
            self._result_time = self._now
            success = getattr(app, "round_any_succeeded", False)
            if success:
                colors = (GOLD, JADE, CORAL, CREAM, MINT, PINK)
                self._spawn_confetti(pot_x, broth_cy - 30, colors, 140)
            self._rings.append(Ring(pot_x, broth_cy, GOLD if success else CORAL,
                                    240 * pot_scale, .9, 0, 5))
            arcade.play_sound(self._result_sounds[success])

        self._update_physics(dt)
        self._update_effects(dt)

    def _multi_target_event(self, slot, vis, row, index, *, prep, hit, accent,
                            launch_x, pot_x, broth_cy, pot_scale):
        target = self._find_target_in_slot(slot, index, prep)
        beat = vis.target_box.get(("prep" if prep else "formal", index))
        if beat is not None:
            vis.box_flash[beat] = self._now
        kind, base_size = self._food_for_scaled(target, row.food_scale)
        if hit:
            error = None if prep else slot.last_error_ms
            if prep:
                label, color, perfect = "PREP HIT!", JADE, False
            else:
                vis.combo += 1
                vis.combo_pop = self._now
                perfect = error is not None and abs(error) <= PERFECT_MS
                label = "PERFECT!" if perfect else "HIT!"
                color = GOLD if perfect else accent
            x0 = self._belt_x_from(target.time, self._position, launch_x) if target is not None else launch_x
            x0 = min(max(x0, launch_x - 40), launch_x + 30)
            y0 = row.belt_item_y
            x1, y1 = self._landing_at(error, prep, pot_x, broth_cy, pot_scale)
            distance = math.hypot(x1 - x0, y1 - y0)
            vis.flick_at = self._now
            self._rings.append(Ring(x0, y0, color, 34, .28, 0, 2.2))
            self._spawn_particles(x0, y0, 12 if perfect else 8, (GOLD, CREAM_2, accent), 150)
            self._spawn_chop_effect(kind, x0, y0, base_size, color, perfect)
            self._flying.append(Flying(
                kind=kind, size=base_size, x0=x0, y0=y0, x1=x1, y1=y1,
                arc=self.launch_arc * 0.72 + distance * 0.10, duration=0.38 + distance / 1600,
                age=0.0, color=color, perfect=perfect,
                sliced=True,
                angle=self.rng.uniform(-24, 24),
                spin=self.rng.uniform(-340, -160),
            ))
            vis.event_text = label
            vis.event_color = color
            vis.event_detail = ("ON BEAT" if error is not None and abs(error) < .05
                                else f"{error:+.1f} ms" if error is not None else "")
            vis.event_time = self._now
        else:
            vis.combo = 0
            x = self._belt_x_from(target.time, self._position, launch_x) if target is not None else launch_x - 24
            x = min(max(x, launch_x - 50), launch_x + 24)
            self._dropped.append(Dropped(
                kind, base_size, x, row.belt_item_y, 50.0, 0.0, 0.85,
                angle=self.rng.uniform(-15, 15), spin=self.rng.uniform(-260, -140),
            ))
            self._rings.append(Ring(x, row.belt_item_y, CORAL, 36, .35, 0, 2.4))
            self._spawn_particles(x, row.belt_item_y + 4, 6, (CORAL, PLUM, MUTED), 95)
            vis.event_text, vis.event_color, vis.event_detail = "MISS", CORAL, ""
            vis.event_time = self._now

    # ---------- 判定事件 ----------

    def _window_ms(self):
        return max(1.0, float(self.w.controller.config.window_ms))

    def _belt_x(self, time, position):
        return self.launch_x + (time - position) * self._speed

    def _belt_x_from(self, time, position, launch_x):
        return launch_x + (time - position) * self._speed

    def _find_target_in_slot(self, slot, index, prep):
        session = slot.session
        if prep:
            pool = session.preparation_targets
        elif session.score_chart is not None:
            pool = session.score_chart.targets
        else:
            pool = slot.chart.targets
        for target in pool:
            if target.index == index:
                return target
        return None

    def _find_target(self, app, index, prep):
        session = app.session
        if prep:
            pool = session.preparation_targets
        elif session.score_chart is not None:
            pool = session.score_chart.targets
        else:
            pool = app.chart.targets
        for target in pool:
            if target.index == index:
                return target
        return None

    def _food_for_scaled(self, target, scale):
        if target is None:
            return "tomato", 34 * scale
        kind = FOOD_KINDS[target.index % len(FOOD_KINDS)]
        if target.duration_beats is not None:
            beats = float(target.duration_beats)
        else:
            beats = 4.0 / max(1, target.denominator) * (2 - 0.5 ** target.dots)
        size = 34 * min(1.8, max(0.62, math.sqrt(max(0.2, beats))))
        return kind, size * scale

    def _food_for(self, target):
        return self._food_for_scaled(target, self.food_scale)

    def _landing_at(self, error, prep, pot_x, broth_cy, pot_scale):
        if error is None:
            radius = self.rng.uniform(4, 26)
            angle = self.rng.uniform(0, math.tau)
        else:
            frac = min(1.0, abs(error) / self._window_ms())
            radius = 6 + frac * (BROTH_RX - 34)
            base = math.pi if error > 0 else 0.0
            angle = base + self.rng.uniform(-0.5, 0.5)
        radius *= pot_scale
        return (pot_x + radius * math.cos(angle),
                broth_cy + radius * (BROTH_RY / BROTH_RX) * math.sin(angle))

    @staticmethod
    def _beamed_eighth_pairs(events, rests, beat_seconds):
        ordered = sorted(events, key=lambda item: item[0].time)
        pairs = []
        index = 0
        while index + 1 < len(ordered):
            first, first_kind = ordered[index]
            second, second_kind = ordered[index + 1]
            adjacent = (
                first_kind == second_kind
                and first.bar == second.bar
                and first.denominator == second.denominator == 8
                and first.dots == second.dots == 0
                and math.isclose(second.time - first.time, beat_seconds / 2,
                                 rel_tol=0, abs_tol=1e-8)
                and not any(first.time < rest.time <= second.time for rest in rests)
            )
            if adjacent:
                pairs.append(((first_kind, first.index), (second_kind, second.index)))
                index += 2
            else:
                index += 1
        return tuple(pairs)

    def _draw_belt_rhythm(self, event, x, rest=False, beamed=False):
        y = 270
        scale = self.notation_scale
        if rest:
            self._center_text(
                ("belt-rest", getattr(event, "index", id(event))),
                BELT_REST_SYMBOLS[event.denominator] + "\U0001D16D" * event.dots,
                x,
                (self._notation_top + y) / 2,
                30 * .75 * scale,
                CREAM,
                "Noto Music",
            )
            return

        stem_x = self._belt_stem_x(event, x)
        note_x = stem_x - 6 * scale
        self._ellipse(note_x, y, 16 * scale, 11 * scale, CREAM,
                      outline=event.denominator in (1, 2))
        stem_top = self._notation_top
        if event.denominator != 1:
            self._line(stem_x, y, stem_x, stem_top, CREAM, 2.5 * scale)
        if event.denominator >= 8 and not beamed:
            flags = max(1, event.denominator.bit_length() - 3)
            for flag in range(flags):
                flag_y = stem_top + flag * 8 * scale
                self._line(stem_x, flag_y, stem_x + 10 * scale,
                           flag_y + 6 * scale, CREAM, 2.5 * scale)
                self._line(stem_x + 10 * scale, flag_y + 6 * scale,
                           stem_x + 2 * scale, flag_y + 12 * scale, CREAM, 2.5 * scale)
        for dot in range(event.dots):
            self.w._circle(x + (14 + dot * 6) * scale, y - 5 * scale, 2.3 * scale, CREAM)

    def _landing(self, error, prep):
        """误差→落点：中心为 PERFECT，早落右侧（欠），晚落左侧（过）。"""
        if error is None:
            radius = self.rng.uniform(4, 26)
            angle = self.rng.uniform(0, math.tau)
        else:
            frac = min(1.0, abs(error) / self._window_ms())
            radius = 6 + frac * (BROTH_RX - 34)
            base = math.pi if error > 0 else 0.0
            angle = base + self.rng.uniform(-0.5, 0.5)
        radius *= self.pot_scale
        return (self.pot_x + radius * math.cos(angle),
                self._broth_cy + radius * (BROTH_RY / BROTH_RX) * math.sin(angle))

    @property
    def _broth_cy(self):
        return self.pot_y + (BROTH_CY - POT_CY) * self.pot_scale

    def _spawn_chop_effect(self, kind, x, y, size, color, perfect):
        if not hasattr(self, "_slashes"):
            self._slashes = []
        if not hasattr(self, "_cut_pieces"):
            self._cut_pieces = []
        self._slashes.append(Slash(x=x, y=y, size=size, color=color, perfect=perfect,
                                   age=0.0, life=0.22))
        if len(self._slashes) > 36:
            self._slashes.pop(0)
        self._cut_pieces.append(CutPiece(
            kind=kind,
            size=size * 0.78,
            x=x + size * 0.18,
            y=y - 4.0,
            vx=self.rng.uniform(75, 145),
            vy=self.rng.uniform(-220, -140),
            angle=self.rng.uniform(-25, 25),
            spin=self.rng.uniform(220, 420),
            age=0.0,
            life=0.38,
        ))
        if len(self._cut_pieces) > 36:
            self._cut_pieces.pop(0)
        juice = FOOD_JUICE_COLORS.get(kind, (GOLD, CREAM_2))
        self._spawn_particles(x, y - 4, 14 if perfect else 8, juice, 155 if perfect else 115)

    def _launch(self, target, error, prep, color, perfect):
        x0 = self._belt_x(target.time, self._position) if target is not None else self.launch_x
        x0 = min(max(x0, self.launch_x - 60), self.launch_x + 40)
        kind, size = self._food_for(target) if target is not None else ("tomato", 34 * self.food_scale)
        x1, y1 = self._landing(error, prep)
        y0 = self.belt_item_y
        distance = math.hypot(x1 - x0, y1 - y0)
        self._flick_at = self._now
        # 落刀切开瞬间：刀光、汁液粒子＋切离碎块＋主切片向锅心翻滚飞出
        self._rings.append(Ring(x0, y0, color, 46, .3, 0, 2.5))
        self._spawn_particles(x0, y0, 16 if perfect else 10,
                              (GOLD, CREAM_2, color), 170)
        self._spawn_chop_effect(kind, x0, y0, size, color, perfect)
        self._flying.append(Flying(
            kind=kind, size=size, x0=x0, y0=y0, x1=x1, y1=y1,
            arc=self.launch_arc + distance * 0.12, duration=0.4 + distance / 1500,
            age=0.0, color=color, perfect=perfect,
            sliced=True,
            angle=self.rng.uniform(-24, 24),
            spin=self.rng.uniform(-340, -160),
        ))

    def _flash_desktop_box(self, index, prep):
        visuals = getattr(self, "_player_visuals", None)
        if not visuals:
            return
        beat = visuals[0].target_box.get(("prep" if prep else "formal", index))
        if beat is not None:
            visuals[0].box_flash[beat] = self._now

    def _on_hit(self, index, prep):
        self._flash_desktop_box(index, prep)
        target = self._find_target(self.w.controller, index, prep)
        error = None if prep else self._error_ms()
        if prep:
            label, color, perfect = "PREP HIT!", JADE, False
        else:
            self._combo += 1
            self._combo_pop = self._now
            perfect = error is not None and abs(error) <= PERFECT_MS
            label = "PERFECT!" if perfect else "HIT!"
            color = GOLD if perfect else MINT
        self._launch(target, error, prep, color, perfect)
        self._event_text = label
        self._event_color = color
        self._event_detail = ("ON BEAT" if error is not None and abs(error) < .05
                              else f"{error:+.1f} ms" if error is not None else "")
        self._event_time = self._now

    def _on_miss(self, index, prep):
        self._flash_desktop_box(index, prep)
        target = self._find_target(self.w.controller, index, prep)
        self._combo = 0
        kind, size = self._food_for(target) if target is not None else ("meat", 34 * self.food_scale)
        x = self._belt_x(target.time, self._position) if target is not None else self.launch_x - 30
        x = min(max(x, self.launch_x - 70), self.launch_x + 30)
        self._dropped.append(Dropped(
            kind, size, x, self.belt_item_y, 60.0, 0.0, 0.9,
            angle=self.rng.uniform(-15, 15), spin=self.rng.uniform(-260, -140),
        ))
        self._rings.append(Ring(x, self.belt_item_y, CORAL, 52, .4, 0, 3))
        self._spawn_particles(x, self.belt_item_y + 6, 8, (CORAL, PLUM, MUTED), 110)
        self._event_text, self._event_color, self._event_detail = "MISS", CORAL, "MISSED · DROPPED"
        self._event_time = self._now

    def _feedback_effect(self, title):
        """抢拍／晚拍／重复／休止敲击：菜刀空劈、食材砸在锅沿上。早＝右沿，晚＝左沿。"""
        label = JUDGE_TEXT.get(title, title)
        color = JUDGE_COLOR.get(title, MUTED)
        self._event_text, self._event_color = label, color
        self._event_detail = self.w.controller.feedback[1]
        self._event_time = self._now
        self._flick_at = self._now
        if hasattr(self, "_slashes"):
            self._slashes.append(Slash(self.launch_x, self.belt_item_y, 34 * self.food_scale,
                                       color, False, 0.0, 0.16))
        if title in ("太早了", "跟拍预备"):
            angle = self.rng.uniform(-0.6, 0.6)
        elif title == "太晚了":
            angle = math.pi + self.rng.uniform(-0.6, 0.6)
        else:
            angle = self.rng.uniform(0, math.tau)
        radius = POT_R * self.pot_scale
        x = self.pot_x + (radius * 0.92 + 10) * math.cos(angle)
        y = self.pot_y + (radius * 0.62 + 10) * math.sin(angle)
        self._splats.append(Splat(x, y, CORAL, 0.0, 1.6, self.rng.uniform(0, 10)))
        self._spawn_particles(x, y, 10, (CORAL, PLUM, CREAM_3), 140)

    def _land(self, item):
        self._landed.append(Landed(
            item.kind, item.size, item.x1, item.y1,
            item.color, item.perfect, 0.0, 3.4,
            sliced=getattr(item, "sliced", True),
            angle=getattr(item, "angle", 0.0),
        ))
        if len(self._landed) > 24:
            self._landed.pop(0)
        self._rings.append(Ring(item.x1, item.y1, item.color,
                                92 if item.perfect else 58, .5, 0, 4 if item.perfect else 2.5))
        colors = (GOLD, CREAM, CORAL, MINT) if item.perfect else (CREAM_2, item.color, CREAM)
        self._spawn_particles(item.x1, item.y1, 26 if item.perfect else 12,
                              colors, 210 if item.perfect else 130)

    def _spawn_result(self, success):
        if success:
            colors = (GOLD, JADE, CORAL, CREAM, MINT, PINK)
            self._spawn_confetti(self.pot_x, self._broth_cy - 30, colors, 140)
        self._rings.append(Ring(self.pot_x, self._broth_cy, GOLD if success else CORAL,
                                240 * self.pot_scale, .9, 0, 5))

    # ---------- 时间线 ----------

    def _timeline_for_slot(self, app, slot, position):
        session = slot.session
        if session.entry_time is None:
            return ([], [], slot.chart)
        if position < session.entry_time:
            events = [(target, "prep") for target in session.preparation_targets]
            rests = []
            if session.score_chart is not None:
                end = session.round_end_time
                events += [(t, "formal") for t in session.score_chart.targets
                           if end is None or t.time < end]
                rests += [r for r in session.score_chart.rests if end is None or r.time < end]
            return events, rests, session.chart
        chart = session.score_chart or slot.chart
        end = session.round_end_time
        events = [(t, "formal") for t in chart.targets if end is None or t.time < end]
        rests = [r for r in chart.rests if end is None or r.time < end]
        return events, rests, chart

    def _timeline(self, app, position):
        """当前应出现在传送带上的 (target, kind)、休止符与拍点所用的 chart。"""
        session = app.session
        if session.entry_time is None:
            return ([], [], app.chart)
        if position < session.entry_time:
            events = [(target, "prep") for target in session.preparation_targets]
            rests = []
            if session.score_chart is not None:
                end = session.round_end_time
                events += [(t, "formal") for t in session.score_chart.targets
                           if end is None or t.time < end]
                rests += [r for r in session.score_chart.rests if end is None or r.time < end]
            return events, rests, session.chart
        chart = session.score_chart or app.chart
        end = session.round_end_time
        events = [(t, "formal") for t in chart.targets if end is None or t.time < end]
        rests = [r for r in chart.rests if end is None or r.time < end]
        return events, rests, chart

    def _belt_position_for(self, app, slot, position, chart):
        if slot.session.entry_time is None and not app.desired_playing:
            return 0.0
        return position

    def _belt_position(self, app, position, chart):
        """未开播时返回静止位置；首次拍手前不展示谱面。"""
        if app.session.entry_time is None and not app.desired_playing:
            return 0.0
        return position

    # ---------- 食材与菜刀造型 ----------

    def _draw_food(self, kind, x, y, size, alpha=255, *, sliced=False, angle=0.0):
        sprites = getattr(self, "_food_sprites", None)
        tex = sprites.get(f"{kind}_{'slice' if sliced else 'whole'}") if sprites else None
        if tex is not None and getattr(self.w, "ctx", None) is not None:
            draw_px = size * (1.28 if sliced else 1.32) * self.w._scale
            sx, sy = self.w._point(x, y)
            rect = arcade.LBWH(sx - draw_px / 2, sy - draw_px / 2, draw_px, draw_px)
            arcade.draw_texture_rect(tex, rect, angle=angle,
                                     alpha=max(0, min(255, int(alpha))))
            return
        draw_food_fallback(self, kind, x, y, size, alpha=alpha, sliced=sliced)

    def _draw_chopping_pad(self, launch_x, band_y, band_h, pad_w):
        pad_h = max(8.0, band_h - 6.0)
        pad_y = band_y + (band_h - pad_h) / 2
        self.w._rounded_fill((launch_x - pad_w / 2, pad_y, pad_w, pad_h), (118, 72, 46), 7)
        self.w._rounded_fill((launch_x - pad_w / 2 + 2, pad_y + 2, pad_w - 4, 4), (168, 114, 76), 2)

    def _draw_knife(self, launch_x, item_y, knife_w, flick_at, *,
                    ready_angle=-40.0, strike_angle=10.0, pivot_y_scale=0.30):
        angle_deg, dy_frac, flash = knife_chop_pose(
            self._now - flick_at, ready_angle=ready_angle, strike_angle=strike_angle,
        )
        draw_w = knife_w
        draw_h = draw_w * KNIFE_ASPECT
        pivot_x = launch_x - draw_w * 0.44
        pivot_y = item_y - draw_w * pivot_y_scale + draw_w * dy_frac
        sprites = getattr(self, "_food_sprites", None)
        tex = sprites.get("knife") if sprites else None
        if tex is not None and getattr(self.w, "ctx", None) is not None:
            cx, cy = knife_draw_center(pivot_x, pivot_y, draw_w, draw_h, angle_deg)
            sx, sy = self.w._point(cx, cy)
            w_px, h_px = draw_w * self.w._scale, draw_h * self.w._scale
            rect = arcade.LBWH(sx - w_px / 2, sy - h_px / 2, w_px, h_px)
            arcade.draw_texture_rect(tex, rect, angle=angle_deg, alpha=255)
        else:
            draw_knife_fallback(self, pivot_x, pivot_y, draw_w, draw_h, angle_deg)

        if flash > 0.05:
            rad = math.radians(angle_deg)
            cos_a, sin_a = math.cos(rad), math.sin(rad)

            def edge_pt(u):
                dx = (u - KNIFE_PIVOT[0]) * draw_w
                dy = (0.74 - KNIFE_PIVOT[1]) * draw_h
                return pivot_x + dx * cos_a - dy * sin_a, pivot_y + dx * sin_a + dy * cos_a

            p0, p1 = edge_pt(0.40), edge_pt(0.92)
            self._line(p0[0], p0[1], p1[0], p1[1], (255, 250, 232, int(235 * flash)), 3.2)

    def _draw_slashes(self):
        for slash in getattr(self, "_slashes", ()):
            p = min(1.0, slash.age / slash.life)
            fade = (1.0 - p) ** 1.4
            if fade <= 0.02:
                continue
            r = slash.size * (0.82 + 0.42 * p)
            arc_cx = slash.x - slash.size * 0.28
            arc_cy = slash.y - slash.size * 0.06
            steps = 7
            start_a, end_a = -1.05, 1.05
            outer, inner = [], []
            for idx in range(steps + 1):
                t = idx / steps
                ang = start_a + (end_a - start_a) * t
                thickness = slash.size * (0.24 * (1.0 - p * 0.65)) * math.sin(t * math.pi)
                outer.append((arc_cx + math.cos(ang) * (r + thickness),
                              arc_cy + math.sin(ang) * (r + thickness)))
                inner.append((arc_cx + math.cos(ang) * (r - thickness * 0.45),
                              arc_cy + math.sin(ang) * (r - thickness * 0.45)))
            self._polygon(outer + list(reversed(inner)),
                          (*slash.color[:3], int((210 if slash.perfect else 170) * fade)))
            core_outer, core_inner = [], []
            for idx in range(steps + 1):
                t = idx / steps
                ang = start_a + (end_a - start_a) * t
                thickness = slash.size * (0.11 * (1.0 - p * 0.7)) * math.sin(t * math.pi)
                core_outer.append((arc_cx + math.cos(ang) * (r + thickness * 0.6),
                                   arc_cy + math.sin(ang) * (r + thickness * 0.6)))
                core_inner.append((arc_cx + math.cos(ang) * (r - thickness * 0.35),
                                   arc_cy + math.sin(ang) * (r - thickness * 0.35)))
            self._polygon(core_outer + list(reversed(core_inner)), (*CREAM, int(235 * fade)))
            if p < 0.45:
                cut_fade = 1.0 - p / 0.45
                self._line(slash.x + slash.size * 0.14, slash.y - slash.size * 0.65,
                           slash.x - slash.size * 0.14, slash.y + slash.size * 0.65,
                           (*CREAM, int(210 * cut_fade)), 2.5)

    # ---------- 场景绘制 ----------

    def _desktop_round_progress(self):
        session = self.w.controller.session
        start, end = session.entry_time, session.round_end_time
        if start is None or end is None or end <= start:
            return 0.0
        return max(0.0, min(1.0, (self._position - start) / (end - start)))

    def _draw_background(self):
        """统一暖夜页眉页脚与暖纸内容区，对齐全幅 8px 网格。"""
        self._rect((0, 0, 1280, 800), NIGHT)
        self._rect((0, DESKTOP_HEADER_Y, 1280, DESKTOP_FOOTER_Y - DESKTOP_HEADER_Y), DESKTOP_PAPER)
        pot_x, pot_y = self._active_pot_center()
        for diameter in range(440, 160, -8):
            warmth = ((440 - diameter) / 280) ** 1.6
            self._ellipse(pot_x, pot_y, diameter, diameter * .6,
                          mix(DESKTOP_PAPER, (104, 44, 34), warmth))
        for ex, ey, _speed, _phase, size, color in self._embers:
            if DESKTOP_HEADER_Y + 10 < ey < DESKTOP_FOOTER_Y - 10:
                self.w._circle(ex, ey, size * .75, (*color, 70))
        for y in (DESKTOP_HEADER_Y, DESKTOP_FOOTER_Y):
            self._line(0, y, 1280, y, MULTI_SEAM, 1.5)
        progress = self._desktop_round_progress()
        if progress > 0:
            self.w._rounded_fill((0, DESKTOP_HEADER_Y - 2, 1280 * progress, 3), GOLD, 1.5)

    def _desktop_button(self, rect, label, key, primary=False):
        left, top, width, height = rect
        self._pill(rect, CORAL if primary else DESKTOP_PAPER,
                   CORAL if primary else MULTI_SEAM, radius=12)
        self._text(("ln-btn", key), label, left + width / 2, top + height / 2,
                   TYPE_BODY, NIGHT if primary else CREAM_2,
                   anchor_x="center", anchor_y="center", bold=True,
                   max_width=max(24, width - 16))

    def _draw_header(self):
        lang = resolve_language(getattr(self, "w", None))
        cy = DESKTOP_HEADER_CENTER_Y
        # 左侧锅与菜刀标志（基准左边距 x=40，垂直居中于 cy=48）
        self._ellipse(60, cy + 8, 40, 14, CORAL)
        self._rect((40, cy, 40, 8), CORAL)
        self._line(43, cy - 4, 78, cy - 4, CREAM, 2.2)
        self._polygon(((52, cy - 11), (62, cy - 16), (64, cy - 12), (54, cy - 7)), GOLD)
        self._polygon(((62, cy - 16), (84, cy - 27), (90, cy - 15), (68, cy - 4)), CREAM)
        self._line(68, cy - 6, 89, cy - 16, GOLD, 2.0)

        self._text("ln-title", t("title", lang=lang), 96, cy, TYPE_H1, CREAM,
                   anchor_y="center", bold=True)
        config = self.w.controller.config
        track_title = track_display_title(music_display_title(config), lang=lang)
        self._text("ln-track", f"♪  {track_title}", 540, cy, TYPE_H3, CREAM_2,
                   anchor_y="center", max_width=360)
        self._text("ln-bpm", f"{config.bpm:g} BPM", 1040, cy, TYPE_H3, GOLD,
                   anchor_x="right", anchor_y="center", bold=True)
        lang_btn = getattr(self.w, "_lang_button", None)
        if lang_btn is not None:
            draw_lang_icon_button(self, lang_btn, lang, dark=True)
        self._desktop_button(self.w._settings_button, t("settings", lang=lang), "settings")

    def _draw_pot_at(self, cx, cy, k, *, details=False):
        r = POT_R * k
        # 灶台与火
        self.w._rounded_fill((cx - 150 * k, cy + r * .7, 300 * k, 44 * k), NIGHT_3, max(8, 16 * k))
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
        # 锅体
        self._ellipse(cx, cy + 16 * k, r * 2.06, r * 1.52, (52, 26, 26))
        self._ellipse(cx, cy, r * 2, r * 1.4, (110, 58, 44) if details else (96, 50, 42))
        if details:
            self._ellipse(cx, cy - 3 * k, r * 1.98, r * 1.36, (134, 74, 52), outline=True)
        self._ellipse(cx, cy - 8 * k, r * 1.86, r * 1.24, (58, 30, 30))
        if details:
            for side in (-1, 1):
                self.w._rounded_fill((cx + side * r * 1.0 - 16 * k, cy - 12 * k, 32 * k, 20 * k),
                                     (110, 58, 44), 9 * k)
        broth_cy = cy + (BROTH_CY - POT_CY) * k
        self._ellipse(cx, broth_cy, BROTH_RX * 2 * k, BROTH_RY * 2 * k, BROTH)
        self._ellipse(cx - 22 * k, broth_cy - 16 * k, BROTH_RX * 1.1 * k, BROTH_RY * .68 * k,
                      (228, 92, 62))
        if details:
            for index in range(7):
                ang = index * 2.4 + .6
                px = cx + math.cos(ang) * BROTH_RX * k * (.35 + .08 * (index % 3))
                py = broth_cy + math.sin(ang) * BROTH_RY * k * (.5 + .1 * (index % 2))
                self._ellipse(px, py, (9 if index % 2 else 6) * k, (4 if index % 2 else 6) * k,
                              (150, 30, 24) if index % 2 else (90, 40, 28))
        pulse = .5 + .5 * math.sin(self._now * 4)
        self._ellipse(cx, broth_cy, BROTH_RX * 1.34 * k, BROTH_RY * 1.34 * k, (*CREAM, 60), outline=True)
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
                rad = (6 + (index % 3) * 4) * k
                self._ellipse(splat.x + math.cos(ang) * 8 * k, splat.y + math.sin(ang) * 5 * k,
                              rad, rad * .7, (*splat.color, int(200 * fade)))
        for index in range(4):
            travel = (self._now * 26 + index * 48) % 150
            sx = cx - 50 * k + index * 34 * k + math.sin(self._now * .6 + index * 1.5) * 12 * k
            self._ellipse(sx, broth_cy - 70 * k - travel * k, (22 + index * 4) * k, 10 * k,
                          (255, 235, 210, int(26 * (1 - travel / 150))))

    def _multi_frame(self, rect, fill, border, width=2.0, radius=12.0):
        x, y, w, h = rect
        if w <= 2 * width or h <= 2 * width:
            return
        self.w._rounded_fill(rect, border, radius)
        self.w._rounded_fill((x + width, y + width, w - 2 * width, h - 2 * width),
                             fill, max(0, radius - width))

    def _multi_item_state(self, session, item, source):
        if source == "prep":
            return session.preparation_states.get(item.index)
        if source == "formal":
            return session.states.get(item.index)
        return None

    def _multi_box_state(self, session, box):
        states = [self._multi_item_state(session, item, source)
                  for item, source in box.notes + box.sustain]
        if session.entry_time is not None:
            states += [session.rest_states.get(rest.index) for rest in box.rests]
        states = [state for state in states if state is not None]
        if not states:
            return None
        return "miss" if "miss" in states else "hit"

    def _draw_compact_beat_lane(self, app, slot, vis, row, position, accent_color, *, paper_bg=NIGHT_2):
        lane_left, launch_x, belt_right = self._active_lane_bounds()
        session = slot.session
        events, rests, chart = self._timeline_for_slot(app, slot, position)
        belt_pos = self._belt_position_for(app, slot, position, chart)
        box_lead = HEAD_W * row.notation_scale * .5 + 12.0
        box_gap = 8.0
        span_left = belt_pos - (launch_x - lane_left + box_lead) / self._speed
        span_right = belt_pos + (belt_right + box_lead - launch_x) / self._speed
        boxes = build_beat_boxes(events, rests, chart, span_left, span_right)
        vis.target_box = {(source, item.index): box.beat
                          for box in boxes for item, source in box.notes}
        preview = session.entry_time is None
        key_prefix = f"p{slot.index}"

        for box in boxes:
            left = self._belt_x_from(box.start, belt_pos, launch_x) - box_lead
            right = self._belt_x_from(box.end, belt_pos, launch_x) - box_lead - box_gap
            if right < lane_left or left > belt_right:
                continue
            clipped_left, clipped_right = max(left, lane_left), min(right, belt_right)
            fade = 1.0
            if right < launch_x:
                fade = (right - lane_left) / max(1.0, launch_x - lane_left)
            fade = min(fade, (belt_right - left) / 140.0)
            fade = max(0.0, min(1.0, fade)) * (.66 if preview else 1.0)
            if session.failed:
                fade *= .45
            if fade <= 0.02 or clipped_right - clipped_left < 20:
                continue

            def ink(color, amount=1.0):
                return mix(paper_bg, color, fade * amount)

            rect = (clipped_left, row.box_top, clipped_right - clipped_left, row.box_h)
            if not box.has_content:
                self._multi_frame(rect, paper_bg, ink(MULTI_SEAM, .55), 1.5, radius=10)
                continue

            current = left <= launch_x <= right + box_gap and not preview and not session.failed
            state = self._multi_box_state(session, box)
            flash = math.exp(-max(0.0, self._now - vis.box_flash.get(box.beat, -10)) * 6)
            fill, border, note_color, width = MULTI_BOX_FILL, mix(MULTI_SEAM, accent_color, .22), CREAM, 1.8
            if state == "hit":
                fill = mix(MULTI_BOX_FILL, JADE, .16 + .24 * flash)
                border = mix(MULTI_SEAM, JADE, .78)
                note_color = MINT
            elif state == "miss":
                fill = mix(MULTI_BOX_FILL, CORAL, .18 + .24 * flash)
                border = CORAL
                note_color = CREAM_3
            elif current:
                fill, border, width = MULTI_BOX_FILL_HI, GOLD, 2.8
            box_fill = ink(fill)
            self._multi_frame(rect, box_fill, ink(border), width, radius=10)

            if box.downbeat and left - box_gap / 2 > lane_left:
                self._line(left - box_gap / 2 - 1, row.box_top - 6, left - box_gap / 2 - 1,
                           row.box_top + row.box_h + 6, ink(CREAM_3, .65), 1.8)
            if slot.index == 0:
                label = box.bar_label
                if label is not None and left > lane_left:
                    self._text(("lane-bar", key_prefix, box.beat), label, left + 8,
                               row.box_top + 4, max(14, round(22 * row.notation_scale)), ink(MUTED))
            if any(source == "prep" for _, source in box.notes) and left >= lane_left:
                self.w._circle(left + 13, row.box_top + 13, 4.5, ink(JADE))

            visible = lambda x: clipped_left + 3 <= x <= clipped_right - 14
            for item, source in box.notes + box.sustain:
                start = self._belt_x_from(item.time, belt_pos, launch_x)
                end = self._belt_x_from(item.time + note_beats(item) * chart.beat_seconds,
                                        belt_pos, launch_x) - 10
                x1, x2 = max(start, clipped_left + 8), min(end, clipped_right - 8)
                if x2 - x1 >= 4:
                    item_state = self._multi_item_state(session, item, source)
                    dcolor = MINT if item_state == "hit" else CORAL if item_state == "miss" else GOLD
                    self.w._rounded_fill((x1, row.duration_y - 2, x2 - x1, 4), ink(dcolor, .45), 2)

            beams = beam_groups(box)
            beamed = {(item.index, source) for group in beams for item, source in group}
            for item, source in box.notes:
                x = self._belt_x_from(item.time, belt_pos, launch_x)
                if visible(x):
                    item_state = self._multi_item_state(session, item, source)
                    color = MINT if item_state == "hit" else CORAL if item_state == "miss" else note_color
                    self.draw_note(item, x, row.head_y, ink(color), box_fill,
                                   beamed=(item.index, source) in beamed, scale=row.notation_scale)
            for group in beams:
                xs = [self._belt_x_from(item.time, belt_pos, launch_x) for item, _ in group]
                if all(visible(x) for x in xs):
                    self.draw_beam(group, xs, row.head_y, ink(note_color), scale=row.notation_scale)
            for rest in box.rests:
                x = self._belt_x_from(rest.time, belt_pos, launch_x) + 4
                if visible(x):
                    rest_state = session.rest_states.get(rest.index) if not preview else None
                    self.draw_rest(rest, x, row.rest_y, row.rest_size,
                                   ink(CORAL if rest_state == "miss" else note_color, .9),
                                   key_prefix=key_prefix)

    def _draw_compact_belt(self, app, slot, vis, row, position, accent_color):
        lane_left, launch_x, belt_right = self._active_lane_bounds()
        belt_rect = (launch_x, row.belt_top, belt_right - launch_x, row.belt_h)
        x, y, width, height = belt_rect
        session = slot.session
        events, rests, chart = self._timeline_for_slot(app, slot, position)
        belt_pos = self._belt_position_for(app, slot, position, chart)
        content_right = belt_right - self.belt_right_padding
        border_color = mix((120, 72, 52), accent_color, .38)
        self.w._card(belt_rect, NIGHT_2, radius=14, border=border_color)
        pad_y = max(5.0, height * .14)
        band = (x + 10, y + pad_y, width - 20, height - pad_y * 2)
        self.w._rounded_fill(band, (64, 37, 33), 10)

        stripe = 40
        sx = x + 10 - (belt_pos * self._speed) % stripe
        while sx < x + width - 10:
            self._line(sx, band[1] + 3, sx, band[1] + band[3] - 3, (86, 50, 44), 1.5)
            sx += stripe

        beat_s = chart.beat_seconds
        show_ticks = session.entry_time is not None or bool(events) or bool(rests)
        if show_ticks:
            n0 = max(0, int((belt_pos - 0.5 - chart.start) / beat_s))
            n1 = int((belt_pos + (content_right - launch_x) / self._speed - chart.start) / beat_s) + 2
            for n in range(n0, n1):
                bx = self._belt_x_from(chart.start + n * beat_s, belt_pos, launch_x)
                if bx < launch_x - 8 or bx + 1.5 > content_right:
                    continue
                is_bar = n % chart.beats_per_bar == 0
                color = (*GOLD, 160) if is_bar else (150, 100, 84, 95)
                self._line(bx, band[1] + 1, bx, band[1] + band[3] - 1, color, 2.2 if is_bar else 1.2)

        for rest in rests:
            if session.rest_states.get(rest.index) is not None:
                continue
            rx = self._belt_x_from(rest.time, belt_pos, launch_x)
            if launch_x - 16 <= rx <= content_right - 12:
                self._ellipse(rx, row.belt_item_y, 14 * row.food_scale, 9 * row.food_scale,
                              (*MUTED, 85), outline=True)

        for gx, gy, gkind, gsize, gage in vis.ghosts:
            fade = 1 - gage / 0.6
            ghost_x = gx - 50 * gage
            if ghost_x + gsize * .55 <= content_right:
                self._draw_food(gkind, ghost_x, gy, gsize, alpha=int(180 * fade))

        snapshot = []
        for target, kind_name in events:
            states = session.preparation_states if kind_name == "prep" else session.states
            if states.get(target.index) is not None:
                continue
            bx = self._belt_x_from(target.time, belt_pos, launch_x)
            if bx < launch_x - 40 or bx > content_right:
                continue
            kind, size = self._food_for_scaled(target, row.food_scale)
            if bx + size * .55 > content_right:
                continue
            alpha = 255 if kind_name != "preview" else 160
            if session.failed:
                alpha = int(alpha * .45)
            beats = float(target.duration_beats or 0)
            if beats > 1.05:
                tail = min((beats - 1) * beat_s * self._speed, content_right - bx)
                if tail > 4:
                    self.w._rounded_fill((bx, row.belt_item_y + size * .26, tail, 5), (*GOLD, 110), 2.5)
            self._ellipse(bx, row.belt_item_y + size * .48, size * .75, size * .18, (10, 5, 9, 65))
            if abs(bx - launch_x) < 22 and kind_name != "preview" and not session.failed:
                ring_pulse = .5 + .5 * math.sin(self._now * 7)
                self._ellipse(bx, row.belt_item_y, size * 1.45 + ring_pulse * 4,
                              size * 1.25 + ring_pulse * 3, (*GOLD, 170), outline=True)
            self._draw_food(kind, bx, row.belt_item_y, size, alpha=alpha)
            snapshot.append((bx, row.belt_item_y, kind, size))
            if kind_name == "prep":
                self._ellipse(bx, row.belt_item_y + size * .58, size * .45, 4, (*JADE, 160))
        vis.belt_snapshot = tuple(snapshot)

        # 砧板垫、带内金线与小型菜刀
        self._draw_chopping_pad(launch_x, band[1], band[3], 34.0 * row.food_scale)
        line_pulse = .5 + .5 * math.sin(self._now * 5)
        self.w._rounded_fill((launch_x - 3, y + 4, 6, height - 8),
                             (*GOLD, 145 + int(70 * line_pulse)), 3)
        self._draw_knife(
            launch_x, row.belt_item_y, min(86.0, row.belt_h * 1.48), vis.flick_at,
            ready_angle=-28.0, strike_angle=10.0, pivot_y_scale=0.22,
        )

        if session.failed:
            self._rect((lane_left, row.row_top, belt_right - lane_left,
                        row.belt_top + row.belt_h - row.row_top), (16, 8, 13, 130))

    def _draw_multi_judgment_line(self, rows):
        _, launch_x, _ = self._active_lane_bounds()
        top = rows[0].box_top - 10
        bottom = rows[-1].belt_top + rows[-1].belt_h + 6
        self._line(launch_x, top, launch_x, bottom, (*GOLD, 220), 3.5)
        self._polygon(((launch_x - 8, top - 9), (launch_x + 8, top - 9), (launch_x, top)), GOLD)

    def _footer_hint(self, app):
        lang = resolve_language(getattr(self, "w", None))
        if self._is_multiplayer(app):
            keys = " / ".join(PLAYER_KEY_HINTS[:self.w.controller.player_count])
            return t("keys_multi", lang=lang, keys=keys)
        return super()._footer_hint(app)

    def _draw_multi_desktop_waiting(self, app, slots, lang):
        keys = " / ".join(PLAYER_KEY_HINTS[:len(slots)])
        playing = app.desired_playing
        box_left, box_top, box_w, box_h = 468, 136, 788, 520
        self._multi_frame((box_left, box_top, box_w, box_h), MULTI_BOX_FILL,
                          GOLD if playing else MULTI_SEAM, 2.5 if playing else 2.0, radius=18)
        cx = box_left + box_w / 2
        chip_w, gap = 166, 22
        total_w = len(slots) * chip_w + max(0, len(slots) - 1) * gap
        x0 = cx - total_w / 2
        for idx, slot in enumerate(slots):
            accent = PLAYER_COLORS[slot.index % len(PLAYER_COLORS)]
            pname = player_display_name(slot.name, slot.index, lang=lang)
            key_hint = PLAYER_KEY_HINTS[slot.index % len(PLAYER_KEY_HINTS)]
            rx = x0 + idx * (chip_w + gap)
            self._pill((rx, 260, chip_w, 40), mix(DESKTOP_PAPER, accent, .24), accent, radius=12)
            self._text(("mp-wait-chip", idx), f"{pname} [{key_hint}]", rx + chip_w / 2, 280,
                       TYPE_LABEL, CREAM, anchor_x="center", anchor_y="center", bold=True,
                       max_width=chip_w - 16)
        rejection = next((s.session.start_rejection for s in slots if s.session.start_rejection), None)
        if not playing:
            headline = t("enter_to_play", lang=lang)
            subline = t("clap_hint_multi", lang=lang)
            hcolor = CREAM
        else:
            headline = t("multi_waiting_clap", lang=lang)
            subline = (translate_start_rejection(rejection, app.feedback[1], lang=lang)
                       if rejection else t("clap_hint_multi", lang=lang))
            hcolor = GOLD
        self._text("mp-wait-title", headline, cx, 352, TYPE_H2, hcolor,
                   anchor_x="center", anchor_y="center", bold=True, max_width=720)
        self._text("mp-wait-sub", subline, cx, 396, TYPE_BODY, CREAM_2 if playing else MUTED,
                   anchor_x="center", anchor_y="center", max_width=720)
        self._text("mp-wait-keys", t("keys_multi_card", lang=lang, keys=keys), cx, 456,
                   TYPE_LABEL, GOLD, anchor_x="center", anchor_y="center", bold=True, max_width=720)

    def _draw_multi_desktop(self):
        lang = resolve_language(getattr(self, "w", None))
        app = self.w.controller
        slots = self._player_slots(app)
        visuals = self._ensure_player_visuals(len(slots))
        rows = self._active_rows(len(slots))
        self._draw_background()
        self._draw_header()

        # 左侧成绩卡（纵排对齐 x=40）+ 左下共享火锅
        card_x, card_w = DESKTOP_MARGIN_X, 328
        card_h = 72 if len(slots) == 3 else 104
        card_y0 = 116 if len(slots) == 3 else 120
        card_gap = 8 if len(slots) == 3 else 12
        for slot, vis in zip(slots, visuals):
            accent = PLAYER_COLORS[slot.index % len(PLAYER_COLORS)]
            cy = card_y0 + slot.index * (card_h + card_gap)
            border = CORAL if slot.session.failed else mix(MULTI_SEAM, accent, .5)
            self.w._card((card_x, cy, card_w, card_h), MULTI_BOX_FILL, radius=14, border=border)
            self.w._rounded_fill((card_x + 2, cy + 8, 6, card_h - 16), accent, 3)
            key_hint = PLAYER_KEY_HINTS[slot.index % len(PLAYER_KEY_HINTS)]
            pname = player_display_name(slot.name, slot.index, lang=lang)
            top_row_y = cy + 22
            bot_row_y = cy + card_h - 18
            self._text(("mp-card-name", slot.index), f"{pname}  [{key_hint}]",
                       card_x + 18, top_row_y, TYPE_LABEL, CREAM,
                       anchor_y="center", bold=True, max_width=card_w - 114)
            if slot.session.failed:
                self._text(("mp-card-combo", slot.index), t("out", lang=lang), card_x + card_w - 16, top_row_y,
                           TYPE_LABEL, CORAL, anchor_x="right", anchor_y="center", bold=True)
            elif slot.session.finished:
                self._text(("mp-card-combo", slot.index), t("done", lang=lang), card_x + card_w - 16, top_row_y,
                           TYPE_LABEL, MINT, anchor_x="right", anchor_y="center", bold=True)
            else:
                pop = 1 + .16 * math.exp(-(self._now - vis.combo_pop) * 10) if vis.combo_pop else 1
                self._text(("mp-card-combo", slot.index), f"×{vis.combo}",
                           card_x + card_w - 16, top_row_y, round(TYPE_H3 * pop),
                           GOLD if vis.combo else MUTED, anchor_x="right", anchor_y="center", bold=True)
            acc = f"{slot.session.accuracy:.0%}" if slot.session.accuracy is not None else "—"
            self._text(("mp-card-hme", slot.index),
                       t("desktop_hme", lang=lang, hits=slot.session.hits,
                         misses=slot.session.misses, mistakes=slot.session.mistakes),
                       card_x + 18, bot_row_y, TYPE_CAPTION, MUTED,
                       anchor_y="center", max_width=card_w - 92)
            self._text(("mp-card-acc", slot.index), acc, card_x + card_w - 16, bot_row_y,
                       TYPE_LABEL, GOLD, anchor_x="right", anchor_y="center", bold=True)

        pot_x, pot_y = self._active_pot_center()
        self._draw_pot_at(pot_x, pot_y, self._active_pot_scale(), details=True)

        # 右侧三行节拍框与窄食材传送带（首次拍手前仅展示提示）
        _, launch_x, belt_right = self._active_lane_bounds()
        started = getattr(app, "round_started", any(s.session.entry_time is not None for s in slots))
        phase = app.round_phase_at(self._position) if hasattr(app, "round_phase_at") else ("playing" if started else "waiting")
        first_active = next((s for s in slots if not s.session.finished), slots[0])
        indicator = preparation_indicator(first_active.session, self._position)
        if indicator is not None:
            phase_text = t("prep_count", lang=lang, remaining=indicator.remaining)
            for idx, light in enumerate(indicator.lights):
                lcolor = JADE if light in ("hit", "current_hit") else GOLD if light == "current" else NIGHT_3
                self.w._circle(600 + idx * 24, 114, 6, lcolor)
        elif phase == "playing":
            bar = self._top[0].bar if self._top else 1
            phase_text = t("bar_n", lang=lang, bar=bar)
        else:
            phase_text = {
                "waiting": t("waiting_clap_short", lang=lang) if app.desired_playing else t("ready_to_play", lang=lang),
                "lead_in": t("phase_lead_in", lang=lang),
                "completed": t("phase_complete", lang=lang),
                "failed": t("round_over", lang=lang),
            }.get(phase, "")
        self._text("mp-phase", phase_text, 468, 114,
                   TYPE_LABEL, CREAM_2, anchor_y="center", bold=True)

        source = app.clap_input
        if source is not None:
            st_key, c_tok = joycon_status(source, lang=lang, show_players=True)
            in_color = {"JADE": JADE, "GOLD": GOLD, "CORAL": CORAL}.get(c_tok, MUTED)
            self._text("mp-input-status", st_key, belt_right, 114, TYPE_CAPTION, in_color,
                       anchor_x="right", anchor_y="center", max_width=460)

        if not started:
            self._draw_multi_desktop_waiting(app, slots, lang)
        else:
            for slot, vis, row in zip(slots, visuals, rows):
                accent = PLAYER_COLORS[slot.index % len(PLAYER_COLORS)]
                self._draw_compact_belt(app, slot, vis, row, self._position, accent)
                self._draw_compact_beat_lane(app, slot, vis, row, self._position, accent,
                                             paper_bg=DESKTOP_PAPER)
                badge_mid = row.row_top + (row.belt_top + row.belt_h - row.row_top) / 2
                self._pill((378, badge_mid - 26, 82, 26), mix(DESKTOP_PAPER, accent, .22), accent, radius=10)
                self._text(("mp-row-tag", slot.index), player_short_tag(slot.index, lang=lang),
                           419, badge_mid - 13, TYPE_CAPTION, CREAM,
                           anchor_x="center", anchor_y="center", bold=True, max_width=74)
                if vis.event_text and self._now - vis.event_time < 0.9:
                    fb_title = stage_label(vis.event_text, lang=lang, failed_as_out=True)
                    age = self._now - vis.event_time
                    pop = 1 + .15 * math.exp(-age * 9)
                    self._text(("mp-row-fb", slot.index), fb_title, 419, badge_mid + 14,
                               round(TYPE_BODY * pop), vis.event_color,
                               anchor_x="center", anchor_y="center", bold=True, max_width=84)
                    if vis.event_detail:
                        fb_detail = stage_detail(vis.event_detail, lang=lang)
                        if fb_detail:
                            self._text(("mp-row-detail", slot.index), fb_detail, 419, badge_mid + 34,
                                       TYPE_CAPTION, MUTED, anchor_x="center", anchor_y="center",
                                       max_width=84)

            self._draw_multi_judgment_line(rows)
            self._text("mp-lane-hint", t("lane_hint", lang=lang), launch_x, 676,
                       TYPE_LABEL, GOLD, anchor_y="center", bold=True)
            self._text("mp-rest-hint", t("rest_hint", lang=lang), belt_right, 676,
                       TYPE_CAPTION, MUTED, anchor_x="right", anchor_y="center")
        self._draw_flying()
        self._draw_footer()
        self._draw_effects()
        self._draw_multi_overlays(slots)
        self._draw_confetti()

    def _draw_multi_overlays(self, slots):
        lang = resolve_language(getattr(self, "w", None))
        app = self.w.controller
        if app.paused:
            self._rect((0, DESKTOP_HEADER_Y, 1280, DESKTOP_FOOTER_Y - DESKTOP_HEADER_Y), (16, 8, 13, 212))
            self._text("ln-pause-title", t("paused", lang=lang), 640, 354,
                       TYPE_KPI, GOLD, anchor_x="center", anchor_y="center", bold=True)
            self._text("ln-pause-sub", t("pause_hint", lang=lang), 640, 414,
                       TYPE_H3, CREAM, anchor_x="center", anchor_y="center")
            return
        if not app.desired_playing and not getattr(app, "round_started", False):
            return
        if getattr(app, "round_finished", False):
            success = getattr(app, "round_any_succeeded", False)
            self._rect((0, DESKTOP_HEADER_Y, 1280, DESKTOP_FOOTER_Y - DESKTOP_HEADER_Y), (16, 8, 13, 212))
            self._text("ln-finish-title", t("complete", lang=lang) if success else t("try_again", lang=lang),
                       640, 340, TYPE_KPI, MINT if success else CORAL,
                       anchor_x="center", anchor_y="center", bold=True)
            out_label = t("out", lang=lang) if lang == "en" else "出局"
            summary = "   ".join(
                f"{player_display_name(s.name, s.index, lang=lang)}: "
                f"{out_label if s.session.failed else (f'{s.session.accuracy:.0%}' if s.session.accuracy is not None else '—')}"
                for s in slots
            )
            self._text("ln-finish-detail", summary, 640, 404, TYPE_H3, CREAM,
                       anchor_x="center", anchor_y="center", max_width=1080)
            self._text("ln-finish-hint", t("any_player_next_round", lang=lang), 640, 446,
                       TYPE_BODY, MUTED, anchor_x="center", anchor_y="center")
    def _draw_pot(self):
        cx, cy = self.pot_x, POT_CY
        # 灶台与火
        self.w._rounded_fill((cx - 150, cy + POT_R * .7, 300, 48), NIGHT_3, 18)
        base_y = cy + POT_R * .7 + 36
        for index, (offset, width, height, outer, phase) in enumerate((
            (-70, 32, 62, CORAL, .2),
            (-35, 38, 78, GOLD, 1.1),
            (0, 44, 92, CORAL, 2.4),
            (38, 36, 72, GOLD, 3.3),
            (72, 30, 58, CORAL, 4.1),
        )):
            sway = math.sin(self._now * 5.5 + phase) * (3 if index % 2 else 2)
            x = cx + offset + sway
            self._ellipse(x, base_y - height * .20, width, height * .72, outer)
            inner_color = GOLD if outer == CORAL else CREAM_2
            self._ellipse(x + sway * .25, base_y - height * .38,
                          width * .44, height * .42, inner_color)
        # 锅体、铜沿描边与双耳
        self._ellipse(cx, cy + 16, POT_R * 2.06, POT_R * 1.52, (52, 26, 26))
        self._ellipse(cx, cy, POT_R * 2, POT_R * 1.4, (110, 58, 44))
        self._ellipse(cx, cy - 3, POT_R * 1.98, POT_R * 1.36, (134, 74, 52), outline=True)
        self._ellipse(cx, cy - 8, POT_R * 1.86, POT_R * 1.24, (58, 30, 30))
        for side in (-1, 1):
            self.w._rounded_fill((cx + side * POT_R - 16, cy - 12, 32, 20), (110, 58, 44), 9)
        # 汤与靶心、红油花椒与辣椒段
        self._ellipse(cx, BROTH_CY, BROTH_RX * 2, BROTH_RY * 2, BROTH)
        self._ellipse(cx - 22, BROTH_CY - 16, BROTH_RX * 1.1, BROTH_RY * .68, (228, 92, 62))
        for index in range(7):
            ang = index * 2.4 + .6
            px = cx + math.cos(ang) * BROTH_RX * (.35 + .08 * (index % 3))
            py = BROTH_CY + math.sin(ang) * BROTH_RY * (.5 + .1 * (index % 2))
            self._ellipse(px, py, 9 if index % 2 else 6, 4 if index % 2 else 6,
                          (150, 30, 24) if index % 2 else (90, 40, 28))
        pulse = .5 + .5 * math.sin(self._now * 4)
        self._ellipse(cx, BROTH_CY, BROTH_RX * 1.34, BROTH_RY * 1.34, (*CREAM, 60), outline=True)
        self._ellipse(cx, BROTH_CY, PERFECT_RX * 2 * (1 + .07 * pulse),
                      PERFECT_RY * 2 * (1 + .07 * pulse), (*GOLD, 210), outline=True)
        # 锅里已落入的食材切片
        for item in self._landed:
            fade = 1 - (item.age / item.life) ** 2
            bob = math.sin(self._now * 2.2 + item.x * .05) * 2
            self._draw_food(
                item.kind, item.x, item.y + bob, item.size * .96,
                alpha=int(255 * fade),
                sliced=getattr(item, "sliced", True),
                angle=getattr(item, "angle", 0.0),
            )
        # 锅沿上的砸痕
        for splat in self._splats:
            fade = 1 - splat.age / splat.life
            color = (*splat.color, int(200 * fade))
            for index in range(4):
                ang = splat.seed + index * 1.7
                r = 6 + (index % 3) * 4
                self._ellipse(splat.x + math.cos(ang) * 8, splat.y + math.sin(ang) * 5,
                              r, r * .7, color)
        # 蒸汽
        for index in range(4):
            phase = self._now * .6 + index * 1.5
            sx = cx - 50 + index * 34 + math.sin(phase) * 12
            sy = BROTH_CY - 70 - (self._now * 26 + index * 48) % 150
            fade = 1 - ((self._now * 26 + index * 48) % 150) / 150
            self._ellipse(sx, sy, 22 + index * 4, 10, (255, 235, 210, int(26 * fade)))

    def _draw_launcher(self):
        # 菜刀悬于切菜线左上方，拍手瞬间快速下劈切片
        self._draw_knife(
            self.launch_x, self.belt_item_y, 108.0 * self.food_scale, self._flick_at,
            ready_angle=-40.0, strike_angle=10.0, pivot_y_scale=0.30,
        )

    def _draw_belt(self, app, position):
        x, y, width, height = self._belt_rect
        session = app.session
        draw_rhythm = self.belt_notation and session.phase_at(position) in ("preparing", "playing")
        events, rests, chart = self._timeline(app, position)
        belt_pos = self._belt_position(app, position, chart)
        # 外框与带面
        self.w._card(self._belt_rect, NIGHT_2, radius=26, border=(120, 72, 52))
        band = (x + 16, y + 50, width - 32, 66)
        self.w._rounded_fill(band, (64, 37, 33), 16)
        # 随音乐滚动的带面条纹
        stripe = 46
        sx = x + 14 - (belt_pos * self._speed) % stripe
        while sx < x + width - 14:
            self._line(sx, band[1] + 5, sx, band[1] + band[3] - 5, (86, 50, 44), 2)
            sx += stripe
        # 拍点刻度：小节线亮、拍线淡（未开始且无目标时不显示）
        beat_s = chart.beat_seconds
        show_ticks = session.entry_time is not None or bool(events) or bool(rests)
        staff_bar_lines = []
        if show_ticks:
            n0 = max(0, int((belt_pos - 0.5 - chart.start) / beat_s))
            n1 = int((belt_pos + (self._belt_event_right - self.launch_x) / self._speed - chart.start) / beat_s) + 2
            for n in range(n0, n1):
                bx = self._belt_x(chart.start + n * beat_s, belt_pos)
                tick_margin = 1.5 if self.clip_belt else 0
                if bx < self.launch_x - 16 or bx + tick_margin > self._belt_tick_right:
                    continue
                is_bar = n % chart.beats_per_bar == 0
                color = (*GOLD, 170) if is_bar else (150, 100, 84, 110)
                self._line(bx, band[1] + 2, bx, band[1] + band[3] - 2, color, 3 if is_bar else 1.5)
                if is_bar:
                    staff_bar_lines.append(bx)
        event_positions = {}
        event_targets = {}
        for target, kind_name in events:
            event_key = (kind_name, target.index)
            event_positions[event_key] = self._belt_x(target.time, belt_pos)
            event_targets[event_key] = target
        beamed_pairs = self._beamed_eighth_pairs(events, rests, beat_s)
        beamed_keys = {key for pair in beamed_pairs for key in pair}
        # 休止符：淡圈提示“这里别拍”
        for rest in rests:
            if session.rest_states.get(rest.index) is not None:
                continue
            rx = self._belt_x(rest.time, belt_pos)
            rest_margin = (20 + rest.dots * 8) * self.notation_scale if self.clip_belt else 0
            rest_right = self._belt_tick_right - rest_margin
            if self.launch_x - 30 <= rx <= rest_right:
                self._ellipse(rx, BELT_ITEM_Y, 20 * self.notation_scale, 13 * self.notation_scale,
                              (*MUTED, 90), outline=True)
                if draw_rhythm:
                    self._draw_belt_rhythm(rest, rx, rest=True)
        # 旧盘残影：开播／启动瞬间向左滑出并淡出
        for gx, gy, gkind, gsize, gage in self._ghosts:
            fade = 1 - gage / 0.6
            ghost_x = gx - 60 * gage
            if not self.clip_belt or ghost_x + gsize * .55 <= self._belt_content_right:
                self._draw_food(gkind, ghost_x, gy, gsize, alpha=int(200 * fade))
        # 食材
        snapshot = []
        for target, kind_name in events:
            states = session.preparation_states if kind_name == "prep" else session.states
            if states.get(target.index) is not None:
                continue
            bx = event_positions[(kind_name, target.index)]
            # 先粗筛整曲中的屏外目标，再计算食材尺寸与精确可见边界。
            if bx < self.launch_x - 80 or bx > self._belt_event_right:
                continue
            kind, size = self._food_for(target)
            right_extent = max(size * .55,
                               (20 + target.dots * 6) * self.notation_scale if draw_rhythm else 0)
            if self.clip_belt and bx + right_extent > self._belt_content_right:
                continue
            alpha = 255 if kind_name != "preview" else 170
            beats = float(target.duration_beats or 0)
            if beats > 1.05:  # 长音拖尾
                tail = (beats - 1) * beat_s * self._speed
                if self.clip_belt:
                    tail = min(tail, self._belt_content_right - bx)
                self.w._rounded_fill((bx, BELT_ITEM_Y + size * .3, tail, 8), (*GOLD, 110), 4)
            self._ellipse(bx, BELT_ITEM_Y + size * .52, size * .8, size * .2, (10, 5, 9, 70))
            if abs(bx - self.launch_x) < 30 and kind_name != "preview":
                ring_pulse = .5 + .5 * math.sin(self._now * 7)
                self._ellipse(bx, BELT_ITEM_Y, size * 1.5 + ring_pulse * 6,
                              size * 1.3 + ring_pulse * 5, (*GOLD, 170), outline=True)
            self._draw_food(kind, bx, BELT_ITEM_Y, size, alpha=alpha)
            rhythm_key = (kind_name, target.index)
            if draw_rhythm:
                self._draw_belt_rhythm(target, bx, beamed=rhythm_key in beamed_keys)
            snapshot.append((bx, BELT_ITEM_Y, kind, size))
            if kind_name == "prep":
                self._ellipse(bx, BELT_ITEM_Y + size * .62, size * .5, 5, (*JADE, 160))
        if draw_rhythm:
            for first, second in beamed_pairs:
                first_target = event_targets[first]
                second_target = event_targets[second]
                first_x = self._belt_stem_x(first_target, event_positions[first])
                second_x = self._belt_stem_x(second_target, event_positions[second])
                beam_left, beam_right = sorted((first_x, second_x))
                beam_left = max(beam_left, self.launch_x - 80)
                beam_margin = 2.5 * self.notation_scale if self.clip_belt else 0
                beam_right = min(beam_right, self._belt_event_right - beam_margin)
                if beam_left < beam_right:
                    self._line(beam_left, self._notation_top, beam_right, self._notation_top,
                               CREAM, 5 * self.notation_scale)
        for bx in staff_bar_lines if self.belt_notation else ():
            self._line(bx, self._notation_top, bx, 270, (255, 244, 224, 150), 1.5)
        self._belt_snapshot = tuple(snapshot)
        # 砧板与切菜发射线
        self._draw_chopping_pad(self.launch_x, band[1], band[3], 42.0 * self.food_scale)
        line_pulse = .5 + .5 * math.sin(self._now * 5)
        self.w._rounded_fill((self.launch_x - 4, y + 32, 8, height - 44),
                             (*GOLD, 150 + int(70 * line_pulse)), 4)
        self._draw_belt_labels(session, position)

    def _draw_belt_labels(self, session, position):
        if session.entry_time is None:
            return
        # 连接节拍框判定线与传送带金线，避免菜刀遮挡文字标签。
        for y in range(354, BELT_RECT[1] + 28, 12):
            self._line(self.launch_x, y, self.launch_x, y + 6, GOLD, 2.5)

    def _draw_flying(self):
        for drop in getattr(self, "_dropped", ()):
            fade = max(0.0, 1.0 - drop.age / drop.life)
            self._draw_food(
                drop.kind, drop.x, drop.y, drop.size,
                alpha=int(255 * fade), sliced=False, angle=getattr(drop, "angle", 0.0),
            )
        for item in self._flying:
            p = min(1.0, item.age / item.duration)

            def arc_pos(q):
                return (item.x0 + (item.x1 - item.x0) * q,
                        item.y0 + (item.y1 - item.y0) * q - item.arc * 4 * q * (1 - q))

            x, y = arc_pos(p)
            # 多层残影沿弧线拖尾，越靠后越淡越小
            for k in range(4, 0, -1):
                q = p - k * 0.055
                if q <= 0.02:
                    continue
                gx, gy = arc_pos(q)
                fade = (1 - k / 5) * (0.55 if item.perfect else 0.4)
                trail_color = GOLD if item.perfect else item.color
                self._ellipse(gx, gy, item.size * .55 * (1 - k * .12),
                              item.size * .44 * (1 - k * .12), (*trail_color, int(160 * fade)))
            # 速度线：沿飞行方向拖一条短痕
            if 0.05 < p < 0.95:
                qx, qy = arc_pos(max(0.0, p - 0.06))
                self._line(qx, qy, x, y, (*CREAM, 90), 2)
            # 起跳时横向压扁拉伸，下落前恢复正常，切片旋转飞向锅心
            stretch = 1 + .22 * max(0.0, 1 - p * 3)
            wobble = 1 + .08 * math.sin(p * math.pi * 3)
            self._draw_food(
                item.kind, x, y, item.size * wobble * stretch,
                sliced=getattr(item, "sliced", True),
                angle=getattr(item, "angle", 0.0),
            )
        for piece in getattr(self, "_cut_pieces", ()):
            fade = max(0.0, 1.0 - piece.age / piece.life)
            self._draw_food(
                piece.kind, piece.x, piece.y, piece.size,
                alpha=int(240 * fade), sliced=True, angle=piece.angle,
            )
        self._draw_slashes()

    # ---------- HUD ----------

    def _draw_stats_card(self):
        lang = resolve_language(getattr(self, "w", None))
        self.w._card((DESKTOP_MARGIN_X, 120, 268, 200), MULTI_BOX_FILL, radius=16, border=MULTI_SEAM)
        session = self.w.controller.session
        indicator = preparation_indicator(session, self._position)
        if indicator is not None:
            self._text("ln-count-label", t("get_ready", lang=lang), 60, 140,
                       TYPE_LABEL, CREAM_2, anchor_y="center", bold=True)
            self._text("ln-count", indicator.remaining, 60, 180, TYPE_KPI, GOLD,
                       anchor_y="center", bold=True)
            self._line(60, 216, 288, 216, MULTI_SEAM, 1.5)
            self._text("ln-prep-action", t("clap_every_beat", lang=lang), 60, 250,
                       TYPE_BODY, CREAM, anchor_y="center", bold=True, max_width=228)
            return
        self._text("ln-combo-label", t("combo", lang=lang), 60, 140,
                   TYPE_LABEL, CREAM_2, anchor_y="center", bold=True)
        pop = 1 + .16 * math.exp(-(self._now - self._combo_pop) * 10) if self._combo_pop else 1
        self._text("ln-combo", f"×{self._combo}", 60, 180, round(TYPE_KPI * pop),
                   GOLD if self._combo else MUTED, anchor_y="center", bold=True, max_width=228)
        self._line(60, 212, 288, 212, MULTI_SEAM, 1.5)
        accuracy = f"{session.accuracy:.0%}" if session.accuracy is not None else "—"
        rows = (
            (t("hits", lang=lang), session.hits),
            (t("misses", lang=lang), session.misses),
            (t("errors", lang=lang), session.mistakes),
            (t("accuracy", lang=lang), accuracy),
        )
        for row_idx, (label, value) in enumerate(rows):
            y = 232 + row_idx * 22
            self._text(("ln-stat-label", row_idx), label, 60, y, TYPE_LABEL, MUTED, anchor_y="center")
            self._text(("ln-stat-val", row_idx), str(value), 288, y, TYPE_LABEL, CREAM,
                       anchor_x="right", anchor_y="center", bold=True, max_width=130)

    def _draw_status_strip(self):
        """传送带下方操作提示：首次拍手前显示引导，开始后显示金线与休止提示。"""
        lang = resolve_language(getattr(self, "w", None))
        session = self.w.controller.session
        if session.entry_time is None:
            self._text("ln-lane-hint", t("waiting_strip_hint", lang=lang),
                       self.launch_x, 532, TYPE_LABEL, MUTED, anchor_y="center", max_width=700)
            return
        self._text("ln-lane-hint", t("lane_hint", lang=lang), self.launch_x, 532,
                   TYPE_LABEL, GOLD, anchor_y="center", bold=True)
        self._text("ln-rest-hint", t("rest_hint", lang=lang), self.belt_right, 532,
                   TYPE_CAPTION, MUTED, anchor_x="right", anchor_y="center")

    def _footer_hint(self, app):
        lang = resolve_language(getattr(self, "w", None))
        if self._is_multiplayer(app):
            keys = " / ".join(PLAYER_KEY_HINTS[:self.w.controller.player_count])
            return t("keys_multi", lang=lang, keys=keys)
        return t("keys_1p", lang=lang)

    def _draw_footer(self):
        lang = resolve_language(getattr(self, "w", None))
        app = self.w.controller
        cy = DESKTOP_FOOTER_CENTER_Y
        action_keys = {"start": "play", "toggle_pause": "pause", "reset_round": "reset"}
        for rect, label, action, primary in self.w._game_buttons():
            if action == "start" and (app.desired_playing or app.paused):
                label = t("replay", lang=lang)
            elif action == "toggle_pause" and app.paused:
                label = t("resume", lang=lang)
            else:
                label = t(action_keys.get(action, label), lang=lang)
            self._desktop_button(rect, label, action, primary)
        self._text("ln-footer-keys", self._footer_hint(app), self.launch_x, cy,
                   TYPE_BODY, CREAM_2, anchor_y="center", max_width=460)
        source = app.clap_input
        status, token = joycon_status(source, lang=lang)
        color = {"JADE": JADE, "GOLD": GOLD, "CORAL": CORAL}.get(token, MUTED)
        latency = app.engine.latency_ms
        if latency > 0:
            self._text("ln-footer-input", status, DESKTOP_RIGHT_X, cy - 10,
                       TYPE_LABEL, color, anchor_x="right", anchor_y="center", bold=True)
            lcolor = CORAL if latency > 30 else MUTED
            hint = t("wired_hint", lang=lang) if latency > 30 else ""
            self._text("ln-footer-latency",
                       t("output_latency", lang=lang, ms=f"{latency:.0f}") + hint,
                       DESKTOP_RIGHT_X, cy + 12, TYPE_CAPTION, lcolor,
                       anchor_x="right", anchor_y="center")
        else:
            self._text("ln-footer-input", status, DESKTOP_RIGHT_X, cy,
                       TYPE_LABEL, color, anchor_x="right", anchor_y="center", bold=True)

    def _draw_prep_indicators(self):
        app = self.w.controller
        indicator = preparation_indicator(app.session, self._position)
        if indicator is None:
            return
        spacing = 36
        center_x = (self.launch_x + self.belt_right) / 2
        y = 198
        for index, light in enumerate(indicator.lights):
            x = center_x + (index - (len(indicator.lights) - 1) / 2) * spacing
            if light == "hit" or light == "current_hit":
                color = JADE
            elif light == "current":
                pulse = .5 + .5 * math.sin(self._now * 7)
                color = mix(GOLD, CREAM, pulse * .25)
            else:
                color = NIGHT_3
            self.w._circle(x, y, 9, (*color, 255))
            self.w._circle(x, y, 4.5, CREAM if light == "current" else (*color, 255))

    def _draw_feedback(self):
        lang = resolve_language(getattr(self, "w", None))
        app = self.w.controller
        session = app.session
        if app.paused or session.finished:
            return
        cx = (self.launch_x + self.belt_right) / 2
        if not app.desired_playing and session.entry_time is None:
            self._text("ln-fb-title", t("ready", lang=lang), cx, 154,
                       TYPE_H1, CREAM, anchor_x="center", anchor_y="center", bold=True)
            return
        if session.entry_time is None:
            self._text("ln-fb-title", t("waiting_clap_short", lang=lang), cx, 154,
                       TYPE_H1, GOLD, anchor_x="center", anchor_y="center", bold=True)
            return
        content = self._feedback_content()
        if content is not None:
            label, detail, color, age = content
            loc_label = stage_label(label, lang=lang)
            loc_detail = stage_detail(detail, lang=lang)
            pop = 1 + .15 * math.exp(-age * 9)
            self._text("ln-fb-title", loc_label, cx, 138, round(TYPE_H1 * pop), color,
                       anchor_x="center", anchor_y="center", bold=True)
            if loc_detail:
                self._text("ln-fb-detail", loc_detail, cx, 172, TYPE_LABEL, MUTED,
                           anchor_x="center", anchor_y="center", max_width=580)
        self._draw_prep_indicators()

    def _draw_overlays(self):
        lang = resolve_language(getattr(self, "w", None))
        app = self.w.controller
        session = app.session
        if app.paused:
            self._rect((0, DESKTOP_HEADER_Y, 1280, DESKTOP_FOOTER_Y - DESKTOP_HEADER_Y), (16, 8, 13, 212))
            self._text("ln-pause-title", t("paused", lang=lang), 640, 354,
                       TYPE_KPI, GOLD, anchor_x="center", anchor_y="center", bold=True)
            self._text("ln-pause-sub", t("pause_hint", lang=lang), 640, 414,
                       TYPE_H3, CREAM, anchor_x="center", anchor_y="center")
            return
        if session.finished:
            success = not session.failed
            self._rect((0, DESKTOP_HEADER_Y, 1280, DESKTOP_FOOTER_Y - DESKTOP_HEADER_Y), (16, 8, 13, 212))
            self._text("ln-finish-title", t("complete", lang=lang) if success else t("try_again", lang=lang),
                       640, 340, TYPE_KPI, MINT if success else CORAL,
                       anchor_x="center", anchor_y="center", bold=True)
            accuracy = f"{session.accuracy:.0%}" if session.accuracy is not None else "—"
            detail = (t("finish_detail_ok", lang=lang, hits=session.hits, misses=session.misses,
                        mistakes=session.mistakes)
                      if success else t("finish_detail_fail", lang=lang, hits=session.hits,
                                        mistakes=session.mistakes))
            detail += t("finish_accuracy", lang=lang, acc=accuracy)
            self._text("ln-finish-detail", detail, 640, 404, TYPE_H3, CREAM,
                       anchor_x="center", anchor_y="center", max_width=1080)
            replay = (session.failed or not app.desired_playing
                      or getattr(session, "start_rejection", None) == "insufficient_music")
            hint = t("backspace_replay", lang=lang) if replay else t("clap_next_round", lang=lang)
            self._text("ln-finish-hint", hint, 640, 446, TYPE_BODY, MUTED,
                       anchor_x="center", anchor_y="center")

    def _draw_desktop_waiting_prompt(self, app, session):
        lang = resolve_language(getattr(self, "w", None))
        playing = app.desired_playing
        box = (self.launch_x, 212, self.belt_right - self.launch_x, 136)
        cx = self.launch_x + (self.belt_right - self.launch_x) / 2
        self._multi_frame(box, MULTI_BOX_FILL, GOLD if playing else MULTI_SEAM,
                          2.2 if playing else 1.8, radius=14)
        if not playing:
            title = t("enter_to_play", lang=lang)
            sub = t("clap_hint_1p", lang=lang)
            color, sub_color = CREAM, MUTED
        else:
            title = t("waiting_clap", lang=lang)
            sub = (translate_start_rejection(session.start_rejection, app.feedback[1], lang=lang)
                   if session.start_rejection else t("clap_hint_1p_playing", lang=lang))
            color, sub_color = GOLD, CREAM_2
        self._text("ln-wait-title", title, cx, 262, TYPE_H2, color,
                   anchor_x="center", anchor_y="center", bold=True, max_width=676)
        self._text("ln-wait-sub", sub, cx, 300, TYPE_BODY, sub_color,
                   anchor_x="center", anchor_y="center", max_width=676)

    def _draw_desktop_beat_lane(self, app, position):
        session = app.session
        if session.entry_time is None:
            self._draw_desktop_waiting_prompt(app, session)
            return
        slot = self._player_slots(app)[0]
        vis = self._ensure_player_visuals(1)[0]
        row = self._single_desktop_row()
        self._draw_compact_beat_lane(
            app, slot, vis, row, position, PLAYER_COLORS[0], paper_bg=NIGHT_2,
        )
        launch_x = float(self.launch_x)
        top = row.box_top - 10.0
        bottom = float(BELT_RECT[1] + 32)
        self._line(launch_x, top, launch_x, bottom, (*GOLD, 220), 3.5)
        self._polygon(((launch_x - 8, top - 9), (launch_x + 8, top - 9), (launch_x, top)), GOLD)

    def draw(self):
        app = self.w.controller
        if self._is_multiplayer(app):
            self._draw_multi_desktop()
            return
        self._draw_background()
        self._draw_header()
        self._draw_belt(app, self._position)
        self._draw_desktop_beat_lane(app, self._position)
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
