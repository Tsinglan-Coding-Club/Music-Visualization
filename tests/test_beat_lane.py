"""节拍框分组、连杠与舞台谱面的边界。"""

from fractions import Fraction
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from rhythm_game.beat_lane import beam_groups, build_beat_boxes
from tests.test_stage_lane import make_stage
from rhythm_game.stage_ui import LANE_LEFT, Stage32x10

CHART = SimpleNamespace(start=0.0, beat_seconds=.5, beats_per_bar=4)


def note(index, time, denominator=4, dots=0, beats=None, bar=1):
    return SimpleNamespace(index=index, time=time, denominator=denominator, dots=dots,
                           duration_beats=None if beats is None else Fraction(beats),
                           bar=bar, beat_offset=Fraction(0))


class BeatBoxTests(unittest.TestCase):
    def test_notes_of_one_quarter_beat_share_a_box(self):
        events = [(note(0, 0), "formal"), (note(1, .5, 8), "formal"),
                  (note(2, .75, 8), "formal"), (note(3, 1.0), "formal")]
        boxes = build_beat_boxes(events, [], CHART, 0, 1.6)
        self.assertEqual([box.beat for box in boxes], [0, 1, 2])
        self.assertEqual([len(box.notes) for box in boxes], [1, 2, 1])
        self.assertTrue(boxes[0].downbeat)
        self.assertEqual(boxes[0].bar_label, 1)
        self.assertIsNone(boxes[1].bar_label)

    def test_long_note_continues_into_following_boxes(self):
        half = note(0, 0, 2, beats=2)
        boxes = build_beat_boxes([(half, "formal")], [], CHART, 0, 1.4)
        self.assertEqual([box.beat for box in boxes], [0, 1])
        self.assertEqual(boxes[1].sustain, [(half, "formal")])
        self.assertFalse(boxes[1].notes)

    def test_rest_gets_its_own_box_and_no_empty_slots_after_content(self):
        rest = note(9, .5)
        boxes = build_beat_boxes([(note(0, 0), "formal")], [rest], CHART, -1.0, 5.0)
        self.assertEqual([box.beat for box in boxes], [-2, -1, 0, 1])
        self.assertFalse(boxes[0].has_content)
        self.assertEqual(boxes[-1].rests, [rest])

    def test_offscreen_targets_do_not_create_boxes(self):
        events = [(note(i, 100 + i), "formal") for i in range(300)]
        events.append((note(999, 0), "formal"))
        boxes = build_beat_boxes(events, [], CHART, 0, .9)
        self.assertEqual([box.beat for box in boxes], [0, 1])

    def test_beams_join_short_notes_unless_a_rest_splits_them(self):
        a, b, c = note(0, 0, 8), note(1, .125, 16), note(2, .25, 16)
        box = build_beat_boxes([(x, "formal") for x in (a, b, c)], [], CHART, 0, .4)[0]
        self.assertEqual(len(beam_groups(box)), 1)
        self.assertEqual(len(beam_groups(box)[0]), 3)
        split = build_beat_boxes([(a, "formal"), (c, "formal")], [note(5, .125, 16)],
                                 CHART, 0, .4)[0]
        self.assertEqual(beam_groups(split), [])


class StageBeatLaneTests(unittest.TestCase):
    def _draw(self, notes, rests=(), entry_time=0):
        stage = make_stage(Stage32x10)
        stage._now = 0.0
        stage._flick_at = -10.0
        stage.w.controller.session = SimpleNamespace(
            entry_time=entry_time, states={}, preparation_states={}, rest_states={},
            phase_at=lambda _: "playing")
        stage._timeline = Mock(return_value=([(n, "formal") for n in notes], list(rests), CHART))
        stage._belt_position = Mock(return_value=0)
        stage._frame = Mock()
        stage._text = Mock()
        stage._line = Mock()
        stage._polygon = Mock()
        stage._bar = Mock()
        stage._center_text = Mock()
        stage.draw_note = Mock()
        stage.draw_beam = Mock()
        stage.w._circle = Mock()
        stage.w._rounded_fill = Mock()
        stage._draw_beat_lane(stage.w.controller, 0)
        return stage

    def test_boxes_and_notes_stay_inside_the_lane(self):
        stage = self._draw([note(i, i * .25, 8) for i in range(-12, 40)])
        self.assertTrue(stage._frame.called)
        for call in stage._frame.call_args_list:
            x, _, width, _ = call.args[0]
            self.assertGreaterEqual(x, LANE_LEFT)
            self.assertLessEqual(x + width, stage.belt_right + 1e-9)
        for call in stage.draw_note.call_args_list:
            self.assertGreaterEqual(call.args[1], LANE_LEFT)
            self.assertLessEqual(call.args[1], stage.belt_right)

    def test_hit_flash_targets_the_box_of_the_note(self):
        stage = self._draw([note(0, 0), note(1, .5)])
        stage._now = 3.0
        stage._flash_box("formal", 1)
        self.assertEqual(stage._box_flash, {1: 3.0})


if __name__ == "__main__":
    unittest.main()
