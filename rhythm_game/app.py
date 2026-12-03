"""软件练习控制器；音频与判定不依赖画面引擎。"""

from dataclasses import dataclass, field, replace
from datetime import datetime
import json
from pathlib import Path
from time import perf_counter

from .audio import AudioEngine
from .clap_socket import ClapSocketInput
from .configuration import MAX_PLAYERS, load_config, prepare_config_update, save_config_text
from .core import RhythmChart, RhythmSession
from .input_bridge import InputBridge, JudgmentInput


BG = (250, 243, 232)
PANEL = (255, 250, 241)
LINE = (220, 190, 160)
TEXT = (52, 34, 30)
MUTED = (132, 102, 88)
GREEN = (40, 118, 76)
PURPLE = (132, 68, 92)
RED = (188, 62, 48)

# 跨进程输入留一点结算余量，让同一帧内到达的键盘／脚本事件按音乐时间排序。
# 只延迟判定，不延迟拍手声；没有外部脚本输入时键盘仍然立即结算。
RECEIVE_SETTLE_SECONDS = .020
CLAP_SOURCE = "joycon"


def make_chart(config, duration):
    return RhythmChart(config.bpm, config.beats_per_bar, config.beat_start_seconds,
                       config.beat_offset_ms, config.note_values, duration, patterns=config.patterns or None)


def make_player_charts(config, duration):
    charts = []
    for index in range(config.player_count):
        patterns = config.patterns_for_player(index)
        charts.append(RhythmChart(
            config.bpm, config.beats_per_bar, config.beat_start_seconds,
            config.beat_offset_ms, patterns[0], duration, patterns=patterns or None,
        ))
    return tuple(charts)


@dataclass
class PlayerSlot:
    index: int
    name: str
    chart: RhythmChart
    session: RhythmSession
    feedback: tuple = ("准备就绪", "按 Enter 播放音乐，空格键模拟拍掌", MUTED)
    feedback_time: float = 0.0
    last_error_ms: float | None = None
    last_judge_time: float = 0.0
    logged_states: set = field(default_factory=set)
    logged_preparation_states: set = field(default_factory=set)
    outcome_reported: bool = False


class RhythmApp:
    def __init__(self, config_path, log_dir=None, enable_input=True, audio_device=None,
                 player_count=None):
        self.config_path = Path(config_path)
        config = load_config(self.config_path)
        override = audio_device.strip() if isinstance(audio_device, str) else ""
        self._audio_device_override = override or None
        if player_count is not None:
            if isinstance(player_count, bool) or not isinstance(player_count, int) or not 1 <= player_count <= MAX_PLAYERS:
                raise ValueError(f"player_count 必须是 1～{MAX_PLAYERS} 的整数")
        self._player_count_override = player_count
        self.config = self._apply_runtime_overrides(config)
        self.engine = AudioEngine(self.config)
        self.players = self._build_players(self.config, self.engine.duration)
        self.desired_playing = False
        self.paused = False
        self.expected_generation = 0
        self.feedback = ("准备就绪", "按 Enter 播放音乐，空格键模拟拍掌", MUTED)
        self.feedback_time = 0.0
        self.auto_input = False
        self._auto_target_cursor = 0
        self._auto_schedule = None
        self._round_reported = False
        self.inputs = InputBridge()
        self.clap_input = None
        self._input_mode = "game"
        self._closed = False
        self._input_allowed = enable_input
        self._reported_input_drops = 0
        self._pending_inputs = []
        log_dir = Path(log_dir) if log_dir else self.config.source.parent / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        self.log_path = log_dir / f"session-{datetime.now():%Y%m%d-%H%M%S-%f}.jsonl"
        self.log = self.log_path.open("w", encoding="utf-8")
        try:
            self.engine.open()
        except Exception:
            self.log.close()
            raise
        self.record("configuration", bpm=self.config.bpm, beat_start=self.chart.start,
                    beats_per_bar=self.config.beats_per_bar, note_values=self.config.note_values,
                    patterns=self.config.patterns, game_bars=self.config.game_bars,
                    max_mistakes=self.config.max_mistakes,
                    player_count=self.config.player_count,
                    beat_offset_ms=self.config.beat_offset_ms,
                    input_offset_ms=self.config.input_offset_ms, window_ms=self.config.window_ms,
                    sample_rate=self.engine.sample_rate, blocksize=self.config.blocksize,
                    output_latency_ms=self.engine.latency_ms,
                    audio_device=self.config.device,
                    input_sources=["keyboard", CLAP_SOURCE]
                    if self.config.input_enabled and enable_input else ["keyboard"])
        self._configure_input()

    def _apply_runtime_overrides(self, config):
        if self._audio_device_override:
            config = replace(config, device=self._audio_device_override)
        if self._player_count_override is not None and self._player_count_override != config.player_count:
            count = self._player_count_override
            names = tuple(config.name_for_player(i) for i in range(count))
            patterns = tuple(config.patterns_for_player(i) for i in range(count))
            config = replace(config, player_count=count, player_names=names, player_patterns=patterns)
        return config

    def _build_players(self, config, duration):
        charts = make_player_charts(config, duration)
        return tuple(
            PlayerSlot(
                index=index,
                name=config.name_for_player(index),
                chart=chart,
                session=RhythmSession(
                    chart, config.window_ms, config.input_offset_ms,
                    game_bars=config.game_bars, max_mistakes=config.max_mistakes,
                ),
            )
            for index, chart in enumerate(charts)
        )

    @property
    def player_count(self):
        return len(self.players)

    @property
    def chart(self):
        return self.players[0].chart

    @chart.setter
    def chart(self, value):
        self.players[0].chart = value

    @property
    def session(self):
        return self.players[0].session

    @session.setter
    def session(self, value):
        self.players[0].session = value

    @property
    def last_judge_time(self):
        return max((slot.last_judge_time for slot in self.players), default=0.0)

    @last_judge_time.setter
    def last_judge_time(self, value):
        for slot in self.players:
            slot.last_judge_time = value

    @property
    def round_started(self):
        return any(slot.session.entry_time is not None for slot in self.players)

    @property
    def round_finished(self):
        return self.round_started and all(slot.session.finished for slot in self.players)

    @property
    def round_all_failed(self):
        return self.round_finished and all(slot.session.failed for slot in self.players)

    @property
    def round_any_succeeded(self):
        return self.round_finished and any(not slot.session.failed for slot in self.players)

    def round_phase_at(self, position):
        if not self.round_started:
            return "waiting"
        if self.round_finished:
            return "failed" if self.round_all_failed else "completed"
        for slot in self.players:
            if not slot.session.finished:
                return slot.session.phase_at(position)
        return "completed"

    def _configure_input(self):
        fields = ("input_enabled", "input_socket_path", "input_max_age_ms")
        if (self.clap_input is not None and self._input_allowed
                and all(getattr(self.clap_input.config, key) == getattr(self.config, key)
                        for key in fields)):
            return
        self.inputs.invalidate_source()
        if self.clap_input is not None:
            self.clap_input.close()
            self.clap_input = None
        if self.config.input_enabled and self._input_allowed and not self._closed:
            receive, record = self.inputs.source_callbacks()
            self.clap_input = ClapSocketInput(self.config, receive, record)
            self.clap_input.start()

    @property
    def input_settle_seconds(self):
        # 外部输入在主线程到达后留一点排序余量；纯键盘仍立即判定。
        return RECEIVE_SETTLE_SECONDS if self.clap_input is not None and not self.auto_input else 0.0

    @property
    def input_judgment_grace_seconds(self):
        if self.clap_input is None or self.auto_input:
            return 0.0
        # Do not settle a miss while an onset accepted by InputBridge may still arrive.
        return max(self.input_settle_seconds, self.config.input_max_age_ms / 1000)

    def _activate_inputs(self):
        if self.auto_input:
            self._invalidate_inputs()
            return
        grace = self.config.window_ms / 1000 + max(self.config.input_offset_ms, 0) / 1000
        max_age = max(self.config.input_max_age_ms / 1000, self.input_settle_seconds, .001)
        self.inputs.activate(self.engine, self.expected_generation, self._input_mode, grace,
                             max_age, source=CLAP_SOURCE)

    def _invalidate_inputs(self):
        self.inputs.deactivate()
        self._pending_inputs.clear()

    def queue_calibration_input(self, host_time, music_time, source):
        if not self.input_settle_seconds:
            return False
        self._pending_inputs.append(JudgmentInput(host_time, music_time, source, "calibration"))
        return True

    def _flush_inputs(self, through):
        ready = sorted((item for item in self._pending_inputs if item.music_time <= through + 1e-9),
                       key=lambda item: (item.music_time, item.host_time))
        self._pending_inputs = [item for item in self._pending_inputs if item.music_time > through + 1e-9]
        calibration = []
        for item in ready:
            if item.mode == "calibration":
                calibration.append(item)
            else:
                self._judge_clap(item.host_time, item.music_time, item.source, player=item.player)
        return calibration

    def take_calibration_inputs(self):
        """手动完成时取出已确认输入，避免停止播放清空尚未结算的最后几拍。"""
        self.poll_inputs()
        return self._flush_inputs(float("inf"))

    def reconnect_input(self):
        if self.clap_input is not None:
            self.clap_input.restart()

    def poll_inputs(self):
        if self.inputs.dropped > self._reported_input_drops:
            self.record("input_queue_overflow", dropped=self.inputs.dropped - self._reported_input_drops)
            self._reported_input_drops = self.inputs.dropped
        for event, fields in self.inputs.drain():
            if event != "transition":
                self.record(event, **fields)
                continue
            current = fields.accepted and self.inputs.is_current(fields)
            source = fields.source or CLAP_SOURCE
            player = getattr(fields, "player", 0)
            self.record("clap_transition", source=source, player=player, contacting=fields.contacting,
                        host_time=fields.host_time, confirmed_time=fields.confirmed_time,
                        device_ms=fields.device_ms, music_time=fields.music_time, accepted=current,
                        reason=fields.reason if not fields.accepted or current else "old_playback",
                        input_mode=fields.mode)
            if not current:
                continue
            if fields.mode == "calibration":
                self._pending_inputs.append(
                    JudgmentInput(fields.host_time, fields.music_time, source, "calibration", player=player))
            else:
                self.clap(fields.host_time, fields.music_time, play_sound=False, source=source, player=player)

    def record(self, event, **fields):
        self.log.write(json.dumps({"event": event, "generation": self.expected_generation,
                                   **fields}, ensure_ascii=False) + "\n")

    def message(self, title, subtitle="", color=MUTED):
        self.feedback = (title, subtitle, color)
        self.feedback_time = perf_counter()
        if len(self.players) == 1:
            self.players[0].feedback = self.feedback
            self.players[0].feedback_time = self.feedback_time

    def _reset_slots(self, *, clear_judge_time):
        for slot in self.players:
            slot.session.reset()
            slot.logged_states.clear()
            slot.logged_preparation_states.clear()
            slot.outcome_reported = False
            slot.last_error_ms = None
            if clear_judge_time:
                slot.last_judge_time = 0.0

    def start(self, input_mode="game"):
        self._invalidate_inputs()
        self._input_mode = input_mode
        self.expected_generation = self.engine.play(0)
        self.desired_playing = True
        self.paused = False
        self._auto_target_cursor = 0
        self._auto_schedule = None
        self._reset_slots(clear_judge_time=True)
        self._round_reported = False
        self._activate_inputs()
        self.message("等待启动拍手", "拍手启动；归属小节结束后逐拍预备，再进入正式游戏", PURPLE)
        for slot in self.players:
            slot.feedback = self.feedback
            slot.feedback_time = self.feedback_time
        self.record("start", entry_time=None, input_mode=input_mode, player_count=self.player_count)

    def reset_round(self):
        self._invalidate_inputs()
        self._reset_slots(clear_judge_time=False)
        self._round_reported = False
        if self.desired_playing:
            self._activate_inputs()
        self.message("等待启动拍手", "拍手启动；归属小节结束后逐拍预备，再进入正式游戏", PURPLE)
        for slot in self.players:
            slot.feedback = self.feedback
            slot.feedback_time = self.feedback_time
        self.record("reset_round")

    def toggle_pause(self):
        if self.paused:
            self._invalidate_inputs()
            self.engine.resume()
            self.paused = False
            self.desired_playing = True
            self._activate_inputs()
            self.message("继续练习", "目标仍跟随原音乐位置", GREEN)
            self.record("resume")
        elif self.desired_playing:
            if self.engine.reading().position >= self.engine.duration:
                return
            self._invalidate_inputs()
            self.engine.pause()
            self.paused = True
            self.desired_playing = False
            self.message("已暂停", "按 P 继续；空格不触发输入")
            self.record("pause")

    def stop(self):
        self._invalidate_inputs()
        self.expected_generation = self.engine.stop()
        self.desired_playing = False
        self.paused = False
        self._reset_slots(clear_judge_time=True)
        self._round_reported = False
        self.message("已停止", "按 Enter 重新播放")
        for slot in self.players:
            slot.feedback = self.feedback
            slot.feedback_time = self.feedback_time
        self.record("stop")

    def clap(self, host_time=None, music_time=None, play_sound=True, source="keyboard", player=0):
        if isinstance(player, bool) or not isinstance(player, int) or not 0 <= player < len(self.players):
            self.record("input_ignored", reason="invalid_player", player=player, source=source)
            return
        host_time = perf_counter() if host_time is None else host_time
        reading = self.engine.reading(host_time)
        grace = self.config.window_ms / 1000 + max(self.config.input_offset_ms, 0) / 1000
        in_tail = reading.position >= self.engine.duration and reading.tail_seconds <= grace
        if not self.desired_playing or not (reading.playing or in_tail) or reading.generation != self.expected_generation:
            self.message("当前未播放", "按 Enter 开始，或按 P 继续")
            return
        if play_sound:
            self.engine.trigger_clap()
        # 正常输入在键盘事件分发时计时。自动验证可传入已知音乐位置。
        position = reading.position + reading.tail_seconds if music_time is None else music_time
        if self.input_settle_seconds:
            self._pending_inputs.append(JudgmentInput(host_time, position, source, "game", player=player))
            return
        self._judge_clap(host_time, position, source, player=player)

    def _judge_clap(self, host_time, position, source, player=0):
        slot = self.players[player]
        allow_out_of_order = self.clap_input is not None and source != "keyboard"
        if not allow_out_of_order and position + 1e-9 < slot.last_judge_time:
            self.record("input_discarded", source=source, player=player, host_time=host_time,
                        music_time=position, reason="out_of_order")
            return
        slot.last_judge_time = max(position, slot.last_judge_time)
        advance_time = position - self.input_judgment_grace_seconds
        self._advance_session(advance_time)
        if not self.round_started or self.round_finished:
            if not slot.session.try_start(position):
                if not self.round_started:
                    reasons = {"before_chart": "音乐拍点开始后可拍手启动", "insufficient_music": "剩余音乐不足以容纳预备和正式游戏，请重播或减少游戏小节数"}
                    self.message("等待启动拍手", reasons.get(slot.session.start_rejection, "拍手即可启动"), PURPLE)
                    for member in self.players:
                        member.feedback = self.feedback
                        member.feedback_time = self.feedback_time
                self.record("clap", source=source, player=player, host_time=host_time, music_time=position,
                            corrected_time=position - self.config.input_offset_ms / 1000,
                            target_index=None, target_time=None, status="waiting", error_ms=None)
                return
            for other in self.players:
                if other is not slot:
                    other.session.sync_start_from(slot.session)
            now = perf_counter()
            for member in self.players:
                member.logged_states.clear()
                member.logged_preparation_states.clear()
                member.outcome_reported = False
                member.last_error_ms = None
                member.feedback = ("已启动", "等归属小节结束，下一小节逐拍预备", PURPLE)
                member.feedback_time = now
            self._round_reported = False
            self.record("round_start", trigger_player=player, entry_time=slot.session.entry_time,
                        preparation_start_time=slot.session.preparation_start_time,
                        round_end_time=slot.session.round_end_time, game_bars=self.config.game_bars,
                        round_game_bars=slot.session.round_game_bars,
                        trigger_time=slot.session.trigger_time, attributed_bar=slot.session.attributed_bar)
            self.message("已启动", "等归属小节结束，下一小节逐拍预备", PURPLE)
            self.record("clap", source=source, player=player, host_time=host_time, music_time=position,
                        corrected_time=position - self.config.input_offset_ms / 1000,
                        target_index=None, target_time=None, status="trigger", error_ms=None)
            return
        if slot.session.finished:
            status = "failed" if slot.session.failed else "completed"
            slot.feedback = ("已出局" if slot.session.failed else "完成", "",
                             RED if slot.session.failed else GREEN)
            slot.feedback_time = perf_counter()
            self.record("clap", source=source, player=player, host_time=host_time, music_time=position,
                        corrected_time=position - self.config.input_offset_ms / 1000,
                        target_index=None, target_time=None, status=status, error_ms=None,
                        mistakes=slot.session.mistakes, mistake_beats=sorted(slot.session.mistake_beats))
            return
        result = slot.session.judge(position, allow_out_of_order=allow_out_of_order)
        slot.last_error_ms = result.error_ms
        labels = {"hit": "命中", "early": "太早了", "late": "太晚了",
                  "duplicate": "重复拍掌", "rest_miss": "休止错误",
                  "waiting": "等待预备", "preparing": "跟拍预备",
                  "preparation_hit": "预备拍命中", "preparation_duplicate": "预备重复拍掌"}
        color = GREEN if result.status in ("hit", "preparation_hit") else PURPLE if result.status in (
            "waiting", "preparing", "preparation_duplicate") else RED
        detail = f"{result.error_ms:+.1f} ms" if result.error_ms is not None else "拍掌声已触发"
        if result.status == "rest_miss":
            slot.feedback = ("", "", RED)
        else:
            slot.feedback = (labels.get(result.status, result.status), detail, color)
        slot.feedback_time = perf_counter()
        if len(self.players) == 1:
            self.feedback = slot.feedback
            self.feedback_time = slot.feedback_time
        self.record("clap", source=source, player=player, host_time=host_time, music_time=position,
                    corrected_time=position - self.config.input_offset_ms / 1000,
                    target_index=result.target.index if result.target else None,
                    target_time=result.target.time if result.target else None,
                    status=result.status, error_ms=result.error_ms, mistakes=slot.session.mistakes,
                    mistake_beats=sorted(slot.session.mistake_beats))
        self._report_outcome()

    def reload(self):
        try:
            config = load_config(self.config_path)
        except Exception as exc:
            self.message("配置未加载", str(exc), RED)
            return False
        return self._activate_config(config)

    def preview_settings(self, updates, expected_text, tempo_only=False):
        """用草稿曲目与参数试听／校准；不写配置，离开页面时恢复。"""
        try:
            _, config = prepare_config_update(self.config_path, updates, expected_text)
            if tempo_only:
                # 速度采样不依赖首拍；短曲目的未知起点不能阻止独立速度校准。
                # 此临时起点只供无计分的试听使用，不修改页面草稿或磁盘配置。
                config = replace(config, beat_start_seconds=0, beat_offset_ms=0)
        except Exception as exc:
            self.message("设置未应用", str(exc), RED)
            return False
        return self._activate_config(config)

    def apply_settings(self, updates, expected_text):
        try:
            text, config = prepare_config_update(self.config_path, updates, expected_text)
        except Exception as exc:
            self.message("设置未保存", str(exc), RED)
            return False
        if "player_count" in updates:
            self._player_count_override = None
        return self._activate_config(config, text, expected_text)

    def _activate_config(self, config, text=None, expected_text=None):
        # 先验证并解码；设备和保存均成功后才替换当前设置。
        config = self._apply_runtime_overrides(config)
        try:
            replacement = AudioEngine(config)
            players = self._build_players(config, replacement.duration)
        except Exception as exc:
            self.message("配置未加载", str(exc), RED)
            return False
        self.stop()
        old_engine = self.engine
        try:
            old_engine.close()
        except Exception as exc:
            self.message("音频设备无法停止", str(exc), RED)
            return False
        try:
            replacement.open()
            if text is not None:
                save_config_text(self.config_path, text, expected_text)
        except Exception as exc:
            replacement.close()
            try:
                old_engine.open()
            except Exception as restore_error:
                self.message("音频设备无法打开", f"{exc}；恢复失败：{restore_error}", RED)
                return False
            self.message("设置未应用", str(exc), RED)
            return False
        self.engine, self.config, self.players = replacement, config, players
        self.expected_generation = replacement.generation
        self._configure_input()
        self.message("设置已保存" if text is not None else "配置已加载",
                     f"首拍 {self.chart.start:.3f} 秒；按 Enter 重播", GREEN)
        for slot in self.players:
            slot.feedback = self.feedback
            slot.feedback_time = self.feedback_time
        self.record("reload", music_path=str(config.music_path), bpm=config.bpm,
                    beats_per_bar=config.beats_per_bar, patterns=config.patterns, game_bars=config.game_bars,
                    max_mistakes=config.max_mistakes, player_count=config.player_count,
                    note_values=config.note_values, beat_start=self.chart.start,
                    beat_offset_ms=config.beat_offset_ms, input_offset_ms=config.input_offset_ms,
                    window_ms=config.window_ms, blocksize=config.blocksize)
        return True

    def _advance_session(self, music_time):
        for slot in self.players:
            slot.session.advance(music_time)
            for index, state in slot.session.states.items():
                if index not in slot.logged_states:
                    self.record("target", player=slot.index, target_index=index, status=state,
                                target_time=slot.session.score_chart.targets[index].time)
                    slot.logged_states.add(index)
            for index, state in slot.session.preparation_states.items():
                if index not in slot.logged_preparation_states:
                    self.record("preparation_target", player=slot.index, beat_index=index, status=state)
                    slot.logged_preparation_states.add(index)
        self._report_outcome()

    def _report_outcome(self):
        for slot in self.players:
            if slot.session.finished and not slot.outcome_reported:
                slot.outcome_reported = True
                if len(self.players) > 1:
                    slot.feedback = ("已出局" if slot.session.failed else "完成", "",
                                     RED if slot.session.failed else GREEN)
                    slot.feedback_time = perf_counter()
                self.record("player_round_end", player=slot.index, name=slot.name,
                            outcome="failed" if slot.session.failed else "completed",
                            hits=slot.session.hits, misses=slot.session.misses,
                            mistakes=slot.session.mistakes, mistake_beats=sorted(slot.session.mistake_beats),
                            accuracy=slot.session.accuracy, failure_time=slot.session.failure_time,
                            failure_reason=slot.session.failure_reason,
                            round_end_time=slot.session.round_end_time)
        if self.round_finished and not self._round_reported:
            self._round_reported = True
            if len(self.players) == 1:
                slot = self.players[0]
                outcome = "failed" if slot.session.failed else "completed"
                accuracy = f"{slot.session.accuracy:.0%}" if slot.session.accuracy is not None else "—"
                if slot.session.failed:
                    self.engine.stop()
                self.message("本轮失败" if slot.session.failed else "本轮完成",
                             f"命中 {slot.session.hits} · 漏拍 {slot.session.misses} · 错误 {slot.session.mistakes} · 准确率 {accuracy}；拍手重来",
                             RED if slot.session.failed else GREEN)
                self.record("round_end", outcome=outcome, hits=slot.session.hits, misses=slot.session.misses,
                            mistakes=slot.session.mistakes, mistake_beats=sorted(slot.session.mistake_beats),
                            accuracy=slot.session.accuracy, failure_time=slot.session.failure_time,
                            failure_reason=slot.session.failure_reason, round_end_time=slot.session.round_end_time)
                return
            all_failed = self.round_all_failed
            outcome = "failed" if all_failed else "completed"
            summary = " · ".join(
                f"{s.name} {'出局' if s.session.failed else (f'{s.session.accuracy:.0%}' if s.session.accuracy is not None else '—')}"
                for s in self.players
            )
            self.message("本轮失败" if all_failed else "本轮完成", f"{summary}；拍手重来",
                         RED if all_failed else GREEN)
            self.record("round_end", outcome=outcome,
                        hits=sum(s.session.hits for s in self.players),
                        misses=sum(s.session.misses for s in self.players),
                        mistakes=sum(s.session.mistakes for s in self.players),
                        players=[{
                            "player": s.index, "name": s.name, "failed": s.session.failed,
                            "hits": s.session.hits, "misses": s.session.misses,
                            "mistakes": s.session.mistakes, "accuracy": s.session.accuracy,
                        } for s in self.players])

    def update(self):
        # 先固定结算水位，再排空输入；随后到达且仍在接收预算内的事件
        # 不会落在该水位之前，避免刚确认的拍掌被提前记漏。
        reading = self.engine.reading()
        self.poll_inputs()
        calibration = []
        if reading.generation == self.expected_generation:
            # 音乐播完后，按实际主机时钟等待最后目标的窗口与输入补偿余量。
            end_time = reading.position + reading.tail_seconds
            calibration = self._flush_inputs(end_time - self.input_settle_seconds)
            if end_time >= self.engine.duration:
                grace = self.config.window_ms / 1000 + max(self.config.input_offset_ms, 0) / 1000
                if self.desired_playing and reading.tail_seconds > grace + self.input_settle_seconds:
                    self._invalidate_inputs()
                    self.message("播放结束", "按 Backspace 重来；本轮结果已保存", GREEN)
                    self.desired_playing = False
                    self.record("ended", music_time=reading.position)
            self._advance_session(end_time - self.input_judgment_grace_seconds)
        if self.engine.stream is not None and not self.engine.stream.active:
            self._invalidate_inputs()
            self.desired_playing = False
            self.message("音频输出已中断", "检查输出设备后按 F5 重新连接", RED)
        return calibration

    def inject_due_targets(self):
        """自动验证使用预先已知的输入时间戳，不模拟人的按键延迟。"""
        reading = self.engine.reading()
        grace = self.config.window_ms / 1000 + max(self.config.input_offset_ms, 0) / 1000
        in_tail = reading.position >= self.engine.duration and reading.tail_seconds <= grace
        if not (reading.playing or in_tail) or reading.generation != self.expected_generation:
            return
        corrected = reading.position + reading.tail_seconds - self.config.input_offset_ms / 1000
        if self._auto_schedule is None:
            plans = [
                RhythmSession(slot.chart, self.config.window_ms, self.config.input_offset_ms,
                              game_bars=self.config.game_bars, max_mistakes=self.config.max_mistakes)
                for slot in self.players
            ]
            onset = max(0.0, self.chart.start + self.config.input_offset_ms / 1000)
            if not plans[0].try_start(onset):
                self._auto_schedule = ()
                return
            for plan in plans[1:]:
                plan.sync_start_from(plans[0])
            schedule = [(plans[0].trigger_time, 0)]
            for index, plan in enumerate(plans):
                schedule.extend((target.time, index) for target in plan.preparation_targets)
                schedule.extend((target.time, index) for target in plan.formal_targets)
            schedule.sort(key=lambda item: (item[0], item[1]))
            self._auto_schedule = tuple(schedule)
        while self._auto_target_cursor < len(self._auto_schedule):
            onset, player_index = self._auto_schedule[self._auto_target_cursor]
            if onset > corrected:
                break
            self._auto_target_cursor += 1
            self.clap(music_time=onset + self.config.input_offset_ms / 1000, player=player_index)

    def close(self):
        if self._closed:
            return
        self._closed = True
        self._invalidate_inputs()
        self.inputs.invalidate_source()
        if self.clap_input is not None:
            self.clap_input.close()
        if not self.log.closed:
            self.poll_inputs()
        self.engine.close()
        if not self.log.closed:
            self.log.close()
