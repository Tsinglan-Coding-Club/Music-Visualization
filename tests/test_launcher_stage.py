"""Launcher conveyor rhythm notation."""

from types import SimpleNamespace
import random
from unittest.mock import Mock, patch

import unittest

from rhythm_game.hotpot_ui import CORAL, CREAM, JADE, NIGHT_3, HotpotStage
from rhythm_game.i18n import get_language, set_language
from rhythm_game.launcher_ui import LauncherStage
from rhythm_game.window import RhythmWindow


class LauncherRhythmNotationTests(unittest.TestCase):
    def test_prep_indicators_color_circles_by_timing_state(self):
        stage = object.__new__(LauncherStage)
        stage._now = 1.0
        stage._position = 4.0
        stage.w = SimpleNamespace(
            controller=SimpleNamespace(session=SimpleNamespace()),
            _circle=Mock(),
        )
        indicator = SimpleNamespace(lights=("pending", "pending", "current", "hit"))

        with patch("rhythm_game.launcher_ui.preparation_indicator",
                   return_value=indicator):
            stage._draw_prep_indicators()

        self.assertEqual(stage.w._circle.call_count, 8)
        self.assertEqual(stage.w._circle.call_args_list[0].args[3], (NIGHT_3[0], NIGHT_3[1], NIGHT_3[2], 255))
        self.assertEqual(stage.w._circle.call_args_list[6].args[3], JADE + (255,))
        self.assertTrue(all(call.args[1] == 198
                            for call in stage.w._circle.call_args_list))

    def test_rhythm_notation_waits_for_prep_and_stays_visible_through_play(self):
        target = SimpleNamespace(
            index=0, time=0.0, bar=1, denominator=4, dots=0,
            beat_offset=0, duration_beats=None,
        )
        rest = SimpleNamespace(index=0, time=0.0)
        chart = SimpleNamespace(start=0.0, beat_seconds=0.5, beats_per_bar=4)

        for phase, expected_draws in (
            ("waiting", 0),
            ("lead_in", 0),
            ("preparing", 2),
            ("playing", 2),
        ):
            with self.subTest(phase=phase):
                session = SimpleNamespace(
                    phase_at=Mock(return_value=phase),
                    rest_states={},
                    states={},
                    preparation_states={},
                    entry_time=1.0,
                )
                stage = object.__new__(LauncherStage)
                stage.belt_notation = True
                stage.w = SimpleNamespace(
                    _card=Mock(),
                    _rounded_fill=Mock(),
                )
                stage._speed = 150.0
                stage._now = 0.0
                stage._ghosts = []
                stage._line = Mock()
                stage._ellipse = Mock()
                stage._timeline = Mock(return_value=([(target, "formal")], [rest], chart))
                stage._belt_position = Mock(return_value=0.0)
                stage._belt_x = Mock(return_value=700.0)
                stage._food_for = Mock(return_value=("tomato", 24))
                stage._draw_food = Mock()
                stage._draw_belt_rhythm = Mock()
                stage._text = Mock()

                stage._draw_belt(SimpleNamespace(session=session), 0.0)

                self.assertEqual(stage._draw_belt_rhythm.call_count, expected_draws)

    def test_pot_flames_do_not_draw_triangles(self):
        stage = object.__new__(LauncherStage)
        stage._now = 0.0
        stage._landed = []
        stage._splats = []
        stage._ellipse = Mock()
        stage._draw_food = Mock()
        stage.w = SimpleNamespace(_rounded_fill=Mock())

        with patch("rhythm_game.launcher_ui.arcade.draw_triangle_filled") as draw_triangle:
            stage._draw_pot()

        draw_triangle.assert_not_called()

    def test_final_overlay_shows_success_or_failure_with_accuracy(self):
        self.addCleanup(set_language, get_language())
        for lang, cases in (
            ("en", ((False, "Complete", "Accuracy"), (True, "Try Again", "Accuracy"))),
            ("zh", ((False, "完成", "准确率"), (True, "再来一次", "准确率"))),
        ):
            set_language(lang)
            for failed, expected_title, acc_word in cases:
                with self.subTest(lang=lang, failed=failed):
                    stage = object.__new__(LauncherStage)
                    stage.w = SimpleNamespace(controller=SimpleNamespace(
                        paused=False,
                        desired_playing=True,
                        session=SimpleNamespace(
                            finished=True,
                            failed=failed,
                            accuracy=.98,
                            hits=235,
                            misses=3,
                            mistakes=5,
                        ),
                    ))
                    stage._pill = Mock()
                    stage._text = Mock()
                    stage._rect = Mock()

                    stage._draw_overlays()

                    text_values = [call.args[1] for call in stage._text.call_args_list]
                    self.assertIn(expected_title, text_values)
                    details = next(value for value in text_values
                                   if isinstance(value, str) and acc_word in value)
                    self.assertIn("98%", details)

    def test_round_result_plays_its_sound_once(self):
        for success, title in ((True, "本轮完成"), (False, "本轮失败")):
            with self.subTest(success=success):
                sound = object()
                session = SimpleNamespace(
                    score_chart=None,
                    entry_time=None,
                    round_end_time=None,
                    states={},
                    preparation_states={},
                    mistakes=0,
                    finished=True,
                )
                app = SimpleNamespace(
                    session=session,
                    chart=object(),
                    config=SimpleNamespace(game_bars=1),
                    expected_generation=2,
                    feedback=(title, "", CREAM),
                    feedback_time=1.0,
                    engine=SimpleNamespace(reading=Mock(return_value=SimpleNamespace(
                        position=0.0, generation=2,
                    ))),
                )
                stage = object.__new__(HotpotStage)
                stage.w = SimpleNamespace(controller=app)
                stage._marker = (2, None, None)
                stage._seen_formal = set()
                stage._seen_prep = set()
                stage._last_mistakes = 0
                stage._last_feedback = None
                stage._result_time = None
                stage._bar_key = None
                stage._result_sounds = {True: object(), False: object()}
                stage._result_sounds[success] = sound
                stage._spawn_result = Mock()
                stage._update_effects = Mock()

                with patch("rhythm_game.hotpot_ui.stage_cards",
                           return_value=((), (), "PREVIEW", "NEXT")), \
                     patch("rhythm_game.hotpot_ui.current_beat", return_value=-1), \
                     patch("rhythm_game.hotpot_ui.arcade.play_sound") as play_sound:
                    stage.update(1 / 60)
                    stage.update(1 / 60)

                play_sound.assert_called_once_with(sound)

    def test_result_effect_spawns_falling_confetti(self):
        for success, expected_count in ((True, 140), (False, 0)):
            with self.subTest(success=success):
                stage = object.__new__(HotpotStage)
                stage.rng = random.Random(12)
                stage._confetti = []
                stage._rings = []

                stage._spawn_result(success)

                self.assertEqual(len(stage._confetti), expected_count)
                self.assertEqual(len(stage._rings), 1)
                self.assertTrue(all(not piece.circle for piece in stage._confetti))
                self.assertTrue(all(piece.life > 2 for piece in stage._confetti))

    def test_launcher_failure_does_not_spawn_confetti(self):
        stage = object.__new__(LauncherStage)
        stage._rings = []
        stage._spawn_confetti = Mock()

        stage._spawn_result(False)

        stage._spawn_confetti.assert_not_called()
        self.assertEqual(len(stage._rings), 1)

    def test_feedback_is_suppressed_during_active_rest(self):
        rest = SimpleNamespace(time=5.0, duration_beats=1)
        stage = object.__new__(HotpotStage)
        stage._position = 5.2
        session = SimpleNamespace(
            score_chart=SimpleNamespace(rests=(rest,), beat_seconds=.5),
            entry_time=4.0,
        )
        app = SimpleNamespace(
            paused=False,
            session=session,
        )
        session.finished = False
        stage.w = SimpleNamespace(controller=app)
        stage._suppress_feedback_until_input = False
        stage._text = Mock()

        stage._draw_feedback()

        stage._text.assert_not_called()
        self.assertTrue(stage._is_rest_active(session))

    def test_missed_note_feedback_remains_visible_during_following_rest(self):
        rest = SimpleNamespace(time=5.0, duration_beats=1)
        stage = object.__new__(HotpotStage)
        stage._position = 5.2
        stage._now = 1.0
        stage._event_time = .8
        stage._event_text = "MISS"
        stage._event_color = CORAL
        stage._event_detail = "MISSED"
        stage._suppress_feedback_until_input = True
        stage._text = Mock()
        stage.w = SimpleNamespace(controller=SimpleNamespace(
            paused=False,
            desired_playing=True,
            feedback=("", "", CREAM),
            feedback_time=1.0,
            session=SimpleNamespace(
                score_chart=SimpleNamespace(rests=(rest,), beat_seconds=.5),
                entry_time=4.0,
                finished=False,
                failed=False,
            ),
        ))

        stage._draw_feedback()

        self.assertIn("MISS", [call.args[1] for call in stage._text.call_args_list])

    def test_scored_note_feedback_remains_visible_during_following_rest(self):
        rest = SimpleNamespace(time=5.0, duration_beats=1)
        stage = object.__new__(HotpotStage)
        stage._position = 5.2
        stage._now = 1.0
        stage._event_time = .8
        stage._event_text = "PERFECT!"
        stage._event_color = JADE
        stage._event_detail = "ON BEAT"
        stage._suppress_feedback_until_input = True
        stage._text = Mock()
        stage.w = SimpleNamespace(controller=SimpleNamespace(
            paused=False,
            desired_playing=True,
            feedback=("", "", CREAM),
            feedback_time=1.0,
            session=SimpleNamespace(
                score_chart=SimpleNamespace(rests=(rest,), beat_seconds=.5),
                entry_time=4.0,
                finished=False,
                failed=False,
            ),
        ))

        stage._draw_feedback()

        self.assertIn("PERFECT!", [call.args[1] for call in stage._text.call_args_list])

    def test_window_text_makes_translucent_text_opaque(self):
        window = object.__new__(RhythmWindow)
        window._scale = 1.0
        window._offset_x = 0.0
        window._offset_y = 0.0
        window._texts = {}
        window._text_sources = {}
        label = SimpleNamespace(font_size=15, color=None, draw=Mock())

        with patch("rhythm_game.window.arcade.Text", return_value=label):
            window._text("test", "Readable", 0, 0, 20, (120, 130, 140, 90))

        self.assertEqual(label.color, (120, 130, 140, 255))

    def test_downbeat_notehead_sits_before_measure_line(self):
        stage = object.__new__(LauncherStage)
        stage._ellipse = Mock()
        stage._line = Mock()
        target = SimpleNamespace(denominator=4, dots=0, beat_offset=0)

        stage._draw_belt_rhythm(target, 740)

        stage._ellipse.assert_called_once_with(734, 270, 16, 11, CREAM, outline=False)
        stage._line.assert_called_once_with(740, 270, 740, 230, CREAM, 2.5)

    def test_beamed_eighth_draws_stem_without_flag(self):
        stage = object.__new__(LauncherStage)
        stage._ellipse = Mock()
        stage._line = Mock()
        target = SimpleNamespace(denominator=8, dots=0, beat_offset=0)

        stage._draw_belt_rhythm(target, 740, beamed=True)

        stage._ellipse.assert_called_once_with(734, 270, 16, 11, CREAM, outline=False)
        stage._line.assert_called_once_with(740, 270, 740, 230, CREAM, 2.5)

    def test_draws_quarter_rest_glyph(self):
        stage = object.__new__(LauncherStage)
        stage.w = SimpleNamespace(_point=Mock(return_value=(680, 550)), _scale=1)
        rest = SimpleNamespace(denominator=4, dots=0)

        with patch("rhythm_game.hotpot_ui.arcade.Text") as text_class, \
             patch("rhythm_game.launcher_ui.arcade.draw_text") as draw_text:
            stage._draw_belt_rhythm(rest, 680, rest=True)

        draw_text.assert_not_called()
        text_class.assert_called_once_with(
            "𝄽", 680, 550, CREAM, font_size=22.5, font_name="Noto Music",
            anchor_x="center", anchor_y="center",
        )
        text_class.return_value.draw.assert_called_once()

    def test_music_symbol_reuses_cached_arcade_text(self):
        stage = object.__new__(HotpotStage)
        stage.w = SimpleNamespace(_point=Mock(return_value=(640, 400)), _scale=1)
        target = SimpleNamespace(index=3, denominator=4, dots=0)

        with patch("rhythm_game.hotpot_ui.arcade.draw_circle_filled"), \
             patch("rhythm_game.hotpot_ui.arcade.Text") as text_class, \
             patch("rhythm_game.hotpot_ui.arcade.draw_text") as draw_text:
            stage._draw_note(target, 640, 400, CREAM)
            stage._draw_note(target, 640, 400, CREAM)

        draw_text.assert_not_called()
        text_class.assert_called_once_with(
            "Q", 640, 400, (255, 255, 255), font_size=40, font_name="Arial",
            anchor_x="center", anchor_y="center",
        )
        self.assertEqual(text_class.return_value.draw.call_count, 2)

    def test_reference_pattern_keeps_eighth_pairs_beamed_after_first_passes(self):
        events = [
            (SimpleNamespace(index=0, bar=1, time=0.0, denominator=4, dots=0), "formal"),
            (SimpleNamespace(index=1, bar=1, time=0.5, denominator=8, dots=0), "formal"),
            (SimpleNamespace(index=2, bar=1, time=0.75, denominator=8, dots=0), "formal"),
            (SimpleNamespace(index=3, bar=1, time=1.0, denominator=4, dots=0), "formal"),
            (SimpleNamespace(index=4, bar=2, time=2.0, denominator=8, dots=0), "formal"),
            (SimpleNamespace(index=5, bar=2, time=2.25, denominator=8, dots=0), "formal"),
            (SimpleNamespace(index=6, bar=2, time=2.5, denominator=8, dots=0), "formal"),
            (SimpleNamespace(index=7, bar=2, time=2.75, denominator=8, dots=0), "formal"),
            (SimpleNamespace(index=8, bar=2, time=3.5, denominator=4, dots=0), "formal"),
        ]
        rests = [SimpleNamespace(time=1.5), SimpleNamespace(time=3.0)]

        self.assertEqual(
            LauncherStage._beamed_eighth_pairs(events, rests, 0.5),
            (
                (("formal", 1), ("formal", 2)),
                (("formal", 4), ("formal", 5)),
                (("formal", 6), ("formal", 7)),
            ),
        )

    def test_explicit_music_font_is_not_replaced_for_unicode_text(self):
        stage = object.__new__(HotpotStage)
        stage.w = SimpleNamespace(_text=Mock(), _scale=1)

        stage._text("music", "𝅘𝅥", 640, 308, 38, CREAM, font_name="Noto Music")

        stage.w._text.assert_called_once_with(
            ("music", "cn"), "𝅘𝅥", 640, 308, 38, CREAM,
            anchor_x="left", font_name="Noto Music", max_width=None,
        )

    def test_ready_and_lets_cook_feedback_titles_are_centered(self):
        for title in ("等待启动拍手", "已启动"):
            with self.subTest(title=title):
                stage = object.__new__(HotpotStage)
                stage._text = Mock()
                stage._now = 1.0
                stage._event_text = None
                stage._suppress_feedback_until_input = False
                stage.w = SimpleNamespace(controller=SimpleNamespace(
                    paused=False,
                    desired_playing=True,
                    session=SimpleNamespace(entry_time=2.0, finished=False, failed=False),
                    feedback=(title, "说明文字", CREAM),
                    feedback_time=1.0,
                ))
                stage._draw_feedback()

                title_calls = [call for call in stage._text.call_args_list
                               if call.args[0] in ("hp-feedback-shadow", "hp-feedback")]
                self.assertEqual(len(title_calls), 2)
                self.assertTrue(all(call.kwargs["anchor_x"] == "center"
                                    for call in title_calls))

    def test_single_player_desktop_hides_chart_before_first_clap_and_draws_after(self):
        self.addCleanup(set_language, get_language())
        set_language("en")
        stage = object.__new__(LauncherStage)
        self.assertFalse(stage.belt_notation)
        chart = SimpleNamespace(targets=[SimpleNamespace(index=0, time=1.0)], rests=[], start=0.0)
        slot = SimpleNamespace(index=0, name="玩家 A", chart=chart, session=SimpleNamespace(entry_time=None, start_rejection=None))
        app = SimpleNamespace(players=(slot,), session=slot.session, chart=chart, desired_playing=False, feedback=("", "", CREAM))
        stage.w = SimpleNamespace(controller=app)
        stage._position = 0.0
        for name in (
            "_draw_background", "_draw_header", "_draw_belt", "_draw_pot",
            "_draw_launcher", "_draw_flying", "_draw_stats_card", "_draw_status_strip",
            "_draw_feedback", "_draw_footer", "_draw_effects", "_draw_overlays",
            "_draw_confetti", "_draw_compact_beat_lane", "_line", "_polygon",
            "_multi_frame", "_text",
        ):
            setattr(stage, name, Mock())

        # 首次拍手前：时间线为空、只画等待提示，不画拍框与判定线。
        self.assertEqual(stage._timeline(app, 0.0), ([], [], chart))
        stage.draw()
        stage._draw_compact_beat_lane.assert_not_called()
        self.assertIn("Press Play or Enter to start music", [c.args[1] for c in stage._text.call_args_list])

        # 首次拍手后（entry_time 设置）：正常画出节拍框与判定线。
        slot.session.entry_time = 1.0
        stage._text.reset_mock()
        stage.draw()
        stage._draw_compact_beat_lane.assert_called_once()
        stage._line.assert_called_once()
        stage._polygon.assert_called_once()

    def test_desktop_header_stats_and_feedback_support_english_default_and_chinese(self):
        from pathlib import Path
        self.addCleanup(set_language, get_language())
        stage = object.__new__(LauncherStage)
        session = SimpleNamespace(
            entry_time=None, round_end_time=None, preparation_start_time=None,
            trigger_time=None, hits=3, misses=1, mistakes=1, accuracy=0.75,
            finished=False, failed=False, start_rejection=None,
            phase_at=lambda _: "waiting",
        )
        config = SimpleNamespace(
            bpm=140.0,
            music_path=Path("music/rhythm-hotpot.mp3"),
            music_titles=(("rhythm-hotpot.mp3", "《节奏火锅》"),),
        )
        stage.w = SimpleNamespace(
            controller=SimpleNamespace(
                config=config, session=session, desired_playing=False, paused=False,
                feedback=("准备就绪", "", CREAM), feedback_time=0.0,
            ),
            _lang_button=(1034, 28, 82, 40),
            _settings_button=(1128, 28, 104, 40),
            _card=Mock(),
        )
        stage._now = 1.0
        stage._position = 0.0
        stage._combo = 4
        stage._combo_pop = 0.0
        for name in ("_ellipse", "_rect", "_line", "_polygon", "_pill", "_text"):
            setattr(stage, name, Mock())

        set_language("en")
        stage._draw_header()
        stage._draw_stats_card()
        stage._draw_feedback()
        en_texts = [call.args[1] for call in stage._text.call_args_list]
        for expected in ("Rhythm Hotpot", "♪  Rhythm Hotpot", "140 BPM", "文", "A", "Settings", "Combo", "Accuracy", "Ready"):
            self.assertIn(expected, en_texts)

        stage._text.reset_mock()
        set_language("zh")
        stage._draw_header()
        stage._draw_stats_card()
        stage._draw_feedback()
        zh_texts = [call.args[1] for call in stage._text.call_args_list]
        for expected in ("节奏火锅", "♪  《节奏火锅》", "140 BPM", "文", "A", "设置", "连击", "正确率", "准备就绪"):
            self.assertIn(expected, zh_texts)
        self.assertNotIn("MUSIC HOTPOT", zh_texts)
        self.assertNotIn("PLAYER A", zh_texts)


if __name__ == "__main__":
    unittest.main()
