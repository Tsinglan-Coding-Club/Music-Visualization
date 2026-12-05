import { WebAudioBridge } from "./audio_bridge.js";
import { WebCanvasBridge } from "./canvas_bridge.js";

const PYODIDE_CDN = "https://cdn.jsdelivr.net/pyodide/v0.27.5/full/pyodide.js";

const KEY_CODE_MAP = {
  Space: 32,
  Enter: 13,
  NumpadEnter: 10013,
  Tab: 9,
  F1: 112,
  F5: 116,
  KeyR: 82,
  KeyP: 80,
  KeyS: 83,
  KeyJ: 74,
  KeyK: 75,
  KeyL: 76,
  KeyA: 65,
  KeyC: 67,
  KeyX: 88,
  KeyV: 86,
  Backspace: 8,
  Delete: 46,
  Escape: 27,
  ArrowLeft: 37,
  ArrowRight: 39,
  ArrowUp: 38,
  ArrowDown: 40,
  Home: 36,
  End: 35,
};

const BLOCK_DEFAULT_CODES = new Set([
  "Space",
  "Tab",
  "F1",
  "F5",
  "Backspace",
  "ArrowLeft",
  "ArrowRight",
  "ArrowUp",
  "ArrowDown",
]);

function loadScript(src) {
  return new Promise((resolve, reject) => {
    const el = document.createElement("script");
    el.src = src;
    el.async = true;
    el.onload = () => resolve();
    el.onerror = () => reject(new Error(`无法加载脚本：${src}`));
    document.head.appendChild(el);
  });
}

function getModifiers(e) {
  let mod = 0;
  if (e.shiftKey) mod |= 1;
  if (e.ctrlKey) mod |= 2;
  if (e.metaKey) mod |= 4;
  return mod;
}

class WebAppController {
  constructor() {
    this.canvas = document.getElementById("game-canvas");
    this.stageViewport = document.querySelector(".stage-viewport");
    this.stageFrame = document.getElementById("canvas-frame");
    this.loader = document.getElementById("loading-overlay");
    this.loaderText = document.getElementById("loading-text");
    this.loaderSub = document.getElementById("loading-sub");
    this.trackSelect = document.getElementById("track-select");
    this.fileInput = document.getElementById("audio-upload-input");
    this.btnDesktop = document.getElementById("mode-desktop");
    this.btnStage = document.getElementById("mode-stage");
    this.btnAudience = document.getElementById("toggle-audience");
    this.btnFullscreen = document.getElementById("btn-fullscreen");
    this.btnUpload = document.getElementById("btn-upload");
    this.playerBtns = [
      document.getElementById("players-1"),
      document.getElementById("players-2"),
      document.getElementById("players-3"),
    ];
    this.btnPlay = document.getElementById("ctrl-play");
    this.btnReset = document.getElementById("ctrl-reset");
    this.btnSettings = document.getElementById("ctrl-settings");
    this.clapBtns = [
      document.getElementById("clap-a"),
      document.getElementById("clap-b"),
      document.getElementById("clap-c"),
    ];
    this.hintBar = document.getElementById("footer-hint");
    this.statusBadge = document.getElementById("status-badge");

    this.audioBridge = new WebAudioBridge();
    this.canvasBridge = new WebCanvasBridge(this.canvas);
    this.pyodide = null;
    this.host = null;
    this.tracksCatalog = [];
    this.activeTrackId = "";
    this.lastStatus = null;
    this.lastFrameTime = 0;
    this.animating = false;
  }

  setLoading(main, sub = "") {
    if (this.loaderText) this.loaderText.textContent = main;
    if (this.loaderSub) this.loaderSub.textContent = sub;
  }

  hideLoading() {
    if (this.loader) this.loader.classList.add("hidden");
  }

  showError(msg) {
    this.setLoading("初始化失败", msg);
    if (this.loader) {
      this.loader.classList.remove("hidden");
      this.loader.classList.add("error");
    }
  }

  async init() {
    try {
      this.setLoading("正在加载素材与曲目清单…", "读取火锅贴图、音乐字体与默认音轨");
      const [manifestResp, tracksResp, bundleResp] = await Promise.all([
        fetch("./asset_manifest.json"),
        fetch("./tracks/tracks.json"),
        fetch("./app_bundle.zip"),
      ]);
      if (!manifestResp.ok) throw new Error(`asset_manifest.json 加载失败 (${manifestResp.status})`);
      if (!tracksResp.ok) throw new Error(`tracks.json 加载失败 (${tracksResp.status})`);
      if (!bundleResp.ok) throw new Error(`app_bundle.zip 加载失败 (${bundleResp.status})`);

      const [manifest, tracksJson, bundleBuffer] = await Promise.all([
        manifestResp.json(),
        tracksResp.json(),
        bundleResp.arrayBuffer(),
      ]);

      this.tracksCatalog = tracksJson.tracks || [];
      const defaultTrack =
        this.tracksCatalog.find((t) => t.id === tracksJson.default_track_id) || this.tracksCatalog[0];
      if (!defaultTrack) throw new Error("tracks.json 中没有可用曲目");
      this.activeTrackId = defaultTrack.id;

      this.setLoading("正在解码默认音乐与加载 Python 运行时…", "首次打开约需数秒，请稍候");
      await Promise.all([
        document.fonts.ready,
        this.canvasBridge.preloadImages(manifest.images || []),
        this.audioBridge.preloadSfx(manifest.sounds || []),
        this._prepareTrackAudio(defaultTrack),
        loadScript(PYODIDE_CDN),
      ]);

      this.setLoading("正在启动《节奏火锅》引擎…", "解压脚本并初始化桌面模式（1 人）");
      this.pyodide = await window.loadPyodide();
      this.pyodide.FS.mkdirTree("/app");
      this.pyodide.unpackArchive(bundleBuffer, "zip", { extractDir: "/app" });
      this.pyodide.globals.set("__web_canvas_bridge", this.canvasBridge);
      this.pyodide.globals.set("__web_audio_bridge", this.audioBridge);
      this.pyodide.globals.set("__web_manifest_json", JSON.stringify(manifest));
      this.pyodide.globals.set("__web_default_track_json", JSON.stringify(defaultTrack));

      this.host = await this.pyodide.runPythonAsync(`
import sys
if "/app" not in sys.path:
    sys.path.insert(0, "/app")
from web_runtime.bootstrap import create_host
create_host("/app", __web_manifest_json, __web_default_track_json, __web_canvas_bridge, __web_audio_bridge)
`);

      this._populateTrackSelect();
      this._bindUI();
      this._syncCanvasResolution();
      this._updateToolbar(JSON.parse(this.host.frame(0.0)));
      this.hideLoading();
      this._startLoop();
    } catch (err) {
      console.error(err);
      this.showError(err?.message || String(err));
    }
  }

  async _prepareTrackAudio(track) {
    const vPath = `/app/music/${track.virtual_name || track.file || "track.mp3"}`;
    if (this.audioBridge.getTrackInfo(vPath)) return;
    if (track.synth) {
      this.audioBridge.buildSynthTrack(vPath, track);
      return;
    }
    if (track.file) {
      await this.audioBridge.fetchAndRegister(vPath, `./tracks/${encodeURIComponent(track.file)}`);
      return;
    }
    throw new Error(`曲目 ${track.title || track.id} 缺少音频文件`);
  }

  _populateTrackSelect() {
    this.trackSelect.innerHTML = "";
    for (const track of this.tracksCatalog) {
      const opt = document.createElement("option");
      opt.value = track.id;
      opt.textContent = track.title || track.id;
      this.trackSelect.appendChild(opt);
    }
    this.trackSelect.value = this.activeTrackId;
  }

  _syncCanvasResolution() {
    if (!this.host) return;
    const status = this.lastStatus || JSON.parse(this.host.frame(0.0));
    const targetW = status.design_width || 1280;
    const targetH = status.design_height || 800;
    if (this.stageViewport) {
      const vp = this.stageViewport.getBoundingClientRect();
      const availW = Math.max(240, vp.width - 28);
      const availH = Math.max(160, vp.height - 20);
      const ratio = targetW / targetH;
      let cssW = availW;
      let cssH = cssW / ratio;
      if (cssH > availH) {
        cssH = availH;
        cssW = cssH * ratio;
      }
      this.stageFrame.style.width = `${Math.floor(cssW)}px`;
      this.stageFrame.style.height = `${Math.floor(cssH)}px`;
    }
    this.canvasBridge.setLogicalSize(targetW, targetH);
    this.host.resize(targetW, targetH);
  }

  _bindUI() {
    // 全局首次手势即解锁 Web Audio
    const unlockOnce = () => this.audioBridge.unlockSync();
    window.addEventListener("pointerdown", unlockOnce, { passive: true });
    window.addEventListener("keydown", unlockOnce, { passive: true });

    this.btnDesktop.addEventListener("click", () => {
      this.btnDesktop.blur();
      this.audioBridge.unlockSync();
      const status = JSON.parse(this.host.set_mode(false));
      this._applyStatusAfterLayoutChange(status);
    });
    this.btnStage.addEventListener("click", () => {
      this.btnStage.blur();
      this.audioBridge.unlockSync();
      const status = JSON.parse(this.host.set_mode(true));
      this._applyStatusAfterLayoutChange(status);
    });

    this.playerBtns.forEach((btn, idx) => {
      btn.addEventListener("click", () => {
        btn.blur();
        this.audioBridge.unlockSync();
        const status = JSON.parse(this.host.set_players(idx + 1));
        this._updateToolbar(status);
      });
    });

    this.btnAudience.addEventListener("click", () => {
      this.btnAudience.blur();
      const status = JSON.parse(this.host.toggle_audience());
      this._updateToolbar(status);
    });

    this.trackSelect.addEventListener("change", async () => {
      const chosenId = this.trackSelect.value;
      this.trackSelect.blur();
      this.audioBridge.unlockSync();
      const track = this.tracksCatalog.find((t) => t.id === chosenId);
      if (!track) return;
      await this._switchTrack(track);
    });

    this.btnUpload.addEventListener("click", () => {
      this.btnUpload.blur();
      this.fileInput.click();
    });

    this.fileInput.addEventListener("change", async () => {
      const file = this.fileInput.files?.[0];
      this.fileInput.value = "";
      if (file) await this._handleUploadedFile(file);
    });

    // 支持拖放音频文件到页面上传
    window.addEventListener("dragover", (e) => e.preventDefault());
    window.addEventListener("drop", async (e) => {
      e.preventDefault();
      const file = e.dataTransfer?.files?.[0];
      if (file) await this._handleUploadedFile(file);
    });

    this.btnFullscreen.addEventListener("click", () => {
      this.btnFullscreen.blur();
      const target = document.getElementById("workspace-shell");
      if (!document.fullscreenElement) {
        target.requestFullscreen?.().catch(() => {});
      } else {
        document.exitFullscreen?.().catch(() => {});
      }
    });

    // 底部操作条使用 pointerdown，实现零抬起延迟且不抢焦点
    const bindInstant = (el, fn) => {
      el.addEventListener("pointerdown", (e) => {
        e.preventDefault();
        el.blur();
        this.audioBridge.unlockSync();
        fn();
      });
    };
    bindInstant(this.btnPlay, () => this.host.toggle_pause());
    bindInstant(this.btnReset, () => this.host.reset_round());
    bindInstant(this.btnSettings, () => this.host.open_settings());
    this.clapBtns.forEach((btn, idx) => {
      bindInstant(btn, () => this.host.clap(idx));
    });

    // Canvas 点击透传到 RhythmWindow.on_mouse_press
    this.canvas.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      this.audioBridge.unlockSync();
      const [ax, ay] = this.canvasBridge.clientToArcade(e.clientX, e.clientY);
      this.host.mouse_down(ax, ay, 1);
    });

    window.addEventListener("keydown", (e) => {
      if (!this.host) return;
      if (e.target && (e.target.tagName === "INPUT" || e.target.tagName === "SELECT")) {
        return;
      }
      if (BLOCK_DEFAULT_CODES.has(e.code)) {
        e.preventDefault();
      }
      if (e.repeat) return;
      this.audioBridge.unlockSync();

      const symbol = KEY_CODE_MAP[e.code];
      const modifiers = getModifiers(e);
      if (symbol !== undefined) {
        this.host.key_down(symbol, modifiers);
      }
      if (
        e.key &&
        e.key.length === 1 &&
        !e.ctrlKey &&
        !e.metaKey &&
        !e.altKey
      ) {
        this.host.text_input(e.key);
      }
    });

    window.addEventListener("keyup", (e) => {
      if (!this.host) return;
      const symbol = KEY_CODE_MAP[e.code];
      if (symbol !== undefined) {
        this.host.key_up(symbol, getModifiers(e));
      }
    });

    window.addEventListener("blur", () => {
      this.host?.blur();
    });

    window.addEventListener("resize", () => {
      this._syncCanvasResolution();
    });
  }

  async _switchTrack(track) {
    try {
      this.statusBadge.textContent = "加载音频中…";
      await this.audioBridge.unlock();
      await this._prepareTrackAudio(track);
      this.activeTrackId = track.id;
      const status = JSON.parse(this.host.select_track(JSON.stringify(track)));
      this._updateToolbar(status);
      this.trackSelect.value = track.id;
    } catch (err) {
      console.error(err);
      this.statusBadge.textContent = `音频错误：${err.message}`;
    }
  }

  async _handleUploadedFile(file) {
    try {
      this.statusBadge.textContent = `解码 ${file.name}…`;
      await this.audioBridge.unlock();
      const buf = await file.arrayBuffer();
      const safeName = file.name.replace(/[/\\]/g, "_");
      const vPath = `/app/music/${safeName}`;
      await this.audioBridge.decodeAndRegister(vPath, buf);
      const id = `upload-${safeName}-${Date.now()}`;
      const stem = safeName.replace(/\.[^.]+$/, "");
      const track = {
        id,
        title: `上传：${stem}`,
        virtual_name: safeName,
        uploaded: true,
      };
      this.tracksCatalog.push(track);
      this._populateTrackSelect();
      this.activeTrackId = id;
      this.trackSelect.value = id;
      const status = JSON.parse(this.host.select_track(JSON.stringify(track)));
      this._updateToolbar(status);
    } catch (err) {
      console.error(err);
      this.statusBadge.textContent = `无法解码音频：${err.message || err}`;
    }
  }

  _applyStatusAfterLayoutChange(status) {
    this.lastStatus = status;
    this._syncCanvasResolution();
    this._updateToolbar(status);
  }

  _updateToolbar(status) {
    const prev = this.lastStatus;
    this.lastStatus = status;
    if (
      prev &&
      (prev.design_width !== status.design_width || prev.design_height !== status.design_height)
    ) {
      this._syncCanvasResolution();
    }

    this.btnDesktop.classList.toggle("active", !status.stage_mode);
    this.btnStage.classList.toggle("active", status.stage_mode);
    this.btnAudience.classList.toggle("hidden", !status.stage_mode);
    this.btnAudience.classList.toggle("active", Boolean(status.audience_view));
    this.btnAudience.textContent = status.audience_view ? "观众视图 ✓" : "排练视图";

    this.playerBtns.forEach((btn, idx) => {
      btn.classList.toggle("active", status.player_count === idx + 1);
    });

    this.clapBtns.forEach((btn, idx) => {
      btn.classList.toggle("hidden", idx >= status.player_count);
    });

    if (status.paused) {
      this.btnPlay.textContent = "继续 (P)";
    } else if (status.playing) {
      this.btnPlay.textContent = "暂停 (P)";
    } else {
      this.btnPlay.textContent = "播放 (Enter)";
    }

    this.btnSettings.textContent = status.settings_open ? "关闭设置 (Esc)" : "设置 (F1)";
    this.statusBadge.textContent = `${status.bpm} BPM · ${status.player_count} 人${
      status.stage_mode ? " · 32:10 舞台" : " · 桌面"
    }`;

    if (status.player_count === 1) {
      this.hintBar.textContent = "Enter 播放 · Space / A / J 拍手 · P 暂停 · R 重置 · F1 设置/校准";
    } else {
      const keys = status.player_count === 2 ? "J / K" : "J / K / L";
      this.hintBar.textContent = `Enter 播放 · ${keys} 拍手（Space / A = 玩家 A）· P 暂停 · F1 设置`;
    }
  }

  _startLoop() {
    if (this.animating) return;
    this.animating = true;
    this.lastFrameTime = performance.now();
    const tick = (now) => {
      const dt = Math.min(0.05, Math.max(0.0, (now - this.lastFrameTime) / 1000.0));
      this.lastFrameTime = now;
      if (this.host) {
        try {
          const status = JSON.parse(this.host.frame(dt));
          this._updateToolbar(status);
        } catch (err) {
          console.error("Frame error:", err);
        }
      }
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }
}

window.addEventListener("DOMContentLoaded", () => {
  const app = new WebAppController();
  app.init();
});
