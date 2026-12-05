"""舞台预备倒数与操作提示的优先级。"""

from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from rhythm_game.hotpot_ui import CORAL
from rhythm_game.i18n import get_language, set_language
from rhythm_game.stage_ui import Stage32x10


class StageCueTests(unittest.TestCase):
    def test_preparation_shows_the_clock_instead_of_formal_scores(self):
        session = SimpleNamespace(
            phase_at=lambda _: "preparing", preparation_start_time=4,
            preparation_targets=range(4), preparation_states={},
            chart=SimpleNamespace(beat_seconds=.5),
        )
        stage = object.__new__(Stage32x10)
        stage._position = 5
        stage.w = SimpleNamespace(controller=SimpleNamespace(session=session))
        stage._text = Mock()
        stage._line = Mock()
        stage._draw_stats_card()
        labels = {call.args[0]: call.args[1] for call in stage._text.call_args_list}
        self.assertEqual(labels["stage-count"], 2)
        self.assertNotIn("Accuracy", labels.values())
        self.assertNotIn("正确率", labels.values())

    def test_audio_recovery_message_remains_visible_after_round_finishes(self):
        self.addCleanup(set_language, get_language())
        stage = object.__new__(Stage32x10)
        message = ("音频输出已中断", "检查输出设备后按 F5 重新连接", CORAL)
        stage.w = SimpleNamespace(controller=SimpleNamespace(
            session=SimpleNamespace(finished=True), feedback=message, paused=False,
        ))
        stage._rect = Mock()
        stage._text = Mock()
        set_language("en")
        stage._draw_overlays()
        self.assertEqual([call.args[1] for call in stage._text.call_args_list],
                         ["Audio Output Interrupted", "Check your audio device and press F5 to reconnect"])
        stage._text.reset_mock()
        set_language("zh")
        stage._draw_overlays()
        self.assertEqual([call.args[1] for call in stage._text.call_args_list],
                         list(message[:2]))
