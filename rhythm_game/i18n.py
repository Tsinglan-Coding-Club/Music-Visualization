"""Bilingual English / Chinese UI localization helpers (default: English)."""

from __future__ import annotations

import re

DEFAULT_LANGUAGE = "en"
SUPPORTED_LANGUAGES = ("en", "zh")

_language = DEFAULT_LANGUAGE


def normalize_language(lang: str | None) -> str:
    if isinstance(lang, str):
        token = lang.strip().lower()
        if token in ("zh", "zh-cn", "zh_cn", "zh-hans", "cn", "chinese"):
            return "zh"
    return "en"


def get_language() -> str:
    return _language


def set_language(lang: str | None) -> str:
    global _language
    _language = normalize_language(lang)
    return _language


def toggle_language() -> str:
    return set_language("zh" if _language == "en" else "en")


def resolve_language(window=None) -> str:
    if window is not None:
        win_lang = getattr(window, "language", None)
        if win_lang:
            return normalize_language(win_lang)
    return _language


STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "title": "Rhythm Hotpot",
        "lang_toggle": "中文",
        "lang_setting_btn": "Language: EN",
        "settings": "Settings",
        "play": "Play",
        "replay": "Replay",
        "pause": "Pause",
        "resume": "Resume",
        "reset": "Reset",
        "combo": "Combo",
        "hits": "Hits",
        "misses": "Misses",
        "errors": "Errors",
        "accuracy": "Accuracy",
        "get_ready": "Get Ready",
        "clap_every_beat": "Clap every beat",
        "prep": "Prep",
        "prep_count": "Get Ready {remaining}",
        "bar_n": "Bar {bar}",
        "ready": "Ready",
        "ready_to_play": "Ready to Play",
        "waiting_clap": "Clap to Start!",
        "waiting_clap_short": "Waiting for Clap",
        "waiting_clap_join": "Clap to Join!",
        "multi_waiting_clap": "Any player: clap to start!",
        "enter_to_play": "Press Play or Enter to start music",
        "enter_to_play_short": "Press Enter to play",
        "wait_for_music": "Waiting for music",
        "clap_hint_1p": "Then clap (Space / A / J) — chart appears after your first clap",
        "clap_hint_1p_playing": "Press Space / A / J — chart appears after your first clap",
        "clap_hint_stage_playing": "Clap or press Space / A / J · Chart appears after your first clap",
        "clap_hint_audience": "Chart appears after your first clap",
        "clap_hint_multi": "The beat chart & ingredients appear after the first clap.",
        "clap_hint_multi_audience": "Any player claps to start · Chart appears after the first clap",
        "waiting_strip_hint": "Chart & ingredients appear after the first clap",
        "lane_hint": "Clap when notes & ingredients hit the gold line",
        "rest_hint": "Rest · Don't clap",
        "keys_1p": "Space / A / J  Clap",
        "keys_stage_1p": "A / Space  Clap",
        "keys_multi": "{keys}  Clap · Space/A = A",
        "keys_multi_card": "Keys: {keys}  (Space or A = Player A)",
        "player_clap_badge": "[{key}] Clap",
        "tab_audience": "Tab: Audience View",
        "out": "Out",
        "done": "Done",
        "complete": "Complete",
        "try_again": "Try Again",
        "round_over": "Round Over",
        "paused": "Paused",
        "pause_hint": "Press P or click Resume",
        "clap_next_round": "Clap for next round",
        "any_player_next_round": "Any player claps for next round",
        "backspace_replay": "Press Backspace to replay",
        "phase_prep": "Prep",
        "phase_ready": "Ready",
        "phase_lead_in": "Get Ready",
        "phase_complete": "Complete",
        "phase_ended": "Ended",
        "output_latency": "Output {ms} ms",
        "wired_hint": " · Wired recommended",
        "desktop_hme": "Hit {hits} · Miss {misses} · Err {mistakes}",
        "finish_detail_ok": "Hits {hits} · Misses {misses} · Errors {mistakes}",
        "finish_detail_fail": "Round Over · Hits {hits} · Errors {mistakes}",
        "finish_accuracy": " · Accuracy {acc}",
        # Joy-Con / Input status
        "input_keyboard": "Keyboard",
        "input_joycon_connected": "Joy-Con Connected",
        "input_joycon_connected_tags": "Joy-Con Connected ({tags})",
        "input_joycon_waiting": "Waiting for Joy-Con",
        "input_joycon_starting": "Connecting Joy-Con",
        "input_joycon_error": "Joy-Con Error",
        "input_joycon_stopped": "Joy-Con Stopped",
        "input_joycon_unknown": "Joy-Con Unknown",
        # Settings page
        "settings_title": "Settings",
        "cancel_return": "Cancel",
        "save_return": "Save & Return",
        "tab_music": "Music & Rhythm",
        "tab_game": "Game Rules",
        "tab_calibration": "Calibration",
        "tab_audio": "Audio & Input",
        "music_file": "Music File",
        "music_path_placeholder": "Enter file path",
        "choose_music": "Choose Music",
        "music_hint": "Lists audio files in music/, or enter a full path. Playback runs at native tempo; BPM drives beats & judgment.",
        "rhythm_help": "16 = 16th note, 8. = dotted 8th; r4/r8/r16 = rests (0 = r4); | separates bars.",
        "rhythm_rest_help": "Don't clap on rests (green = good, red = mistake); each bar must sum to full beats.",
        "rhythm_help_multi": "16 = 16th, 8. = dotted 8th; r4/r8/r16 = rests (0 = r4); | separates bars; each player must fill full bars.",
        "preset_3_4": "3/4 Preset",
        "preset_4_4": "4/4 Preset",
        "preset_hotpot_3p": "3P Hotpot",
        "pattern_cycle": "Multiple bars loop in order; set Game Bars & Players in Game Rules.",
        "pattern_cycle_multi": "A/B/C loop their own bars independently; separate bars with |, r4/r8 = rests.",
        "player_a_pattern": "Player A Rhythm Pattern",
        "hotpot_defaults_loaded": "Loaded 3-player Rhythm Hotpot default patterns. Save to apply.",
        "preset_loaded": "Loaded rhythm preset. Edit freely and Save to apply.",
        "music_selected": "Track selected. Check or calibrate its BPM and First Beat.",
        "game_players_help": "Supports 1–3 players. Set per-player rhythm patterns in Music & Rhythm when >= 2 players.",
        "game_errors_help": "Accumulating this many mistaken quarter beats ends the player's run (max 1 per beat; 0 = unlimited).",
        "game_errors_dedupe": "In multiplayer, one player going out does not stop others or music; round settles when all finish.",
        "game_start_help": "Any player claps to start -> finish current bar -> 1 full prep bar with beat lights -> all start together.",
        "game_last_beat_help": "Clapping on the last beat of a bar attributes to the next bar (beat 3 in 3/4, beat 4 in 4/4).",
        "game_bars_auto": "Game Bars = 0: automatically fills all remaining full bars in the track.",
        "game_retry_help": "Music continues after all players finish; any player can clap again to start a new round.",
        "audio_help": "Input Offset: positive subtracts latency from clap time. Judge Window: +/- tolerance. Buffer 0 = Auto.",
        "audio_keys_help": "Keyboard fallback: Space / A / J for 1P; J / K / L for Players A / B / C (Space / A = Player A).",
        "latency_ok": "Current output latency {ms:.1f} ms · Low latency",
        "latency_high": "Current output latency {ms:.1f} ms · Bluetooth is often high; wired speakers/headphones recommended",
        "settings_input_starting": "Clap socket listener starting",
        "settings_input_waiting": "Waiting for Joy-Con script connection",
        "settings_input_connected": "Joy-Con script connected",
        "settings_input_error": "Clap input listener failed",
        "settings_input_stopped": "Clap input listener stopped",
        "settings_input_unconnected": "Clap input disconnected",
        "settings_input_disabled": "External clap input disabled ([input] enabled=false in config.toml)",
        "restart_input": "Restart Input",
        "cal_tempo": "Tempo Calibration",
        "cal_phase": "Phase Calibration",
        "cal_summary": "Target {bpm} BPM · First Beat {start} s · Offset {offset} ms",
        "cal_inst_tempo": "Listen and clap evenly on every quarter beat (min 8 beats; auto-finishes at 16 steady beats).",
        "cal_inst_phase": "Set rough BPM & First Beat first, then listen and clap each beat (min 8 beats).",
        "cal_space_hint": " Space or A works as fallback.",
        "cal_cav_tempo": "Double-check half/double tempo; missed or extra claps and human drift affect the estimate.",
        "cal_cav_phase": "Fine-tunes within +/- half beat; fix whole-beat/bar shifts by adjusting First Beat manually first.",
        "cal_start": "Start Sampling",
        "cal_restart": "Restart",
        "cal_finish": "Finish",
        "cal_apply": "Apply Result",
        "cal_heading_sampling": "Sampling...",
        "cal_heading_result": "Calibration Result",
        "cal_count": "Collected {count} taps · Valid {used} · Excluded {rejected}",
        "cal_bpm": "Measured Tempo {bpm} BPM",
        "cal_bpm_diff": " · Diff vs target {diff:+.2f}",
        "cal_phase_result": "Suggested Beat Offset {offset:+.2f} ms · First Beat {first:.3f} s",
        "cal_waiting": "Waiting to sample",
        "cal_check_result": "Review the result, then Apply Result and Save.",
        "cal_bpm_applied": "Applied measured BPM. You can now switch to Phase Calibration, then Save.",
        "cal_phase_applied": "Applied First Beat offset. Save & Return to take effect.",
        "chooser_title": "Choose Music",
        "chooser_close": "Close",
        "chooser_empty": "No audio files found in music/. Add files and reopen, or type a path directly.",
        "prev_page": "Prev",
        "next_page": "Next",
        "copied": "Copied",
        "cut": "Cut",
        "err_field_incomplete": "{field} is incomplete",
        "err_finite_number": "Please enter a finite number",
        "err_integer_required": "{field} must be an integer",
        "err_player_count_range": "Players must be between 1 and 3",
    },
    "zh": {
        "title": "节奏火锅",
        "lang_toggle": "EN",
        "lang_setting_btn": "语言：中文",
        "settings": "设置",
        "play": "播放",
        "replay": "重播",
        "pause": "暂停",
        "resume": "继续",
        "reset": "重置",
        "combo": "连击",
        "hits": "命中",
        "misses": "漏拍",
        "errors": "错误",
        "accuracy": "正确率",
        "get_ready": "预备倒数",
        "clap_every_beat": "每一拍都拍手",
        "prep": "预备",
        "prep_count": "预备倒数 {remaining}",
        "bar_n": "第 {bar} 小节",
        "ready": "准备就绪",
        "ready_to_play": "准备就绪",
        "waiting_clap": "拍一下手，开始！",
        "waiting_clap_short": "等待拍手",
        "waiting_clap_join": "拍一下手，加入！",
        "multi_waiting_clap": "任一玩家拍手，全员开始！",
        "enter_to_play": "点击「播放」或按 Enter 开始音乐",
        "enter_to_play_short": "按 Enter 播放音乐",
        "wait_for_music": "等待音乐开始",
        "clap_hint_1p": "音乐响起后拍手（空格 / A / J）· 首次拍手后显示谱面",
        "clap_hint_1p_playing": "按 空格 / A / J 拍手 · 首次拍手后显示谱面",
        "clap_hint_stage_playing": "拍手或按 空格 / A / J · 首次拍手后显示节奏谱面",
        "clap_hint_audience": "首次拍手后显示节奏谱面",
        "clap_hint_multi": "首次拍手后开始显示节拍谱面与食材，经预备小节后正式开始。",
        "clap_hint_multi_audience": "任一玩家拍手开始 · 首次拍手后显示节奏谱面",
        "waiting_strip_hint": "首次拍手后显示节拍谱面与食材",
        "lane_hint": "音符和食材到金线时拍手",
        "rest_hint": "休止符 · 不拍",
        "keys_1p": "空格 / A / J　拍手",
        "keys_stage_1p": "A / 空格　拍手",
        "keys_multi": "{keys}　拍手 · 空格/A=A",
        "keys_multi_card": "按键：{keys}（空格或 A = 玩家 A）",
        "player_clap_badge": "[{key}] 拍手",
        "tab_audience": "Tab 切换观众视图",
        "out": "已出局",
        "done": "完成",
        "complete": "完成",
        "try_again": "再来一次",
        "round_over": "本轮结束",
        "paused": "已暂停",
        "pause_hint": "按 P 或点「继续」",
        "clap_next_round": "拍手开始下一轮",
        "any_player_next_round": "任一玩家拍手开始下一轮",
        "backspace_replay": "按 Backspace 重新播放",
        "phase_prep": "预备",
        "phase_ready": "准备",
        "phase_lead_in": "准备进入",
        "phase_complete": "本轮完成",
        "phase_ended": "结束",
        "output_latency": "输出 {ms} ms",
        "wired_hint": " · 建议有线",
        "desktop_hme": "命中 {hits} · 漏 {misses} · 错 {mistakes}",
        "finish_detail_ok": "命中 {hits} · 漏拍 {misses} · 错误 {mistakes}",
        "finish_detail_fail": "本轮结束 · 命中 {hits} · 错误 {mistakes}",
        "finish_accuracy": " · 准确率 {acc}",
        "input_keyboard": "键盘输入",
        "input_joycon_connected": "Joy-Con 已连接",
        "input_joycon_connected_tags": "Joy-Con 已连接（{tags}）",
        "input_joycon_waiting": "等待 Joy-Con",
        "input_joycon_starting": "Joy-Con 连接中",
        "input_joycon_error": "Joy-Con 异常",
        "input_joycon_stopped": "Joy-Con 已停止",
        "input_joycon_unknown": "Joy-Con 状态未知",
        "settings_title": "设置",
        "cancel_return": "取消并返回",
        "save_return": "保存并返回",
        "tab_music": "音乐与节奏",
        "tab_game": "游戏规则",
        "tab_calibration": "校准",
        "tab_audio": "声音与输入",
        "music_file": "音乐文件",
        "music_path_placeholder": "输入文件路径",
        "choose_music": "选择音乐",
        "music_hint": "列表读取 music/ 目录；也可直接输入完整路径。音乐按原速播放，BPM 用于拍点与判定。",
        "rhythm_help": "16 十六分，8. 附点八分；r4/r8/r16 为四分/八分/十六分休止（0=r4）；| 分小节。",
        "rhythm_rest_help": "休止拍内不要敲：空过绿勾，敲了红叉；每小节总时值须填满。",
        "rhythm_help_multi": "16 十六分，8. 附点八分；r4/r8/r16 为休止（0=r4）；| 分小节，各玩家须填满相同拍数。",
        "preset_3_4": "三拍示例",
        "preset_4_4": "四拍示例",
        "preset_hotpot_3p": "火锅三人默认",
        "pattern_cycle": "多个谱面小节循环使用；正式游戏长度与玩家人数在“游戏规则”设置。",
        "pattern_cycle_multi": "A/B/C 各自循环使用小节谱面；| 分小节，r4/r8 为休止，须填满相同拍数。",
        "player_a_pattern": "玩家 A 节奏时值",
        "hotpot_defaults_loaded": "已填入《节奏火锅》三人默认谱面，保存后生效。",
        "preset_loaded": "已填入节奏示例，可继续修改；保存后生效。",
        "music_selected": "已选择曲目；请检查或校准它的 BPM 和初始拍位置。",
        "game_players_help": "玩家人数支持 1～3 人；多人模式下可在“音乐与节奏”为每位玩家分别设置节奏时值。",
        "game_errors_help": "出错的四分拍累计到上限即出局；同一拍内最多计 1 次错误，0 表示不设上限。",
        "game_errors_dedupe": "多人游玩时单人出局不影响其他玩家继续和音乐播放；全部结束才结算本轮。",
        "game_start_help": "任一玩家拍手启动 → 等归属小节结束 → 一个完整小节逐拍预备、倒计时 → 全员同步开始",
        "game_last_beat_help": "最后一拍的启动归入下一小节；三拍子的第 3 拍、四拍子的第 4 拍同样处理。",
        "game_bars_auto": "正式游戏长度填 0：自动用满剩余音乐中的完整小节。",
        "game_retry_help": "全部玩家完成或出局后音乐继续；任一玩家再次拍手可重新开始。",
        "audio_help": "输入补偿：正值从拍掌时间扣除；判定容差：目标前后的允许误差；缓冲 0 表示自动。",
        "audio_keys_help": "键盘备用：单人使用空格／A／J，多人使用 J / K / L（分别对应玩家 A / B / C，空格/A=A）。",
        "latency_ok": "当前输出延迟 {ms:.1f} ms · 低延迟",
        "latency_high": "当前输出延迟 {ms:.1f} ms · 蓝牙通常较大，建议改用内置扬声器或有线耳机",
        "settings_input_starting": "拍掌输入启动中",
        "settings_input_waiting": "等待 Joy-Con 脚本连接",
        "settings_input_connected": "Joy-Con 脚本已连接",
        "settings_input_error": "拍掌输入监听失败",
        "settings_input_stopped": "拍掌输入已关闭",
        "settings_input_unconnected": "拍掌输入未连接",
        "settings_input_disabled": "外部拍掌输入已关闭（config.toml 的 [input] enabled=false）",
        "restart_input": "重启监听",
        "cal_tempo": "速度校准",
        "cal_phase": "初始拍校准",
        "cal_summary": "设定 {bpm} BPM · 初始拍 {start} 秒 · 微调 {offset} ms",
        "cal_inst_tempo": "听音乐，连续按每个四分音符拍手；至少 8 拍，稳定 16 拍自动结束。",
        "cal_inst_phase": "先确定 BPM 和大致初始拍位置，再听音乐逐拍拍手；至少 8 拍。",
        "cal_space_hint": " 空格 / A 可备用。",
        "cal_cav_tempo": "请自行核对半速／倍速；漏拍、多拍和个人跟拍偏差会影响结果。",
        "cal_cav_phase": "此项微调当前起点附近 ±半拍；整拍／整小节偏差需先手动改初始拍位置。",
        "cal_start": "开始采样",
        "cal_restart": "重新采样",
        "cal_finish": "完成",
        "cal_apply": "采用结果",
        "cal_heading_sampling": "采样中",
        "cal_heading_result": "采样结果",
        "cal_count": "采集 {count} 拍 · 有效 {used} · 排除 {rejected}",
        "cal_bpm": "跟拍速度 {bpm} BPM",
        "cal_bpm_diff": " · 与设定差 {diff:+.2f}",
        "cal_phase_result": "建议微调 {offset:+.2f} ms · 首拍 {first:.3f} 秒",
        "cal_waiting": "等待采样",
        "cal_check_result": "请核对结果，再采用并保存。",
        "cal_bpm_applied": "已采用 BPM；接下来可切换到初始拍校准。保存后生效。",
        "cal_phase_applied": "已采用初始拍校准结果，保存后生效。",
        "chooser_title": "选择音乐",
        "chooser_close": "关闭",
        "chooser_empty": "music/ 内没有可选音频。放入文件后重开列表，或直接输入音乐路径。",
        "prev_page": "上一页",
        "next_page": "下一页",
        "copied": "已复制",
        "cut": "已剪切",
        "err_field_incomplete": "{field}尚未填写完整",
        "err_finite_number": "请输入有限数字",
        "err_integer_required": "{field}必须为整数",
        "err_player_count_range": "玩家人数必须为 1～3",
    },
}

_STAGE_LABELS_MAP = {
    "en": {
        "PERFECT!": "PERFECT!",
        "HIT!": "HIT!",
        "MISS": "MISS",
        "EARLY": "EARLY",
        "LATE": "LATE",
        "DUPLICATE": "EXTRA",
        "PREP HIT!": "PREP ✓",
        "PREP": "PREP",
        "PREP AGAIN": "EXTRA",
        "LET'S COOK!": "LET'S COOK!",
        "READY": "READY",
        "SUCCESS!": "COMPLETE",
        "FAILED": "TRY AGAIN",
        "PAUSED": "PAUSED",
        "READY TO COOK": "READY",
        "FINISHED": "FINISHED",
        "STOPPED": "STOPPED",
        "GO!": "GO!",
    },
    "zh": {
        "PERFECT!": "完美",
        "HIT!": "命中",
        "MISS": "漏拍",
        "EARLY": "早了",
        "LATE": "晚了",
        "DUPLICATE": "多拍了",
        "PREP HIT!": "预备 ✓",
        "PREP": "预备",
        "PREP AGAIN": "多拍了",
        "LET'S COOK!": "开锅！",
        "READY": "准备",
        "SUCCESS!": "完成",
        "FAILED": "再来一次",
        "PAUSED": "已暂停",
        "READY TO COOK": "准备就绪",
        "FINISHED": "播放结束",
        "STOPPED": "已停止",
        "GO!": "开始！",
    },
}

_FIELD_META = {
    "en": {
        "bpm": ("Tempo", "BPM"),
        "beats_per_bar": ("Beats / Bar", "qtr"),
        "note_values": ("Rhythm Pattern", "denom"),
        "patterns_2": ("Player B Pattern", "denom"),
        "patterns_3": ("Player C Pattern", "denom"),
        "beat_start_seconds": ("First Beat", "sec"),
        "beat_offset_ms": ("Beat Offset", "ms"),
        "player_count": ("Players", "ppl"),
        "game_bars": ("Game Bars", "bars"),
        "max_mistakes": ("Max Mistakes", "err"),
        "input_offset_ms": ("Input Offset", "ms"),
        "window_ms": ("Judge Window", "ms"),
        "blocksize": ("Audio Buffer", "frames"),
        "music_volume": ("Music Volume", "%"),
        "clap_volume": ("Clap Volume", "%"),
    },
    "zh": {
        "bpm": ("速度", "BPM"),
        "beats_per_bar": ("每小节拍数", "四分拍"),
        "note_values": ("节奏时值", "分母"),
        "patterns_2": ("玩家 B 节奏时值", "分母"),
        "patterns_3": ("玩家 C 节奏时值", "分母"),
        "beat_start_seconds": ("初始拍位置", "秒"),
        "beat_offset_ms": ("拍点微调", "ms"),
        "player_count": ("玩家人数", "人"),
        "game_bars": ("正式游戏长度", "小节"),
        "max_mistakes": ("输掉所需错误拍数", "拍"),
        "input_offset_ms": ("输入补偿", "ms"),
        "window_ms": ("判定容差", "ms"),
        "blocksize": ("音频缓冲", "帧"),
        "music_volume": ("音乐音量", "%"),
        "clap_volume": ("拍手音量", "%"),
    },
}

_TRACK_TITLE_PAIRS = {
    "《节奏火锅》": ("Rhythm Hotpot", "《节奏火锅》"),
    "Rhythm Hotpot": ("Rhythm Hotpot", "《节奏火锅》"),
    "《节奏火锅》游戏2": ("Rhythm Hotpot (Game 2)", "《节奏火锅》游戏2"),
    "Rhythm Hotpot (Game 2)": ("Rhythm Hotpot (Game 2)", "《节奏火锅》游戏2"),
    "《节奏火锅》游戏3": ("Rhythm Hotpot (Game 3)", "《节奏火锅》游戏3"),
    "Rhythm Hotpot (Game 3)": ("Rhythm Hotpot (Game 3)", "《节奏火锅》游戏3"),
    "演示节拍（140 BPM 合成）": ("Demo Beat (140 BPM Synth)", "演示节拍（140 BPM 合成）"),
    "Demo Beat (140 BPM Synth)": ("Demo Beat (140 BPM Synth)", "演示节拍（140 BPM 合成）"),
}

_OPERATOR_ERRORS_EN = {
    "配置未加载": "Config Not Loaded",
    "设置未应用": "Settings Not Applied",
    "设置未保存": "Settings Not Saved",
    "音频设备无法停止": "Audio Stop Failed",
    "音频设备无法打开": "Audio Open Failed",
    "音频输出已中断": "Audio Output Interrupted",
}

_OPERATOR_DETAILS_EN = {
    "检查输出设备后按 F5 重新连接": "Check your audio device and press F5 to reconnect",
}

_CALIBRATION_MESSAGES_EN = {
    "请听音乐，每个四分音符拍掌一次，至少采集 8 拍": "Listen and clap once per quarter beat (min 8 beats)",
    "拍掌间隔超出 1–600 BPM 范围，请重新采样": "Clap intervals outside 1–600 BPM; please restart",
    "跟拍速度不够稳定，请继续采样或重新校准": "Tempo is not steady enough; keep tapping or restart",
    "跟拍不够稳定，请继续采样或重新校准": "Timing is not steady enough; keep tapping or restart",
    "请试听确认四分音符速度；持续漏拍或多拍可能导致半速或倍速": "Verify BPM by ear; skipped/extra claps can yield half or double tempo",
    "请听音乐，每一拍按一次空格": "Listen and tap Space or A on each beat",
    "拍点相位分散，请参考平均跟拍 BPM 检查设定速度": "Phase scattered; compare measured BPM against your target BPM",
    "接近半拍边界，请先手动粗调拍点偏移再校准": "Near half-beat boundary; manually adjust Beat Offset or First Beat first",
    "结果可预览；加入左侧设置后保存应用": "Ready to apply; click Apply Result then Save",
}


def t(key: str, /, *, lang: str | None = None, **kwargs) -> str:
    resolved = normalize_language(lang) if lang is not None else _language
    template = STRINGS[resolved].get(key) or STRINGS["en"].get(key) or key
    return template.format(**kwargs) if kwargs else template


def stage_label(label: str, *, lang: str | None = None, failed_as_out: bool = False) -> str:
    resolved = normalize_language(lang) if lang is not None else _language
    if failed_as_out and label == "FAILED":
        return t("out", lang=resolved)
    return _STAGE_LABELS_MAP[resolved].get(label, label)


def stage_detail(detail: str, *, lang: str | None = None) -> str:
    resolved = normalize_language(lang) if lang is not None else _language
    if detail in ("ON BEAT", "正拍"):
        return "On Beat" if resolved == "en" else "正拍"
    if detail in ("MISSED · DROPPED", "MISSED"):
        return ""
    if detail == "拍掌声已触发":
        return "Clap triggered" if resolved == "en" else "拍掌声已触发"
    return detail


def player_display_name(name: str, index: int = 0, *, lang: str | None = None) -> str:
    resolved = normalize_language(lang) if lang is not None else _language
    letter = chr(ord("A") + index) if 0 <= index < 26 else str(index + 1)
    if name in (f"玩家 {letter}", f"Player {letter}"):
        return f"Player {letter}" if resolved == "en" else f"玩家 {letter}"
    return name


def player_short_tag(index: int, *, lang: str | None = None) -> str:
    resolved = normalize_language(lang) if lang is not None else _language
    letter = chr(ord("A") + index) if 0 <= index < 26 else str(index + 1)
    return f"Player {letter}" if resolved == "en" else f"玩家 {letter}"


def track_display_title(raw_title: str, *, lang: str | None = None) -> str:
    resolved = normalize_language(lang) if lang is not None else _language
    pair = _TRACK_TITLE_PAIRS.get(raw_title)
    if pair is not None:
        return pair[0] if resolved == "en" else pair[1]
    if raw_title.startswith("上传："):
        stem = raw_title[len("上传："):]
        return f"Upload: {stem}" if resolved == "en" else raw_title
    if raw_title.startswith("Upload: "):
        stem = raw_title[len("Upload: "):]
        return raw_title if resolved == "en" else f"上传：{stem}"
    return raw_title


def translate_operator_error(title: str, detail: str, *, lang: str | None = None) -> tuple[str, str]:
    resolved = normalize_language(lang) if lang is not None else _language
    if resolved == "zh":
        return title, detail
    return (
        _OPERATOR_ERRORS_EN.get(title, title),
        _OPERATOR_DETAILS_EN.get(detail, detail),
    )


def translate_start_rejection(code: str | None, fallback_detail: str = "", *, lang: str | None = None) -> str:
    resolved = normalize_language(lang) if lang is not None else _language
    if resolved == "zh":
        if code == "before_chart":
            return "音乐拍点开始后可拍手启动"
        if code == "insufficient_music":
            return "剩余音乐不足以容纳预备和正式游戏，请重播或减少游戏小节数"
        return fallback_detail or "拍手即可启动"
    if code == "before_chart":
        return "Wait for the beat to begin, then clap"
    if code == "insufficient_music":
        return "Not enough music left — replay or reduce game bars"
    return fallback_detail or "Clap to start"


def translate_calibration_message(message: str, *, lang: str | None = None) -> str:
    resolved = normalize_language(lang) if lang is not None else _language
    if resolved == "zh":
        return message
    if message in _CALIBRATION_MESSAGES_EN:
        return _CALIBRATION_MESSAGES_EN[message]
    match = re.match(r"^还需稳定拍掌：有效 (\d+) / (\d+)$", message)
    if match:
        return f"Need more steady claps: {match.group(1)} / {match.group(2)} valid"
    return message


def field_meta(name: str, *, lang: str | None = None) -> tuple[str, str]:
    resolved = normalize_language(lang) if lang is not None else _language
    return _FIELD_META[resolved].get(name, (name, ""))


def joycon_status(source, *, lang: str | None = None, show_players: bool = False) -> tuple[str, str]:
    resolved = normalize_language(lang) if lang is not None else _language
    if source is None:
        return t("input_keyboard", lang=resolved), "MUTED"
    connected = getattr(source, "connected_players", ())
    if show_players and source.status == "connected" and connected:
        tags = "·".join(chr(ord("A") + p) for p in connected if 0 <= p < 3)
        return t("input_joycon_connected_tags", lang=resolved, tags=tags), "JADE"
    mapping = {
        "connected": ("input_joycon_connected", "JADE"),
        "waiting": ("input_joycon_waiting", "GOLD"),
        "starting": ("input_joycon_starting", "GOLD"),
        "error": ("input_joycon_error", "CORAL"),
        "stopped": ("input_joycon_stopped", "MUTED"),
    }
    key, token = mapping.get(source.status, ("input_joycon_unknown", "MUTED"))
    return t(key, lang=resolved), token
