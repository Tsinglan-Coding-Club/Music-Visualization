"""共用发射舞台的横向布局与带右端回归。"""

import random
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from rhythm_game.hotpot_ui import CREAM, GOLD, HotpotStage
from rhythm_game.launcher_ui import BELT_ITEM_Y, LauncherStage
from rhythm_game.stage_ui import LANE_BOTTOM, Stage32x10


def make_stage(stage_type):
    window = SimpleNamespace(controller=SimpleNamespace(
        config=SimpleNamespace(lookahead_seconds=4.0, window_ms=100.0),
    ))
    # 不加载声音／纹理；验证真实 LauncherStage 初始化时的首帧带速。
    with patch.object(HotpotStage, "__init__", lambda self, w: setattr(self, "w", w)):
        stage = stage_type(window)
    stage.rng = random.Random(5)
    stage._now = 0.0
    stage._position = 0.0
    stage._rings = []
    stage._spawn_particles = Mock()
    return stage


class StageLaneTests(unittest.TestCase):
    def test_first_frame_and_same_time_span_fill_each_lane(self):
        for stage_type, anchors, rect_y in ((LauncherStage, (300, 540, 1256), (360, 152)),
                                            (Stage32x10, (700, 1060, 2472), (360, 152))):
            with self.subTest(stage=stage_type.__name__):
                stage = make_stage(stage_type)
                self.assertEqual((stage.pot_x, stage.launch_x, stage.belt_right), anchors)
                self.assertEqual(stage._belt_rect,
                                 (anchors[1], rect_y[0], anchors[2] - anchors[1], rect_y[1]))
                self.assertEqual(stage._belt_x(7, 7), stage.launch_x)
                self.assertAlmostEqual(stage._belt_x(7, 8), stage.launch_x - (anchors[2] - 26 - anchors[1]) / 3.2)
                self.assertAlmostEqual(stage._belt_x(10.2, 7), stage.belt_right - 26)
                stage._set_belt_speed()
                self.assertAlmostEqual(stage._belt_x(10.2, 7), stage.belt_right - 26)

    def test_speed_refresh_precedes_base_judgment_callbacks(self):
        stage = make_stage(Stage32x10)
        stage.w.controller.config.lookahead_seconds = 2.0
        stage.w.controller.desired_playing = False
        stage.w.controller.session = SimpleNamespace(entry_time=None)
        observed = []
        with patch.object(HotpotStage, "update", lambda self, dt: observed.append(self._speed)):
            stage.update(1 / 60)
        self.assertEqual(observed, [(2472 - 26 - 1060) / 1.2])

    def test_launch_landing_miss_and_result_follow_subclass_anchors(self):
        old, wide = make_stage(LauncherStage), make_stage(Stage32x10)
        for stage in (old, wide):
            stage._launch(None, 0.0, False, GOLD, True)
            flight = stage._flying[0]
            self.assertEqual((flight.x0, flight.y0), (stage.launch_x, stage.belt_item_y))
            self.assertEqual(stage._rings[0].x, stage.launch_x)
            stage._find_target = Mock(return_value=None)
            stage._on_miss(0, False)
            self.assertEqual(stage._dropped[0].x, stage.launch_x - 30)
            stage._spawn_confetti = Mock()
            stage._spawn_result(True)
            self.assertEqual(stage._rings[-1].x, stage.pot_x)
            self.assertEqual(stage._spawn_confetti.call_args.args[0], stage.pot_x)
        self.assertEqual(old.belt_item_y, BELT_ITEM_Y)
        # 舞台锅缩放并下移后，零误差食材仍落在锅心附近、谱面下方。
        self.assertLess(abs(wide._flying[0].x1 - wide.pot_x), 26 * wide.pot_scale + 1e-9)
        self.assertGreater(wide._flying[0].y1, LANE_BOTTOM)
        self.assertAlmostEqual(wide._flying[0].size, old._flying[0].size * 1.45)

    def test_stage_pot_sits_left_of_the_belt_and_below_the_note_lane(self):
        stage = make_stage(Stage32x10)
        stage._ellipse = Mock()
        stage.w._rounded_fill = Mock()
        stage._landed, stage._splats = [], []
        stage._draw_pot()
        body = max(stage._ellipse.call_args_list, key=lambda c: c.args[2])
        self.assertEqual(body.args[0], stage.pot_x)
        self.assertLess(body.args[0] + body.args[2] / 2, stage.launch_x - 100)
        self.assertGreater(body.args[1] - body.args[3] / 2, LANE_BOTTOM)

    def test_stage_belt_hides_old_floating_notation(self):
        stage = make_stage(Stage32x10)
        self.assertFalse(stage.belt_notation)
        self.assertFalse(make_stage(LauncherStage).belt_notation)

    def test_right_padding_bounds_food_tails_rests_ticks_beams_and_preview(self):
        for phase in ("waiting", "playing"):
            with self.subTest(phase=phase):
                stage = make_stage(LauncherStage)
                stage.clip_belt = True
                stage.belt_notation = True
                right = stage._belt_content_right
                # 一条长音留在带内；另一枚带附点音符与休止在右边缘，不应画出。
                def target(index, x, denominator=4, dots=0, beats=None):
                    return SimpleNamespace(index=index, time=(x - stage.launch_x) / stage._speed,
                                           bar=1, beat_offset=0, denominator=denominator,
                                           dots=dots, duration_beats=beats)
                long_note = target(0, right - 80, 2, beats=8)
                edge_note = target(1, right - 1, 8, dots=3)
                outside_note = target(2, right + 100)
                rest = target(3, right - 1, 4, dots=2)
                chart = SimpleNamespace(start=0.0, beat_seconds=.5, beats_per_bar=4)
                stage.w.controller.session = SimpleNamespace(
                    phase_at=lambda _: phase, entry_time=None if phase == "waiting" else 0,
                    states={}, preparation_states={}, rest_states={})
                stage.w._card = Mock()
                stage.w._rounded_fill = Mock()
                stage._line = Mock()
                stage._ellipse = Mock()
                stage._text = Mock()
                stage._draw_food = Mock()
                stage._draw_belt_rhythm = Mock()
                stage._belt_position = Mock(return_value=0)
                stage._timeline = Mock(return_value=(
                    [(note, "preview" if phase == "waiting" else "formal")
                     for note in (long_note, edge_note, outside_note)], [rest], chart))
                # 强制一组跨越边界的符杠，以验证端点也受带宽约束。
                kind = "preview" if phase == "waiting" else "formal"
                stage._beamed_eighth_pairs = Mock(return_value=(((kind, 0), (kind, 1)),))
                stage._draw_belt(stage.w.controller, 0)
                self.assertEqual(stage._draw_food.call_count, 1)
                tail = next(c.args[0] for c in stage.w._rounded_fill.call_args_list
                            if c.args[0][1] == BELT_ITEM_Y + stage._food_for(long_note)[1] * .3)
                self.assertAlmostEqual(tail[0] + tail[2], right)
                self.assertEqual(stage._belt_snapshot[0][0], right - 80)
                self.assertTrue(all(c.args[0] != rest for c in stage._draw_belt_rhythm.call_args_list))
                # 带内刻度、谱表小节线与符杠均不能进入右侧留白。
                for call in stage._line.call_args_list:
                    x0, y0, x1, y1 = call.args[:4]
                    if y0 in (412, stage._notation_top):
                        self.assertLessEqual(max(x0, x1) + call.args[5] / 2, right)

    @staticmethod
    def _note(index, time, *, beat_offset=0, denominator=4, dots=0):
        return SimpleNamespace(index=index, time=time, bar=1, beat_offset=beat_offset,
                               denominator=denominator, dots=dots, duration_beats=None)

    @staticmethod
    def _prepare_belt(stage, notes, rests=(), start=0.0):
        stage.w.controller.session = SimpleNamespace(
            phase_at=lambda _: "playing", entry_time=0,
            states={}, preparation_states={}, rest_states={})
        stage.w._card = Mock()
        stage.w._rounded_fill = Mock()
        stage.w._circle = Mock()
        stage._ellipse = Mock()
        stage._line = Mock()
        stage._text = Mock()
        stage._center_text = Mock()
        stage._draw_food = Mock()
        stage._belt_position = Mock(return_value=0)
        chart = SimpleNamespace(start=start, beat_seconds=.5, beats_per_bar=4)
        stage._timeline = Mock(return_value=(
            [(note, "formal") for note in notes], rests, chart))

    def test_food_scale_applies_once_to_notes_and_their_flights(self):
        note = self._note(0, 0)
        old, wide = make_stage(LauncherStage), make_stage(Stage32x10)
        self.assertEqual((old.food_scale, old.notation_scale, old.clip_belt), (1, 1, False))
        self.assertAlmostEqual(wide._food_for(note)[1], old._food_for(note)[1] * wide.food_scale)
        wide._launch(note, 0, False, GOLD, True)
        self.assertEqual(wide._flying[0].size, wide._food_for(note)[1])
        wide._find_target = Mock(return_value=note)
        wide._on_miss(0, False)
        self.assertEqual(wide._dropped[0].size, wide._food_for(note)[1])

    def test_scaled_downbeat_and_eighth_beam_align_with_stems_and_barline(self):
        for kind in (LauncherStage,):
            with self.subTest(stage=kind.__name__):
                stage = make_stage(kind)
                stage.belt_notation = True
                first = self._note(0, 0, denominator=8)
                second = self._note(1, .25, beat_offset=.5, denominator=8)
                self._prepare_belt(stage, (first, second))
                stage._draw_belt(stage.w.controller, 0)
                scale = stage.notation_scale
                x0 = stage.launch_x
                x1 = stage._belt_x(.25, 0)
                stage._ellipse.assert_any_call(x0 - 6 * scale, 270, 16 * scale,
                                               11 * scale, CREAM, outline=False)
                stage._line.assert_any_call(x0, 270, x0, stage._notation_top, CREAM, 2.5 * scale)
                stage._line.assert_any_call(x1 + 6 * scale, 270, x1 + 6 * scale,
                                            stage._notation_top, CREAM, 2.5 * scale)
                stage._line.assert_any_call(x0, stage._notation_top, x1 + 6 * scale,
                                            stage._notation_top, CREAM, 5 * scale)
                stage._line.assert_any_call(x0, stage._notation_top, x0, 270,
                                            (255, 244, 224, 150), 1.5)

    def test_scaled_rest_and_dots_follow_notation_geometry(self):
        for stage_type, expected_scale, expected_font_size in (
            (LauncherStage, 1.0, 22.5),
        ):
            with self.subTest(stage=stage_type.__name__):
                stage = make_stage(stage_type)
                self.assertEqual(stage.notation_scale, expected_scale)
                stage._ellipse = Mock()
                stage._line = Mock()
                stage._center_text = Mock()
                stage.w._circle = Mock()
                rest = self._note(0, 0, dots=2)
                stage._draw_belt_rhythm(rest, stage.launch_x, rest=True)
                self.assertEqual(stage._center_text.call_args.args[3], 270 - 20 * expected_scale)
                self.assertAlmostEqual(stage._center_text.call_args.args[4], expected_font_size)
                self.assertEqual(stage._center_text.call_args.args[1], "𝄽\U0001D16D\U0001D16D")
                stage._draw_belt_rhythm(rest, stage.launch_x)
                for dot in range(2):
                    stage.w._circle.assert_any_call(
                        stage.launch_x + (14 + dot * 6) * expected_scale,
                        270 - 5 * expected_scale, 2.3 * expected_scale, CREAM)

    def test_desktop_retains_1310_and_1320_entry_thresholds(self):
        stage = make_stage(LauncherStage)
        stage.belt_notation = True
        def time_at(x):
            return (x - stage.launch_x) / stage._speed
        notes = [self._note(i, time_at(x)) for i, x in enumerate((1235, 1320, 1321))]
        rests = [self._note(i + 10, time_at(x)) for i, x in enumerate((1310, 1311))]
        self._prepare_belt(stage, notes, rests, start=time_at(1310))
        stage._draw_belt_rhythm = Mock()
        stage._draw_belt(stage.w.controller, 0)
        self.assertEqual(stage._belt_event_right, 1320)
        self.assertEqual(stage._belt_tick_right, 1310)
        self.assertEqual(stage._draw_food.call_count, 2)
        drawn_rests = [c.args[0] for c in stage._draw_belt_rhythm.call_args_list
                       if c.kwargs.get("rest")]
        self.assertEqual(drawn_rests, [rests[0]])
        # 桌面刻度仍可画在带框右侧入场区域。
        self.assertTrue(any(c.args[0] == 1310 and c.args[1] == 412
                            for c in stage._line.call_args_list))

    def test_offscreen_song_targets_are_culled_before_food_size_calculation(self):
        for kind in (LauncherStage,):
            with self.subTest(stage=kind.__name__):
                stage = make_stage(kind)
                notes = [self._note(0, 0)]
                notes += [self._note(i + 1, 100 + i) for i in range(400)]
                notes += [self._note(i + 401, -100 - i) for i in range(400)]
                self._prepare_belt(stage, notes)
                stage._food_for = Mock(wraps=stage._food_for)
                stage._draw_belt(stage.w.controller, 0)
                stage._food_for.assert_called_once_with(notes[0])


if __name__ == "__main__":
    unittest.main()
