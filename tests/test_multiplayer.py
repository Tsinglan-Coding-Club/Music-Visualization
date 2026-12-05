"""三人同玩与三行显示的纯软件及 UI 单元测试。"""

from pathlib import Path
import json
import shutil
import socket
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import arcade

import joycon_clap_sender
from rhythm_game.app import RhythmApp
from rhythm_game.audio import ClockReading
from rhythm_game.clap_socket import ClapSocketInput
from rhythm_game.configuration import (
    HOTPOT_DEFAULT_PATTERNS, load_config, prepare_config_update,
)
from rhythm_game.core import RhythmChart, RhythmSession
from rhythm_game.hotpot_ui import HotpotStage
from rhythm_game.i18n import get_language, set_language
from rhythm_game.input_bridge import ContactTransition
from rhythm_game.launcher_ui import LauncherStage
from rhythm_game.settings import SettingsPage
from rhythm_game.stage_ui import HEADER_Y, Stage32x10
from rhythm_game.window import RhythmWindow
from tests.helpers import CONFIG_TEXT, write_config
from tests.test_app import FakeAudio


MULTI_CONFIG = CONFIG_TEXT + """
[players]
count = 3
names = ["玩家 A", "玩家 B", "玩家 C"]
patterns_2 = [["r4", 4, 4, 8, 8], ["r4", 4, 4, 4]]
patterns_3 = [[8, 8, 4, "r4", 4], [4, 4, "r8", 8, 8, 8]]
"""


class MultiplayerConfigTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        (self.root / "music.wav").write_bytes(b"test")

    def test_defaults_to_single_player_when_players_section_absent(self):
        cfg = load_config(write_config(self.root))
        self.assertEqual(cfg.player_count, 1)
        self.assertEqual(cfg.player_names, ("玩家 A",))
        self.assertEqual(cfg.patterns_for_player(0), ((4, 8, 8, 4, 4),))
        self.assertEqual(cfg.patterns_for_player(2), ((4, 8, 8, 4, 4),))

    def test_loads_three_players_and_independent_patterns(self):
        cfg = load_config(write_config(self.root, MULTI_CONFIG))
        self.assertEqual(cfg.player_count, 3)
        self.assertEqual(cfg.player_names, ("玩家 A", "玩家 B", "玩家 C"))
        self.assertEqual(cfg.patterns_for_player(1), (("r4", 4, 4, 8, 8), ("r4", 4, 4, 4)))
        self.assertEqual(cfg.patterns_for_player(2), ((8, 8, 4, "r4", 4), (4, 4, "r8", 8, 8, 8)))

    def test_rejects_invalid_player_count_names_and_mismatched_meter(self):
        bad_cases = [
            MULTI_CONFIG.replace("count = 3", "count = 4"),
            MULTI_CONFIG.replace("count = 3", "count = 0"),
            MULTI_CONFIG.replace('names = ["玩家 A", "玩家 B", "玩家 C"]', 'names = [" "]'),
            MULTI_CONFIG.replace('patterns_2 = [["r4", 4, 4, 8, 8], ["r4", 4, 4, 4]]',
                                 'patterns_2 = [[4, 4]]'),
        ]
        for text in bad_cases:
            with self.subTest(text=text[:60]), self.assertRaises(ValueError):
                load_config(write_config(self.root, text))

    def test_prepare_config_update_appends_players_section_to_legacy_config(self):
        path = write_config(self.root, CONFIG_TEXT)
        text, updated = prepare_config_update(
            path,
            {
                "player_count": 3,
                "patterns_2": [list(bar) for bar in HOTPOT_DEFAULT_PATTERNS[1]],
                "patterns_3": [list(bar) for bar in HOTPOT_DEFAULT_PATTERNS[2]],
            },
            CONFIG_TEXT,
        )
        self.assertIn("[players]", text)
        self.assertEqual(updated.player_count, 3)
        self.assertEqual(updated.patterns_for_player(1), HOTPOT_DEFAULT_PATTERNS[1])
        self.assertEqual(updated.patterns_for_player(2), HOTPOT_DEFAULT_PATTERNS[2])


class MultiplayerCoreAndAppTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("rhythm_game.app.AudioEngine", FakeAudio))
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.directory / "music.wav").write_bytes(b"fixture")
        self.config_path = write_config(self.directory, MULTI_CONFIG)
        self.app = RhythmApp(self.config_path, enable_input=False)
        self.addCleanup(self.app.close)

    def test_sync_start_from_aligns_entry_while_keeping_distinct_charts(self):
        chart_a = RhythmChart(90, 4, 4, 0, [4, 4, 4, 4], 30)
        chart_b = RhythmChart(90, 4, 4, 0, ["r4", 4, 8, 8, 4], 30)
        sess_a = RhythmSession(chart_a, 100, game_bars=2, max_mistakes=3)
        sess_b = RhythmSession(chart_b, 100, game_bars=2, max_mistakes=3)
        self.assertTrue(sess_b.try_start(4.1))
        sess_a.sync_start_from(sess_b)
        self.assertEqual(sess_a.entry_time, sess_b.entry_time)
        self.assertEqual(sess_a.preparation_start_time, sess_b.preparation_start_time)
        self.assertEqual(sess_a.round_end_time, sess_b.round_end_time)
        self.assertEqual(len(sess_a.formal_targets), 8)
        self.assertEqual(len(sess_b.formal_targets), 8)
        self.assertGreater(sess_b.formal_targets[0].time, sess_a.formal_targets[0].time)

    def test_any_player_starts_all_and_single_knockout_does_not_stop_others(self):
        self.app.start()
        gen = self.app.expected_generation
        # Player B triggers start at bar 1 beat 1.
        self.app.engine.clock = ClockReading(gen, 4.0, True)
        self.app.clap(music_time=4.0, player=1)
        self.assertTrue(self.app.round_started)
        entry = self.app.players[0].session.entry_time
        self.assertEqual(self.app.players[1].session.entry_time, entry)
        self.assertEqual(self.app.players[2].session.entry_time, entry)

        # Player A makes 3 mistakes in a row (max_mistakes = 3 in CONFIG_TEXT) and is knocked out.
        beat_s = self.app.chart.beat_seconds
        for k in range(3):
            t = entry + (k + 0.5) * beat_s
            self.app.engine.clock = ClockReading(gen, t, True)
            self.app.clap(music_time=t, player=0)
        self.assertTrue(self.app.players[0].session.failed)
        self.assertFalse(self.app.players[1].session.failed)
        self.assertFalse(self.app.players[2].session.failed)
        self.assertFalse(self.app.round_finished)
        # Music continues running when only 1 of 3 fails.
        self.assertTrue(self.app.engine.clock.playing)

        # Players B and C hit their remaining targets in chronological order through the end of the 1-bar round.
        remaining = [
            (target.time, slot.index)
            for slot in (self.app.players[1], self.app.players[2])
            for target in slot.session.formal_targets
            if target.time >= entry + 2.5 * beat_s - 0.05
        ]
        for t, idx in sorted(remaining):
            self.app.engine.clock = ClockReading(gen, t, True)
            self.app.clap(music_time=t, player=idx)
        end_t = self.app.players[0].session.round_end_time + 0.2
        self.app.engine.clock = ClockReading(gen, end_t, True)
        self.app.update()

        self.assertTrue(self.app.round_finished)
        self.assertTrue(self.app.round_any_succeeded)
        self.assertFalse(self.app.round_all_failed)
        self.assertGreater(self.app.players[1].session.hits, 0)
        self.assertGreater(self.app.players[2].session.hits, 0)
        self.assertTrue(self.app.engine.clock.playing)

        # Next clap starts a fresh round for everyone.
        next_t = end_t + 0.5
        self.app.engine.clock = ClockReading(gen, next_t, True)
        self.app.clap(music_time=next_t, player=2)
        self.assertFalse(self.app.players[0].session.failed)
        self.assertFalse(self.app.round_finished)

    def test_auto_demo_injects_all_three_players_independently(self):
        self.app.auto_input = True
        self.app.start()
        self.app.engine.clock = ClockReading(self.app.expected_generation, 20.0, True)
        self.app.inject_due_targets()
        self.app.update()
        self.assertTrue(self.app.round_finished)
        for slot in self.app.players:
            self.assertFalse(slot.session.failed)
            self.assertEqual(slot.session.misses, 0)
            self.assertGreater(slot.session.hits, 0)


class MultiplayerSocketAndSenderTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.received = []
        self.records = []
        self.config = SimpleNamespace(
            source=self.root / "config.toml",
            input_socket_path="clap.sock",
            input_max_age_ms=250,
        )
        self.input = ClapSocketInput(self.config, self.received.append, self.record)
        self.input.start()
        self.addCleanup(self.input.close)
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and self.input.status != "waiting":
            time.sleep(0.01)
        self.assertEqual(self.input.status, "waiting")

    def record(self, event, **fields):
        self.records.append((event, fields))

    def _connect(self):
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client.settimeout(1.0)
        client.connect(str(self.input.path))
        self.addCleanup(client.close)
        return client

    @staticmethod
    def _wait(predicate, timeout=2.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return True
            time.sleep(0.01)
        return predicate()

    def test_multiple_concurrent_clients_and_player_ids(self):
        c1 = self._connect()
        c2 = self._connect()
        c1.sendall((json.dumps({"v": 1, "type": "hello", "player": 0, "device": "JC-A"}) + "\n").encode())
        c2.sendall((json.dumps({"v": 1, "type": "hello", "player": 2, "device": "JC-C"}) + "\n").encode())
        self.assertTrue(self._wait(lambda: self.input.connected_players == (0, 2)))

        now = time.perf_counter()
        c1.sendall((json.dumps({"v": 1, "type": "clap", "host_time": now, "player": 0}) + "\n").encode())
        c2.sendall((json.dumps({"v": 1, "type": "clap", "host_time": now, "player": 2}) + "\n").encode())
        self.assertTrue(self._wait(lambda: len(self.received) == 2))
        self.assertEqual({t.player for t in self.received}, {0, 2})

        c1.sendall((json.dumps({"v": 1, "type": "clap", "host_time": now, "player": 3}) + "\n").encode())
        self.assertTrue(self._wait(lambda: any(e == "input_invalid" for e, _ in self.records)))

    def test_sender_resolve_bindings(self):
        self.assertEqual(joycon_clap_sender.resolve_bindings(3), [(0, 0, 1), (1, 1, 1), (2, 2, 1)])
        self.assertEqual(
            joycon_clap_sender.resolve_bindings(4, devices="2,0", buttons="1,2"),
            [(0, 2, 1), (1, 0, 2)],
        )
        self.assertEqual(
            joycon_clap_sender.resolve_bindings(2, device=1, player=3, button=0),
            [(2, 1, 0)],
        )
        with self.assertRaises(ValueError):
            joycon_clap_sender.resolve_bindings(2, devices="0,0")


class MultiplayerStageAndWindowTests(unittest.TestCase):
    def _make_multi_app(self, *, failed_a=False, round_finished=False, round_any_succeeded=True):
        chart_a = RhythmChart(120, 4, 0, 0, [4, 4, 4, 4], 16)
        chart_b = RhythmChart(120, 4, 0, 0, ["r4", 4, 4, 4], 16)
        chart_c = RhythmChart(120, 4, 0, 0, [8, 8, 4, 4, 4], 16)
        slots = []
        for idx, (name, chart) in enumerate((("玩家 A", chart_a), ("玩家 B", chart_b), ("玩家 C", chart_c))):
            sess = RhythmSession(chart, 100, game_bars=1, max_mistakes=3)
            sess.arm(0)
            if idx == 0 and failed_a:
                sess.failed = True
                sess._completed = False
            elif round_finished:
                sess._completed = True
            slots.append(SimpleNamespace(
                index=idx, name=name, chart=chart, session=sess,
                feedback=("命中", "+5.0 ms", (0, 200, 0)), feedback_time=1.0,
                last_error_ms=5.0,
            ))
        return SimpleNamespace(
            config=SimpleNamespace(
                music_path=Path("music.wav"), music_titles=(), bpm=120.0,
                lookahead_seconds=3.0, window_ms=100.0, game_bars=1, player_count=3,
            ),
            players=tuple(slots),
            player_count=3,
            session=slots[0].session,
            chart=chart_a,
            expected_generation=1,
            desired_playing=True,
            paused=False,
            clap_input=SimpleNamespace(status="connected", detail="Joy-Con 已连接", connected_players=(0, 1, 2)),
            engine=SimpleNamespace(latency_ms=10.0, reading=lambda *_: ClockReading(1, 0.5, True)),
            feedback=("", "", (200, 200, 200)),
            feedback_time=0.0,
            round_started=True,
            round_finished=round_finished,
            round_all_failed=round_finished and not round_any_succeeded,
            round_any_succeeded=round_finished and round_any_succeeded,
            round_phase_at=lambda _: "playing",
        )

    def _mock_stage(self, cls, app):
        window = SimpleNamespace(
            controller=app,
            _settings_button=(2296, 42, 176, 54),
            _game_buttons=lambda: [],
            _card=Mock(),
            _rounded_fill=Mock(),
            _circle=Mock(),
            _point=lambda x, y: (x, y),
            _scale=1.0,
        )
        with patch.object(HotpotStage, "__init__", lambda self, w: setattr(self, "w", w)):
            stage = cls(window)
        stage.rng = SimpleNamespace(uniform=lambda a, b: (a + b) / 2, choice=lambda seq: seq[0])
        stage._now = 1.0
        stage._position = 0.5
        stage._embers = []
        stage._top = ()
        stage._bottom = ()
        stage._rings = []
        stage._particles = []
        stage._confetti = []
        stage._foods = []
        stage._combo = 0
        stage._combo_pop = 0.0
        stage._result_time = None
        stage._text = Mock()
        stage._center_text = Mock()
        stage._line = Mock()
        stage._rect = Mock()
        stage._ellipse = Mock()
        stage._pill = Mock()
        stage._polygon = Mock()
        stage._bar = Mock()
        stage._draw_food = Mock()
        stage.draw_note = Mock()
        stage.draw_beam = Mock()
        if cls is LauncherStage:
            stage._draw_background = Mock()
            stage._draw_header = Mock()
            stage._draw_footer = Mock()
        return stage

    def test_stage_and_desktop_three_rows_stay_in_bounds_and_audience_hides_detail(self):
        self.addCleanup(set_language, get_language())
        app = self._make_multi_app(failed_a=True, round_finished=False)
        stage = self._mock_stage(Stage32x10, app)
        rows = stage._active_rows(3)
        self.assertEqual(len(rows), 3)
        for row in rows:
            self.assertGreater(row.row_top, HEADER_Y)
            self.assertLess(row.belt_top + row.belt_h, 646)

        set_language("en")
        stage.audience_view = False
        stage._draw_multi_stage()
        rehearsal_texts = [call.args[1] for call in stage._text.call_args_list]
        self.assertIn("Player A", rehearsal_texts)
        self.assertIn("Player B", rehearsal_texts)
        self.assertIn("Player C", rehearsal_texts)
        self.assertIn("Out", rehearsal_texts)
        # Single-player knockout does NOT show full-screen overlay.
        overlay_keys = [call.args[0] for call in stage._text.call_args_list if call.args[0] == "stage-overlay"]
        self.assertEqual(overlay_keys, [])

        stage._text.reset_mock()
        stage.audience_view = True
        stage._draw_multi_stage()
        audience_texts = [call.args[1] for call in stage._text.call_args_list]
        self.assertNotIn("Tab: Audience View", audience_texts)
        self.assertNotIn("Tab 切换观众视图", audience_texts)
        self.assertFalse(any(isinstance(t, str) and "[J]" in t for t in audience_texts))

        stage._text.reset_mock()
        stage.audience_view = False
        set_language("zh")
        stage._draw_multi_stage()
        zh_texts = [call.args[1] for call in stage._text.call_args_list]
        self.assertIn("玩家 A", zh_texts)
        self.assertIn("已出局", zh_texts)

        set_language("en")
        desktop = self._mock_stage(LauncherStage, app)
        desktop_rows = desktop._active_rows(3)
        for row in desktop_rows:
            self.assertGreater(row.row_top, 90)
            self.assertLess(row.belt_top + row.belt_h, 700)
        desktop._draw_multi_desktop()

    def test_multiplayer_waiting_hides_chart_rows_until_first_clap(self):
        self.addCleanup(set_language, get_language())
        set_language("en")
        app = self._make_multi_app()
        app.round_started = False
        for slot in app.players:
            slot.session.entry_time = None
            slot.session.start_rejection = None
        for cls in (Stage32x10, LauncherStage):
            stage = self._mock_stage(cls, app)
            stage._draw_compact_belt = Mock()
            stage._draw_compact_beat_lane = Mock()
            if cls is Stage32x10:
                stage.audience_view = False
                stage._draw_multi_stage()
            else:
                stage._draw_multi_desktop()
            stage._draw_compact_belt.assert_not_called()
            stage._draw_compact_beat_lane.assert_not_called()

    def test_stage_three_row_beat_box_aspect_ratio_is_not_overly_wide(self):
        app = self._make_multi_app()
        app.config.bpm = 140.0
        app.config.lookahead_seconds = 3.0
        stage = self._mock_stage(Stage32x10, app)
        stage._set_belt_speed()
        row = stage._active_rows(3)[0]
        box_width = (60.0 / 140.0) * stage._speed - 8.0
        self.assertLessEqual(box_width / row.box_h, 1.7)

    def test_stage_overlay_appears_only_when_all_players_finish(self):
        self.addCleanup(set_language, get_language())
        app = self._make_multi_app(failed_a=True, round_finished=True, round_any_succeeded=True)
        stage = self._mock_stage(Stage32x10, app)
        set_language("en")
        stage._draw_multi_stage()
        overlays = [call.args[1] for call in stage._text.call_args_list if call.args[0] == "stage-overlay"]
        self.assertEqual(overlays, ["Complete"])
        stage._text.reset_mock()
        set_language("zh")
        stage._draw_multi_stage()
        overlays_zh = [call.args[1] for call in stage._text.call_args_list if call.args[0] == "stage-overlay"]
        self.assertEqual(overlays_zh, ["完成"])

    def test_window_routes_j_k_l_keys_only_for_active_player_count(self):
        app = SimpleNamespace(
            config=SimpleNamespace(width=1280, height=800),
            player_count=3,
            clap=Mock(),
            close=Mock(),
            session=SimpleNamespace(entry_time=None),
            desired_playing=True,
            paused=False,
        )
        with patch.object(arcade.Window, "__init__", return_value=None), \
             patch.object(arcade.Window, "get_size", return_value=(1280, 800)), \
             patch.object(arcade.Window, "close"), \
             patch("rhythm_game.window.arcade.Camera2D"), \
             patch("rhythm_game.window.LauncherStage"):
            win = RhythmWindow(app)
            win.on_key_press(arcade.key.J, 0)
            win.on_key_press(arcade.key.K, 0)
            win.on_key_press(arcade.key.L, 0)
            win.on_key_press(arcade.key.SPACE, 0)
            win.on_key_press(arcade.key.A, 0)
            self.assertEqual([c.kwargs.get("player", 0) for c in app.clap.call_args_list], [0, 1, 2, 0, 0])

            app.clap.reset_mock()
            app.player_count = 1
            win._held_keys.clear()
            win.on_key_press(arcade.key.K, 0)
            win.on_key_press(arcade.key.L, 0)
            app.clap.assert_not_called()

    def test_settings_page_saves_three_player_patterns(self):
        with patch("rhythm_game.app.AudioEngine", FakeAudio), \
             tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "music.wav").write_bytes(b"fixture")
            path = write_config(root, CONFIG_TEXT)
            app = RhythmApp(path, enable_input=False)
            self.addCleanup(app.close)
            closed = []
            page = SettingsPage(SimpleNamespace(controller=app, close_settings=lambda saved=False: closed.append(saved)))
            page.use_hotpot_defaults()
            page.save()
            self.assertEqual(closed, [True])
            self.assertEqual(app.player_count, 3)
            self.assertEqual(app.config.patterns_for_player(1), HOTPOT_DEFAULT_PATTERNS[1])
            self.assertEqual(app.config.patterns_for_player(2), HOTPOT_DEFAULT_PATTERNS[2])


if __name__ == "__main__":
    unittest.main()
