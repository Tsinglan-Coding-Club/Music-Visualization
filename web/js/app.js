import { WebAudioBridge } from "./audio_bridge.js";
import { WebCanvasBridge } from "./canvas_bridge.js";

const PYODIDE_CDN = "https://cdn.jsdelivr.net/pyodide/v0.27.5/full/pyodide.js";
const LANG_STORAGE_KEY = "rhythm_hotpot_lang";

const KEY_CODE_MAP = {
  Space: 32,
  Enter: 13,
  NumpadEnter: 10013,
  Tab: 9,
  F1: 112,
  F2: 113,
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
  "F2",
  "F5",
  "Backspace",
  "ArrowLeft",
  "ArrowRight",
  "ArrowUp",
  "ArrowDown",
]);

const WEB_I18N = {
  en: {
    htmlLang: "en",
    pageTitle: "The Tonic Returns · Rhythm Hotpot Web Demo",
    brandTitle: "The Tonic Returns · Rhythm Hotpot",
    loadingBadge: "Loading…",
    modeDesktop: "Desktop 1280×800",
    modeStage: "Stage 32:10",
    playersSuffix: "P",
    audienceOn: "Audience View ✓",
    audienceOff: "Rehearsal View",
    trackLabel: "Track",
    uploadBtn: "Upload Audio",
    fullscreenBtn: "Fullscreen",
    initFail: "Initialization Failed",
    loadAssetsMain: "Loading assets and track catalog…",
    loadAssetsSub: "Loading hotpot sprites, music font & default track",
    loadAudioPyodideMain: "Decoding music and loading Python runtime…",
    loadAudioPyodideSub: "First load may take a few seconds, please wait",
    startEngineMain: "Starting Rhythm Hotpot engine…",
    startEngineSub: "Unpacking modules and initializing Desktop (1P)",
    clapA: "Clap A (Space / A / J)",
    clapB: "Clap B (K)",
    clapC: "Clap C (L)",
    resetBtn: "Reset (R)",
    playBtn: "Play (Enter)",
    pauseBtn: "Pause (P)",
    resumeBtn: "Resume (P)",
    settingsOpenBtn: "Settings (F1)",
    settingsCloseBtn: "Close Settings (Esc)",
    stageModeTag: "32:10 Stage",
    desktopModeTag: "Desktop",
    statusBadge: "{bpm} BPM · {count}P · {mode}",
    hint1P: "Enter: Play · Space / A / J: Clap · P: Pause · R: Reset · F1: Settings · F2: EN/中文",
    hintMulti: "Enter: Play · {keys}: Clap (Space / A = Player A) · P: Pause · F1: Settings · F2: EN/中文",
    audioLoading: "Loading audio…",
    audioError: "Audio error: {msg}",
    decodingFile: "Decoding {name}…",
    decodeFailed: "Unable to decode audio: {msg}",
    uploadPrefix: "Upload: {stem}",
    noTracksError: "No tracks available in tracks.json",
    missingAudioError: "Track {name} is missing an audio source",
    scriptLoadError: "Failed to load script: {src}",
    assetFetchError: "Failed to load {file} ({status})",
  },
  zh: {
    htmlLang: "zh-CN",
    pageTitle: "《主音归来》节奏火锅 · 网页演示版",
    brandTitle: "主音归来 · 节奏火锅",
    loadingBadge: "准备中…",
    modeDesktop: "桌面 1280×800",
    modeStage: "舞台 32:10",
    playersSuffix: "人",
    audienceOn: "观众视图 ✓",
    audienceOff: "排练视图",
    trackLabel: "曲目",
    uploadBtn: "上传音频",
    fullscreenBtn: "全屏",
    initFail: "初始化失败",
    loadAssetsMain: "正在加载素材与曲目清单…",
    loadAssetsSub: "读取火锅贴图、音乐字体与默认音轨",
    loadAudioPyodideMain: "正在解码默认音乐与加载 Python 运行时…",
    loadAudioPyodideSub: "首次打开约需数秒，请稍候",
    startEngineMain: "正在启动《节奏火锅》引擎…",
    startEngineSub: "解压脚本并初始化桌面模式（1 人）",
    clapA: "拍手 A (Space / A / J)",
    clapB: "拍手 B (K)",
    clapC: "拍手 C (L)",
    resetBtn: "重置 (R)",
    playBtn: "播放 (Enter)",
    pauseBtn: "暂停 (P)",
    resumeBtn: "继续 (P)",
    settingsOpenBtn: "设置 (F1)",
    settingsCloseBtn: "关闭设置 (Esc)",
    stageModeTag: "32:10 舞台",
    desktopModeTag: "桌面",
    statusBadge: "{bpm} BPM · {count} 人 · {mode}",
    hint1P: "Enter 播放 · Space / A / J 拍手 · P 暂停 · R 重置 · F1 设置/校准 · F2 EN/中文",
    hintMulti: "Enter 播放 · {keys} 拍手（Space / A = 玩家 A）· P 暂停 · F1 设置 · F2 EN/中文",
    audioLoading: "加载音频中…",
    audioError: "音频错误：{msg}",
    decodingFile: "解码 {name}…",
    decodeFailed: "无法解码音频：{msg}",
    uploadPrefix: "上传：{stem}",
    noTracksError: "tracks.json 中没有可用曲目",
    missingAudioError: "曲目 {name} 缺少音频文件",
    scriptLoadError: "无法加载脚本：{src}",
    assetFetchError: "{file} 加载失败 ({status})",
  },
};

function detectInitialLang() {
  try {
    const param = new URLSearchParams(window.location.search).get("lang");
    if (param === "zh" || param === "en") return param;
    const saved = window.localStorage.getItem(LANG_STORAGE_KEY);
    if (saved === "zh" || saved === "en") return saved;
  } catch {
    // Ignore storage/URL access errors
  }
  return "en";
}

function loadScript(src, errorText) {
  return new Promise((resolve, reject) => {
    const el = document.createElement("script");
    el.src = src;
    el.async = true;
    el.onload = () => resolve();
    el.onerror = () => reject(new Error(errorText));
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
    this.lang = detectInitialLang();
    this.canvas = document.getElementById("game-canvas");
    this.stageViewport = document.querySelector(".stage-viewport");
    this.stageFrame = document.getElementById("canvas-frame");
    this.loader = document.getElementById("loading-overlay");
    this.loaderText = document.getElementById("loading-text");
    this.loaderSub = document.getElementById("loading-sub");
    this.brandTitle = document.getElementById("brand-title");
    this.trackLabel = document.getElementById("track-label");
    this.trackSelect = document.getElementById("track-select");
    this.fileInput = document.getElementById("audio-upload-input");
    this.btnDesktop = document.getElementById("mode-desktop");
    this.btnStage = document.getElementById("mode-stage");
    this.btnAudience = document.getElementById("toggle-audience");
    this.btnFullscreen = document.getElementById("btn-fullscreen");
    this.btnUpload = document.getElementById("btn-upload");
    this.btnLangEn = document.getElementById("lang-en");
    this.btnLangZh = document.getElementById("lang-zh");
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

  _wt(key, params = null) {
    const dict = WEB_I18N[this.lang] || WEB_I18N.en;
    let template = dict[key] ?? WEB_I18N.en[key] ?? key;
    if (params) {
      for (const [k, v] of Object.entries(params)) {
        template = template.replaceAll(`{${k}}`, String(v));
      }
    }
    return template;
  }

  _trackLabel(track) {
    if (track.uploaded && track.stem) {
      return this._wt("uploadPrefix", { stem: track.stem });
    }
    if (this.lang === "zh") {
      return track.title_zh || track.title || track.id;
    }
    return track.title_en || track.title || track.id;
  }

  _applyLanguageToDOM(lang) {
    this.lang = lang === "zh" ? "zh" : "en";
    try {
      window.localStorage.setItem(LANG_STORAGE_KEY, this.lang);
    } catch {
      // Ignore storage failures
    }
    document.documentElement.lang = this._wt("htmlLang");
    document.title = this._wt("pageTitle");
    if (this.brandTitle) this.brandTitle.textContent = this._wt("brandTitle");
    if (this.btnDesktop) this.btnDesktop.textContent = this._wt("modeDesktop");
    if (this.btnStage) this.btnStage.textContent = this._wt("modeStage");
    this.playerBtns.forEach((btn, idx) => {
      if (btn) btn.textContent = `${idx + 1}${this._wt("playersSuffix")}`;
    });
    if (this.trackLabel) this.trackLabel.textContent = this._wt("trackLabel");
    if (this.btnUpload) this.btnUpload.textContent = this._wt("uploadBtn");
    if (this.btnFullscreen) this.btnFullscreen.textContent = this._wt("fullscreenBtn");
    if (this.btnLangEn) this.btnLangEn.classList.toggle("active", this.lang === "en");
    if (this.btnLangZh) this.btnLangZh.classList.toggle("active", this.lang === "zh");
    if (this.clapBtns[0]) this.clapBtns[0].textContent = this._wt("clapA");
    if (this.clapBtns[1]) this.clapBtns[1].textContent = this._wt("clapB");
    if (this.clapBtns[2]) this.clapBtns[2].textContent = this._wt("clapC");
    if (this.btnReset) this.btnReset.textContent = this._wt("resetBtn");
    if (!this.lastStatus && this.statusBadge) {
      this.statusBadge.textContent = this._wt("loadingBadge");
    }
    if (this.tracksCatalog.length > 0) {
      this._populateTrackSelect();
    }
  }

  _setLanguage(lang) {
    const normalized = lang === "zh" ? "zh" : "en";
    this._applyLanguageToDOM(normalized);
    if (this.host) {
      const status = JSON.parse(this.host.set_language(normalized));
      this._updateToolbar(status);
    }
  }

  setLoading(main, sub = "") {
    if (this.loaderText) this.loaderText.textContent = main;
    if (this.loaderSub) this.loaderSub.textContent = sub;
  }

  hideLoading() {
    if (this.loader) this.loader.classList.add("hidden");
  }

  showError(msg) {
    this.setLoading(this._wt("initFail"), msg);
    if (this.loader) {
      this.loader.classList.remove("hidden");
      this.loader.classList.add("error");
    }
  }

  async init() {
    this._applyLanguageToDOM(this.lang);
    try {
      this.setLoading(this._wt("loadAssetsMain"), this._wt("loadAssetsSub"));
      const [manifestResp, tracksResp, bundleResp] = await Promise.all([
        fetch("./asset_manifest.json"),
        fetch("./tracks/tracks.json"),
        fetch("./app_bundle.zip"),
      ]);
      if (!manifestResp.ok) throw new Error(this._wt("assetFetchError", { file: "asset_manifest.json", status: manifestResp.status }));
      if (!tracksResp.ok) throw new Error(this._wt("assetFetchError", { file: "tracks.json", status: tracksResp.status }));
      if (!bundleResp.ok) throw new Error(this._wt("assetFetchError", { file: "app_bundle.zip", status: bundleResp.status }));

      const [manifest, tracksJson, bundleBuffer] = await Promise.all([
        manifestResp.json(),
        tracksResp.json(),
        bundleResp.arrayBuffer(),
      ]);

      this.tracksCatalog = tracksJson.tracks || [];
      const defaultTrack =
        this.tracksCatalog.find((t) => t.id === tracksJson.default_track_id) || this.tracksCatalog[0];
      if (!defaultTrack) throw new Error(this._wt("noTracksError"));
      this.activeTrackId = defaultTrack.id;

      this.setLoading(this._wt("loadAudioPyodideMain"), this._wt("loadAudioPyodideSub"));
      await Promise.all([
        document.fonts.ready,
        this.canvasBridge.preloadImages(manifest.images || []),
        this.audioBridge.preloadSfx(manifest.sounds || []),
        this._prepareTrackAudio(defaultTrack),
        loadScript(PYODIDE_CDN, this._wt("scriptLoadError", { src: PYODIDE_CDN })),
      ]);

      this.setLoading(this._wt("startEngineMain"), this._wt("startEngineSub"));
      this.pyodide = await window.loadPyodide();
      this.pyodide.FS.mkdirTree("/app");
      this.pyodide.unpackArchive(bundleBuffer, "zip", { extractDir: "/app" });
      this.pyodide.globals.set("__web_canvas_bridge", this.canvasBridge);
      this.pyodide.globals.set("__web_audio_bridge", this.audioBridge);
      this.pyodide.globals.set("__web_manifest_json", JSON.stringify(manifest));
      this.pyodide.globals.set("__web_default_track_json", JSON.stringify(defaultTrack));
      this.pyodide.globals.set("__web_initial_lang", this.lang);

      this.host = await this.pyodide.runPythonAsync(`
import sys
if "/app" not in sys.path:
    sys.path.insert(0, "/app")
from web_runtime.bootstrap import create_host
create_host("/app", __web_manifest_json, __web_default_track_json, __web_canvas_bridge, __web_audio_bridge, lang=__web_initial_lang)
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
    throw new Error(this._wt("missingAudioError", { name: this._trackLabel(track) }));
  }

  _populateTrackSelect() {
    this.trackSelect.innerHTML = "";
    for (const track of this.tracksCatalog) {
      const opt = document.createElement("option");
      opt.value = track.id;
      opt.textContent = this._trackLabel(track);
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

    this.btnLangEn?.addEventListener("click", () => {
      this.btnLangEn.blur();
      this._setLanguage("en");
    });
    this.btnLangZh?.addEventListener("click", () => {
      this.btnLangZh.blur();
      this._setLanguage("zh");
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
      this.statusBadge.textContent = this._wt("audioLoading");
      await this.audioBridge.unlock();
      await this._prepareTrackAudio(track);
      this.activeTrackId = track.id;
      const status = JSON.parse(this.host.select_track(JSON.stringify(track)));
      this._updateToolbar(status);
      this.trackSelect.value = track.id;
    } catch (err) {
      console.error(err);
      this.statusBadge.textContent = this._wt("audioError", { msg: err.message });
    }
  }

  async _handleUploadedFile(file) {
    try {
      this.statusBadge.textContent = this._wt("decodingFile", { name: file.name });
      await this.audioBridge.unlock();
      const buf = await file.arrayBuffer();
      const safeName = file.name.replace(/[/\\]/g, "_");
      const vPath = `/app/music/${safeName}`;
      await this.audioBridge.decodeAndRegister(vPath, buf);
      const id = `upload-${safeName}-${Date.now()}`;
      const stem = safeName.replace(/\.[^.]+$/, "");
      const track = {
        id,
        stem,
        title: `Upload: ${stem}`,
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
      this.statusBadge.textContent = this._wt("decodeFailed", { msg: err.message || err });
    }
  }

  _applyStatusAfterLayoutChange(status) {
    this.lastStatus = status;
    this._syncCanvasResolution();
    this._updateToolbar(status);
  }

  _updateToolbar(status) {
    if (status.language && status.language !== this.lang) {
      this._applyLanguageToDOM(status.language);
    }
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
    this.btnAudience.textContent = status.audience_view ? this._wt("audienceOn") : this._wt("audienceOff");

    this.playerBtns.forEach((btn, idx) => {
      btn.classList.toggle("active", status.player_count === idx + 1);
    });

    this.clapBtns.forEach((btn, idx) => {
      btn.classList.toggle("hidden", idx >= status.player_count);
    });

    if (status.paused) {
      this.btnPlay.textContent = this._wt("resumeBtn");
    } else if (status.playing) {
      this.btnPlay.textContent = this._wt("pauseBtn");
    } else {
      this.btnPlay.textContent = this._wt("playBtn");
    }

    this.btnSettings.textContent = status.settings_open
      ? this._wt("settingsCloseBtn")
      : this._wt("settingsOpenBtn");
    this.statusBadge.textContent = this._wt("statusBadge", {
      bpm: status.bpm,
      count: status.player_count,
      mode: status.stage_mode ? this._wt("stageModeTag") : this._wt("desktopModeTag"),
    });

    if (status.player_count === 1) {
      this.hintBar.textContent = this._wt("hint1P");
    } else {
      const keys = status.player_count === 2 ? "J / K" : "J / K / L";
      this.hintBar.textContent = this._wt("hintMulti", { keys });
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
