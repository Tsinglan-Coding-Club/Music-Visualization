"""舞台观众视图、中文反馈与曲目显示名。"""

import io
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import beatgame
from rhythm_game.configuration import load_config, music_display_title
from rhythm_game.hotpot_ui import GOLD
from rhythm_game.stage_ui import STAGE_LABELS, Stage32x10
from tests.helpers import CONFIG_TEXT, write_config


def bare_stage(**session_fields):
    stage = object.__new__(Stage32x10)
    fields = dict(accuracy=.9, hits=9, misses=1, mistakes=2, finished=False, failed=False,
                  entry_time=None, start_rejection=None, phase_at=lambda _: "playing",
                  preparation_start_time=None, round_end_time=None)
    session = SimpleNamespace(**{**fields, **session_fields})
    stage.w = SimpleNamespace(controller=SimpleNamespace(session=session))
    stage._position = 0.0
    stage._now = 0.0
    stage._combo = 3
    stage._combo_pop = 0.0
    stage._text = Mock()
    stage._line = Mock()
    return stage


def labels(stage):
    return [call.args[1] for call in stage._text.call_args_list]


class MusicTitleTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        (self.root / "music.wav").write_bytes(b"test")

    def test_registered_title_is_shown_and_unregistered_falls_back_to_stem(self):
        text = CONFIG_TEXT.replace('volume = 0.5\n',
                                   'volume = 0.5\ntitles = { "music.wav" = "《节奏火锅》" }\n', 1)
        self.assertEqual(music_display_title(load_config(write_config(self.root, text))),
                         "《节奏火锅》")
        self.assertEqual(music_display_title(load_config(write_config(self.root))), "music")

    def test_titles_must_be_a_string_table(self):
        text = CONFIG_TEXT.replace('volume = 0.5\n', 'volume = 0.5\ntitles = ["x"]\n', 1)
        with self.assertRaises(ValueError):
            load_config(write_config(self.root, text))


class AudienceViewTests(unittest.TestCase):
    def test_audience_stats_keep_only_combo_and_accuracy(self):
        stage = bare_stage()
        with patch("rhythm_game.stage_ui.preparation_indicator", return_value=None):
            stage.audience_view = True
            stage._draw_stats_card()
            self.assertEqual(labels(stage), ["连击", "×3", "正确率", "90%"])
            stage._text.reset_mock()
            stage.audience_view = False
            stage._draw_stats_card()
            self.assertIn("漏拍", labels(stage))

    def test_preparation_panel_drops_the_scoring_rule(self):
        stage = bare_stage()
        with patch("rhythm_game.stage_ui.preparation_indicator",
                   return_value=SimpleNamespace(remaining=2)):
            stage._draw_stats_card()
        self.assertNotIn("预备拍不计分", labels(stage))

    def test_audience_view_hides_footer_and_millisecond_detail(self):
        stage = bare_stage(entry_time=0)
        app = stage.w.controller
        app.feedback = ("命中", "+12.0 ms", GOLD)
        app.paused, app.desired_playing = False, True
        stage._feedback_content = Mock(return_value=("PERFECT!", "+12.0 ms", GOLD, 1.0))
        stage.audience_view = True
        stage._draw_feedback()
        self.assertEqual(labels(stage), ["完美"])
        stage._text.reset_mock()
        stage._draw_footer()
        stage._text.assert_not_called()
        stage.audience_view = False
        stage._draw_feedback()
        self.assertEqual(labels(stage), ["完美", "+12.0 ms"])

    def test_every_english_judgment_has_a_chinese_stage_label(self):
        from rhythm_game.hotpot_ui import JUDGE_TEXT
        for english in (*JUDGE_TEXT.values(), "PERFECT!", "MISS"):
            self.assertIn(english, STAGE_LABELS)
            self.assertFalse(STAGE_LABELS[english].isascii())

    def test_cli_requires_stage_for_audience_and_forwards_it(self):
        with patch.object(sys, "argv", ["beatgame.py", "--audience"]), \
             redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            beatgame.main()
        with patch.object(sys, "argv", ["beatgame.py", "--stage", "--audience"]), \
             patch("rhythm_game.app.RhythmApp") as app, \
             patch("rhythm_game.window.RhythmWindow") as window_class, patch("builtins.print"):
            window_class.return_value.run.return_value = dict(
                hits=0, misses=0, mistakes=0, failed=False, underruns=0, log="test")
            app.return_value.engine.latency_summary.return_value = {"count": 0}
            self.assertEqual(beatgame.main(), 0)
            self.assertTrue(window_class.call_args.kwargs["audience"])


if __name__ == "__main__":
    unittest.main()
