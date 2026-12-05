"""面向 Pyodide + Web Audio API 的音频引擎兼容层（替代 sounddevice/soundfile）。"""

from __future__ import annotations

from dataclasses import dataclass
import math
from time import perf_counter


@dataclass(frozen=True)
class ClockReading:
    generation: int
    position: float
    playing: bool
    tail_seconds: float = 0.0


class _NoopAudioBridge:
    def get_track_info(self, path: str):
        return {"duration": 60.0, "sample_rate": 48000, "channels": 2}

    def play(self, path: str, offset: float, volume: float) -> float:
        return perf_counter()

    def stop_music(self) -> None:
        pass

    def trigger_clap(self, volume: float) -> None:
        pass

    def play_sfx(self, path: str) -> None:
        pass

    def current_time(self) -> float:
        return perf_counter()

    def output_latency_seconds(self) -> float:
        return 0.0

    def latency_ms(self) -> float:
        return 0.0


_audio_bridge = _NoopAudioBridge()


def set_audio_bridge(bridge) -> None:
    global _audio_bridge
    _audio_bridge = bridge if bridge is not None else _NoopAudioBridge()


class AudioEngine:
    """保持与 rhythm_game.audio.AudioEngine 一致的接口与 generation 语义。"""

    def __init__(self, config):
        self.config = config
        info = _audio_bridge.get_track_info(str(config.music_path))
        if info is None:
            raise ValueError(f"找不到或尚未解码音乐：{config.music_path}")
        duration = float(info["duration"])
        sample_rate = int(info["sample_rate"])
        channels = int(info["channels"])
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError("音乐为空或包含无效采样")
        if channels not in (1, 2):
            raise ValueError("首版仅支持单声道／立体声音乐")
        self.duration = duration
        self.sample_rate = sample_rate
        self.channels = channels
        self.generation = 0
        self.underruns = 0
        self.stream = None  # 网页端不使用 sounddevice stream，避免 app.update() 误报中断
        self._opened = False
        self._playing = False
        self._paused = False
        self._play_ctx_start = 0.0
        self._play_offset = 0.0
        self._paused_pos = 0.0
        self._clap_delays_ms: list[float] = []

    def open(self):
        self._opened = True

    @property
    def latency_ms(self) -> float:
        return float(_audio_bridge.latency_ms()) if self._opened else 0.0

    def play(self, position: float = 0.0) -> int:
        if not math.isfinite(position) or not 0 <= position < self.duration:
            raise ValueError("播放位置必须在音乐范围内")
        self.generation += 1
        offset = float(position)
        self._play_ctx_start = float(_audio_bridge.play(str(self.config.music_path), offset, float(self.config.music_volume)))
        self._play_offset = offset
        self._paused_pos = offset
        self._playing = True
        self._paused = False
        return self.generation

    def pause(self):
        if self._playing:
            self._paused_pos = min(self.duration, self.reading().position)
            _audio_bridge.stop_music()
            self._playing = False
            self._paused = True

    def resume(self):
        if self._paused and self._paused_pos < self.duration:
            # 与桌面 AudioEngine.resume() 保持一致：不递增 generation。
            self._play_ctx_start = float(_audio_bridge.play(str(self.config.music_path), self._paused_pos, float(self.config.music_volume)))
            self._play_offset = self._paused_pos
            self._playing = True
            self._paused = False

    def stop(self) -> int:
        self.generation += 1
        _audio_bridge.stop_music()
        self._playing = False
        self._paused = False
        self._play_offset = 0.0
        self._paused_pos = 0.0
        return self.generation

    def trigger_clap(self):
        if self._playing or self._paused:
            _audio_bridge.trigger_clap(float(self.config.clap_volume))
            self._clap_delays_ms.append(max(0.0, float(_audio_bridge.latency_ms())))
            if len(self._clap_delays_ms) > 4096:
                self._clap_delays_ms = self._clap_delays_ms[-2048:]

    def latency_summary(self):
        if not self._clap_delays_ms:
            return {"count": 0}
        ordered = sorted(self._clap_delays_ms)
        count = len(ordered)
        p50 = ordered[min(count - 1, int((count - 1) * 0.50))]
        p95 = ordered[min(count - 1, int((count - 1) * 0.95))]
        return {"count": count, "p50_ms": float(p50), "p95_ms": float(p95), "max_ms": float(ordered[-1])}

    def reading(self, host_time=None) -> ClockReading:
        now = perf_counter()
        query = now if host_time is None else float(host_time)
        if self._playing:
            ctx_now = float(_audio_bridge.current_time())
            out_lat = max(0.0, float(_audio_bridge.output_latency_seconds()))
            # 严禁跨时钟相减：仅在 AudioContext.currentTime 同源计算当前位置，再叠加同源 perf_counter 偏移。
            pos_now = self._play_offset + max(0.0, ctx_now - self._play_ctx_start - out_lat)
            raw_pos = pos_now + (query - now)
            if raw_pos >= self.duration:
                return ClockReading(self.generation, self.duration, False, max(0.0, raw_pos - self.duration))
            return ClockReading(self.generation, max(0.0, raw_pos), True, 0.0)
        if self._paused:
            return ClockReading(self.generation, min(self._paused_pos, self.duration), False, 0.0)
        return ClockReading(self.generation, 0.0, False, 0.0)

    def close(self):
        _audio_bridge.stop_music()
        self._opened = False
        self._playing = False
        self._paused = False
        self._paused_pos = 0.0
        self._play_offset = 0.0
