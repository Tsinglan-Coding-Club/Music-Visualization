/**
 * Web Audio API 音频引擎桥接：
 * - 解码内置 MP3 与用户上传音频（AudioBuffer）
 * - 程序合成演示节拍与与桌面端一致的多瞬态短拍手音效
 * - 提供与 AudioEngine.reading() 对齐的 AudioContext.currentTime 时钟锚点
 */

export class WebAudioBridge {
  constructor() {
    this.ctx = null;
    this.tracks = new Map();       // key (virtual path or filename) -> { buffer, duration, sampleRate, channels }
    this.rawSfx = new Map();       // key -> ArrayBuffer (预取待解码)
    this.sfxBuffers = new Map();   // key -> AudioBuffer
    this.clapBuffer = null;
    this.musicSource = null;
    this.musicGain = null;
    this.playbackToken = 0;
  }

  _ensureContext() {
    if (!this.ctx) {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      this.ctx = new AudioCtx({ latencyHint: "interactive" });
      this.clapBuffer = this._buildClapBuffer(this.ctx.sampleRate);
    }
    return this.ctx;
  }

  async unlock() {
    const ctx = this._ensureContext();
    if (ctx.state === "suspended") {
      try {
        await ctx.resume();
      } catch (_) {
        // 某些浏览器仅在直接同步手势内允许 resume，后续按键/点击会再次尝试
      }
    }
    if (this.rawSfx.size > 0) {
      for (const [key, ab] of this.rawSfx.entries()) {
        if (!this.sfxBuffers.has(key)) {
          try {
            const decoded = await ctx.decodeAudioData(ab.slice(0));
            this.sfxBuffers.set(key, decoded);
          } catch (_) {
            // 音效解码失败不阻塞主流程
          }
        }
      }
    }
    return ctx;
  }

  unlockSync() {
    const ctx = this._ensureContext();
    if (ctx.state === "suspended") {
      ctx.resume().catch(() => {});
    }
    return ctx;
  }

  _normalizeKey(path) {
    return String(path || "").replace(/\\/g, "/");
  }

  _storeTrack(virtualPath, buffer) {
    const norm = this._normalizeKey(virtualPath);
    const filename = norm.split("/").pop();
    const record = {
      buffer,
      duration: buffer.duration,
      sampleRate: buffer.sampleRate,
      channels: Math.min(2, Math.max(1, buffer.numberOfChannels)),
    };
    this.tracks.set(norm, record);
    this.tracks.set(`/app/music/${filename}`, record);
    this.tracks.set(`music/${filename}`, record);
    this.tracks.set(filename, record);
    return {
      duration: record.duration,
      sampleRate: record.sampleRate,
      channels: record.channels,
    };
  }

  getTrackInfo(path) {
    const norm = this._normalizeKey(path);
    const found = this.tracks.get(norm) || this.tracks.get(norm.split("/").pop());
    if (!found) return null;
    return {
      duration: found.duration,
      sampleRate: found.sampleRate,
      channels: found.channels,
    };
  }

  async decodeAndRegister(virtualPath, arrayBuffer) {
    const ctx = this._ensureContext();
    const audioBuffer = await ctx.decodeAudioData(arrayBuffer.slice(0));
    return this._storeTrack(virtualPath, audioBuffer);
  }

  async fetchAndRegister(virtualPath, url) {
    const resp = await fetch(url);
    if (!resp.ok) {
      throw new Error(`加载音频失败 (${resp.status}): ${url}`);
    }
    const ab = await resp.arrayBuffer();
    return this.decodeAndRegister(virtualPath, ab);
  }

  buildSynthTrack(virtualPath, meta = {}) {
    const ctx = this._ensureContext();
    const sr = ctx.sampleRate || 48000;
    const bpm = Number(meta.bpm) || 140.0;
    const beatSec = 60.0 / bpm;
    const beatStart = Number.isFinite(Number(meta.beat_start_seconds)) ? Number(meta.beat_start_seconds) : 4.0;
    const beatsPerBar = Math.max(1, Number(meta.beats_per_bar) || 4);
    const duration = Math.max(16.0, Number(meta.duration_seconds) || 64.0);
    const totalSamples = Math.floor(duration * sr);
    const buffer = ctx.createBuffer(2, totalSamples, sr);
    const left = buffer.getChannelData(0);
    const right = buffer.getChannelData(1);

    const addTone = (startTime, freq0, freq1, lenSec, amp, pan = 0, wave = "sine") => {
      const startIdx = Math.max(0, Math.floor(startTime * sr));
      const count = Math.min(totalSamples - startIdx, Math.floor(lenSec * sr));
      if (count <= 0) return;
      const gL = amp * Math.cos((pan + 1) * Math.PI * 0.25);
      const gR = amp * Math.sin((pan + 1) * Math.PI * 0.25);
      let phase = 0;
      for (let i = 0; i < count; i++) {
        const t = i / sr;
        const u = i / count;
        const freq = freq0 + (freq1 - freq0) * Math.min(1, u * 2.5);
        phase += (2 * Math.PI * freq) / sr;
        const env = Math.exp(-t * (wave === "sine" ? 10 : 7)) * Math.min(1, t / 0.004);
        const s = (wave === "tri" ? (2 / Math.PI) * Math.asin(Math.sin(phase)) : Math.sin(phase)) * env;
        left[startIdx + i] += s * gL;
        right[startIdx + i] += s * gR;
      }
    };

    const addHat = (startTime, amp) => {
      const startIdx = Math.max(0, Math.floor(startTime * sr));
      const count = Math.min(totalSamples - startIdx, Math.floor(0.055 * sr));
      if (count <= 0) return;
      let seed = (startIdx * 1103515245 + 12345) >>> 0;
      for (let i = 0; i < count; i++) {
        seed = (seed * 1664525 + 1013904223) >>> 0;
        const n = (seed / 0xffffffff) * 2 - 1;
        const env = Math.exp(-(i / sr) * 75);
        const v = n * env * amp;
        left[startIdx + i] += v * 0.85;
        right[startIdx + i] += v;
      }
    };

    // 前导倒数轻拍（对应 beatStart 之前的 4 拍）
    for (let k = 4; k >= 1; k--) {
      const t = beatStart - k * beatSec;
      if (t >= 0.05) {
        addTone(t, k === 4 ? 880 : 660, k === 4 ? 880 : 660, 0.09, 0.22, 0, "sine");
      }
    }

    // 4 小节一段循环和弦根音 (F - G - Em - Am 氛围火锅律动)
    const bassRoots = [174.61, 196.0, 164.81, 220.0];
    let beatIdx = 0;
    while (true) {
      const t = beatStart + beatIdx * beatSec;
      if (t >= duration - 0.5) break;
      const beatInBar = beatIdx % beatsPerBar;
      const barIdx = Math.floor(beatIdx / beatsPerBar);
      if (beatInBar === 0) {
        addTone(t, 130, 48, 0.24, 0.62, 0, "sine");
        addTone(t, bassRoots[barIdx % bassRoots.length], bassRoots[barIdx % bassRoots.length], beatSec * 1.8, 0.22, -0.15, "tri");
      } else if (beatInBar === 2) {
        addTone(t, 118, 46, 0.20, 0.45, 0, "sine");
        addTone(t, bassRoots[barIdx % bassRoots.length] * 1.5, bassRoots[barIdx % bassRoots.length] * 1.5, beatSec * 0.9, 0.16, 0.15, "tri");
      } else {
        addTone(t, 220, 150, 0.10, 0.24, 0.1, "tri");
        addHat(t, 0.20);
      }
      addHat(t + beatSec * 0.5, 0.10);
      beatIdx += 1;
    }

    for (let i = 0; i < totalSamples; i++) {
      left[i] = Math.tanh(left[i]);
      right[i] = Math.tanh(right[i]);
    }
    return this._storeTrack(virtualPath, buffer);
  }

  _buildClapBuffer(sampleRate) {
    const length = Math.round(sampleRate * 0.16);
    const buffer = this.ctx.createBuffer(2, length, sampleRate);
    const ch0 = buffer.getChannelData(0);
    const ch1 = buffer.getChannelData(1);
    let seed = 90;
    let maxVal = 1e-6;
    const mono = new Float32Array(length);
    for (let i = 0; i < length; i++) {
      seed = (seed * 1664525 + 1013904223) >>> 0;
      const noise = (seed / 0xffffffff) * 2 - 1;
      const t = i / sampleRate;
      let env = Math.exp(-t * 45);
      if (t >= 0.012) env += 0.55 * Math.exp(-(t - 0.012) * 65);
      if (t >= 0.025) env += 0.30 * Math.exp(-(t - 0.025) * 80);
      const val = noise * env;
      mono[i] = val;
      if (Math.abs(val) > maxVal) maxVal = Math.abs(val);
    }
    for (let i = 0; i < length; i++) {
      const s = mono[i] / maxVal;
      ch0[i] = s;
      ch1[i] = s;
    }
    return buffer;
  }

  async preloadSfx(paths) {
    await Promise.all(
      paths.map(async (relPath) => {
        try {
          const resp = await fetch(`./${relPath}`);
          if (!resp.ok) return;
          const ab = await resp.arrayBuffer();
          const norm = this._normalizeKey(relPath);
          const filename = norm.split("/").pop();
          this.rawSfx.set(norm, ab);
          this.rawSfx.set(`/app/${norm}`, ab);
          this.rawSfx.set(filename, ab);
        } catch (_) {
          // 忽略单个音效加载失败
        }
      })
    );
  }

  play(path, offset = 0.0, volume = 0.65) {
    const ctx = this.unlockSync();
    this.stopMusic();
    const norm = this._normalizeKey(path);
    const track = this.tracks.get(norm) || this.tracks.get(norm.split("/").pop());
    if (!track) return ctx.currentTime;

    const src = ctx.createBufferSource();
    src.buffer = track.buffer;
    const gain = ctx.createGain();
    gain.gain.value = Math.max(0, Math.min(1.5, Number(volume) || 0));
    src.connect(gain);
    gain.connect(ctx.destination);
    const startAt = ctx.currentTime + 0.012;
    const safeOffset = Math.max(0, Math.min(track.duration - 0.01, Number(offset) || 0));
    src.start(startAt, safeOffset);

    this.playbackToken += 1;
    const token = this.playbackToken;
    this.musicSource = src;
    this.musicGain = gain;
    src.onended = () => {
      if (this.playbackToken === token && this.musicSource === src) {
        this.musicSource = null;
      }
    };
    return startAt;
  }

  stopMusic() {
    this.playbackToken += 1;
    if (this.musicSource) {
      try {
        this.musicSource.stop();
      } catch (_) {}
      try {
        this.musicSource.disconnect();
      } catch (_) {}
      this.musicSource = null;
    }
    if (this.musicGain) {
      try {
        this.musicGain.disconnect();
      } catch (_) {}
      this.musicGain = null;
    }
  }

  triggerClap(volume = 0.45) {
    const ctx = this.unlockSync();
    if (!this.clapBuffer) {
      this.clapBuffer = this._buildClapBuffer(ctx.sampleRate);
    }
    const src = ctx.createBufferSource();
    src.buffer = this.clapBuffer;
    const gain = ctx.createGain();
    gain.gain.value = Math.max(0, Math.min(1.5, Number(volume) || 0));
    src.connect(gain);
    gain.connect(ctx.destination);
    src.start(0);
  }

  playSfx(path) {
    const ctx = this.unlockSync();
    const norm = this._normalizeKey(path);
    const filename = norm.split("/").pop();
    const decoded = this.sfxBuffers.get(norm) || this.sfxBuffers.get(filename);
    if (decoded) {
      const src = ctx.createBufferSource();
      src.buffer = decoded;
      const gain = ctx.createGain();
      gain.gain.value = 0.55;
      src.connect(gain);
      gain.connect(ctx.destination);
      src.start(0);
      return;
    }
    const raw = this.rawSfx.get(norm) || this.rawSfx.get(filename);
    if (raw) {
      ctx.decodeAudioData(raw.slice(0)).then((buf) => {
        this.sfxBuffers.set(norm, buf);
        this.sfxBuffers.set(filename, buf);
        const src = ctx.createBufferSource();
        src.buffer = buf;
        const gain = ctx.createGain();
        gain.gain.value = 0.55;
        src.connect(gain);
        gain.connect(ctx.destination);
        src.start(0);
      }).catch(() => {});
    }
  }

  currentTime() {
    return this.ctx ? this.ctx.currentTime : 0.0;
  }

  outputLatencySeconds() {
    if (!this.ctx) return 0.0;
    const base = Number(this.ctx.baseLatency) || 0.0;
    const out = Number(this.ctx.outputLatency) || 0.0;
    return Math.max(0.0, base + out);
  }

  latencyMs() {
    return this.outputLatencySeconds() * 1000.0;
  }
}
