"""节拍框谱面：把同一四分拍内的音符／休止符装进一个框，并按时值绘制标准记谱符号。

只做画面，不参与判定。分组按图表的拍网格计算：框的起点即该拍时刻，
框内每个符头仍落在自己的实际时间位置上，所以“符头碰到判定线就拍手”保持成立。
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math

import arcade

_EPS = 1e-6

PLAYER_COLORS = ((255, 104, 76), (102, 186, 255), (104, 214, 158))
PLAYER_SHORT_LABELS = ("A", "B", "C")
PLAYER_KEY_HINTS = ("J", "K", "L")


def note_beats(event):
    """音符／休止符的时值（以四分拍计）。"""
    if getattr(event, "duration_beats", None) is not None:
        return float(event.duration_beats)
    return 4.0 / max(1, event.denominator) * (2 - 0.5 ** event.dots)


@dataclass
class BeatBox:
    beat: int                 # 图表拍网格上的序号（从 chart.start 起算）
    start: float              # 该拍开始的音乐时间
    end: float
    downbeat: bool
    notes: list = field(default_factory=list)     # [(target, source)]
    rests: list = field(default_factory=list)     # [rest]
    sustain: list = field(default_factory=list)   # [(target, source)]，前一拍延续进来的长音

    @property
    def has_content(self):
        return bool(self.notes or self.rests or self.sustain)

    @property
    def bar_label(self):
        """只在小节首拍、且框里有正式或预览音符时给出小节号。"""
        if not self.downbeat:
            return None
        for item, source in self.notes:
            if source in ("formal", "preview"):
                return item.bar
        for rest in self.rests:
            return rest.bar
        return None


def beat_index(chart, time):
    return math.floor((time - chart.start) / chart.beat_seconds + _EPS)


def build_beat_boxes(events, rests, chart, t0, t1):
    """返回覆盖 [t0, t1] 的连续拍框；events 为 [(target, source)]。

    超出最后一个有内容的拍之后不再生成空框，避免轮次结束后出现一串空槽。
    """
    beat_s = chart.beat_seconds
    first, last = beat_index(chart, t0), beat_index(chart, t1)
    boxes = {}

    def box(n):
        if n not in boxes:
            start = chart.start + n * beat_s
            boxes[n] = BeatBox(n, start, start + beat_s, n % chart.beats_per_bar == 0)
        return boxes[n]

    last_content = None
    for target, source in events:
        n = beat_index(chart, target.time)
        end_beat = beat_index(chart, target.time + note_beats(target) * beat_s - _EPS)
        last_content = max(last_content if last_content is not None else end_beat, end_beat)
        if end_beat < first or n > last:
            continue
        if first <= n <= last:
            box(n).notes.append((target, source))
        for m in range(max(n + 1, first), min(end_beat, last) + 1):
            box(m).sustain.append((target, source))
    for rest in rests:
        n = beat_index(chart, rest.time)
        last_content = n if last_content is None else max(last_content, n)
        if first <= n <= last:
            box(n).rests.append(rest)
    stop = last if last_content is None else min(last, last_content)
    for n in range(first, stop + 1):
        box(n)
    for item in boxes.values():
        item.notes.sort(key=lambda pair: pair[0].time)
        item.rests.sort(key=lambda rest: rest.time)
    return [boxes[n] for n in sorted(boxes)]


def beam_groups(box):
    """同一拍内相邻、无休止隔开的八分及更短音符连成一组（至少两个）。"""
    groups, run = [], []
    rest_times = [rest.time for rest in box.rests]
    for target, source in box.notes:
        short = target.denominator >= 8
        broken = run and any(run[-1][0].time < t < target.time for t in rest_times)
        if not short or broken:
            if len(run) >= 2:
                groups.append(run)
            run = [(target, source)] if short else []
            continue
        run.append((target, source))
    if len(run) >= 2:
        groups.append(run)
    return groups


# ---------- 记谱绘制 ----------

REST_GLYPHS = {1: "𝄻", 2: "𝄼", 4: "𝄽", 8: "𝄾", 16: "𝄿", 32: "𝅀", 64: "𝅁"}

HEAD_W, HEAD_H, HEAD_TILT = 31.0, 22.0, -22.0
STEM_W = 3.6
STEM_LEN = 98.0
BEAM_H = 11.0
BEAM_GAP = 7.0


def stem_x(head_x, scale=1.0):
    return head_x + HEAD_W * scale * .5 - STEM_W * scale * .5


class NotationPainter:
    """混入类：需要宿主提供 self.w（_point/_scale）与 _center_text。"""

    def _tilted_ellipse(self, x, y, width, height, color, tilt):
        sx, sy = self.w._point(x, y)
        scale = self.w._scale
        arcade.draw_ellipse_filled(sx, sy, width * scale, height * scale, color,
                                   tilt_angle=tilt, num_segments=40)

    def _polygon(self, points, color):
        arcade.draw_polygon_filled([self.w._point(x, y) for x, y in points], color)

    def _bar(self, x1, x2, y_top, height, color):
        self._polygon(((x1, y_top), (x2, y_top), (x2, y_top + height), (x1, y_top + height)),
                      color)

    def draw_notehead(self, x, y, denominator, color, hollow_color, scale=1.0):
        self._tilted_ellipse(x, y, HEAD_W * scale, HEAD_H * scale, color, HEAD_TILT)
        if denominator in (1, 2):
            self._tilted_ellipse(x, y, HEAD_W * scale * .62, HEAD_H * scale * .42,
                                 hollow_color, HEAD_TILT)

    def draw_note(self, target, x, y, color, hollow_color, beamed=False, scale=1.0):
        """单个音符；beamed=True 时不画旗，由 draw_beam 统一连杠。"""
        self.draw_notehead(x, y, target.denominator, color, hollow_color, scale=scale)
        top = y - STEM_LEN * scale
        sw = max(2.0, STEM_W * scale) if scale < 1.0 else STEM_W * scale
        sx = stem_x(x, scale)
        if target.denominator != 1:
            self._bar(sx - sw / 2, sx + sw / 2, top, y - top - 2 * scale, color)
        if target.denominator >= 8 and not beamed:
            flags = max(1, target.denominator.bit_length() - 3)
            for index in range(flags):
                self._flag(sx + sw / 2 - scale, top + index * 17 * scale, color, scale=scale)
        for dot in range(target.dots):
            self.w._circle(x + (HEAD_W * .5 + 10 + dot * 11) * scale, y - 6 * scale,
                           max(2.0, 4.2 * scale), color)

    def _flag(self, x, y, color, scale=1.0):
        # 一条向右下弯的旗，外缘与内缘各取数点，近似印刷体八分音符旗形。
        outer = [(x, y), (x + 6 * scale, y + 8 * scale), (x + 17 * scale, y + 20 * scale),
                 (x + 21 * scale, y + 34 * scale), (x + 16 * scale, y + 50 * scale)]
        inner = [(x + 14 * scale, y + 44 * scale), (x + 15 * scale, y + 34 * scale),
                 (x + 10 * scale, y + 25 * scale), (x, y + 18 * scale)]
        self._polygon(outer + inner, color)

    def draw_beam(self, group, positions, y, color, scale=1.0):
        top = y - STEM_LEN * scale
        sw = max(2.0, STEM_W * scale) if scale < 1.0 else STEM_W * scale
        beam_h = BEAM_H * scale
        beam_gap = BEAM_GAP * scale
        xs = [stem_x(positions[i], scale) for i in range(len(group))]
        self._bar(xs[0] - sw / 2, xs[-1] + sw / 2, top, beam_h, color)
        # 十六分及更短：在相邻都需要第二道杠的音符之间补杠；孤立者补短杠。
        level_y = top + beam_h + beam_gap
        levels = [max(1, target.denominator.bit_length() - 3) for target, _ in group]
        for index, level in enumerate(levels):
            if level < 2:
                continue
            if index + 1 < len(levels) and levels[index + 1] >= 2:
                self._bar(xs[index] - sw / 2, xs[index + 1] + sw / 2,
                          level_y, beam_h, color)
            elif not (index > 0 and levels[index - 1] >= 2):
                direction = -1 if index == len(levels) - 1 else 1
                stub = 20 * scale * direction
                x1, x2 = sorted((xs[index], xs[index] + stub))
                self._bar(x1, x2, level_y, beam_h, color)

    def draw_rest(self, rest, x, y, size, color, key_prefix=""):
        glyph = REST_GLYPHS.get(rest.denominator, REST_GLYPHS[4])
        key = ("lane-rest", key_prefix, rest.index) if key_prefix else ("lane-rest", rest.index)
        self._center_text(key, glyph, x, y, size, color, "Noto Music")
        ratio = size / 92.0
        for dot in range(rest.dots):
            self.w._circle(x + size * .45 + dot * 11 * ratio, y - 6 * ratio,
                           max(2.0, 4.2 * ratio), color)
