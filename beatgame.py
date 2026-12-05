"""《主音归来》节奏互动demo 入口。Python 3.11+。"""

import argparse
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description="音乐选择、Joy-Con／键盘拍掌与多小节节奏互动")
    parser.add_argument("--config", type=Path, default=Path(__file__).resolve().with_name("config.toml"))
    parser.add_argument("--list-devices", action="store_true", help="列出音频设备与低延迟后退出")
    parser.add_argument("--audio-device", help="覆盖 config 的 [audio] device；填设备名或编号")
    parser.add_argument("--check", action="store_true", help="验证配置、解码音乐与生成目标，不播放声音")
    parser.add_argument("--demo-seconds", type=float, help="运行指定秒数的自动软件输入验证，然后退出")
    parser.add_argument("--screenshot", type=Path, help="自动验证结束时保存画面，配合 --demo-seconds")
    parser.add_argument("--stage", action="store_true", help="启用 32:10 舞台，默认预压缩供投屏设备拉满")
    parser.add_argument("--stage-output", choices=("projector", "native"),
                        help="projector 按投屏信号预压缩（默认），native 等比预览或直连显示")
    parser.add_argument("--audience", action="store_true",
                        help="舞台以观众视图启动：隐藏按钮、按键提示与毫秒误差；运行中按 Tab 切换")
    parser.add_argument("--players", type=int, choices=(1, 2, 3),
                        help="覆盖同时游玩的玩家人数（1～3）")
    parser.add_argument("--fullscreen", action="store_true", help="在输出屏当前原生尺寸下无边框全屏")
    parser.add_argument("--screen", type=int, help="全屏输出屏编号，从 0 开始；默认使用系统默认屏")
    parser.add_argument("--lang", choices=("en", "zh"), default="en",
                        help="UI language (en/zh), default en")
    args = parser.parse_args()
    if args.stage_output is not None and not args.stage:
        parser.error("--stage-output 需要配合 --stage")
    if args.audience and not args.stage:
        parser.error("--audience 需要配合 --stage")
    if args.screen is not None and (args.screen < 0 or not args.fullscreen):
        parser.error("--screen 必须为非负整数，且需要配合 --fullscreen")
    if args.demo_seconds is not None and not 0 < args.demo_seconds <= 600:
        parser.error("--demo-seconds 必须在 0～600 秒之间")
    if args.screenshot and args.demo_seconds is None:
        parser.error("--screenshot 需要配合 --demo-seconds")
    try:
        if args.list_devices:
            import sounddevice
            devices = sounddevice.query_devices()
            default_output = sounddevice.default.device[1]
            print("可用输出设备（低延迟越小越好；蓝牙耳机通常 >100ms）：")
            for index, device in enumerate(devices):
                if device["max_output_channels"] <= 0:
                    continue
                mark = "  ← 默认输出" if index == default_output else ""
                print(f"  [{index}] {device['name']}{mark}")
                print(f"       低延迟 {device['default_low_output_latency'] * 1000:.1f} ms"
                      f" · 高延迟 {device['default_high_output_latency'] * 1000:.1f} ms"
                      f" · 默认采样率 {device['default_samplerate']:.0f} Hz")
            print("\n在 config.toml 的 [audio] 把 device 填成设备名或编号；"
                  "拍手声明显滞后时优先换内置扬声器或有线耳机。")
            return 0
        from dataclasses import replace
        from rhythm_game.configuration import load_config
        from rhythm_game.audio import AudioEngine
        from rhythm_game.app import RhythmApp, make_chart, make_player_charts
        if args.check:
            config = load_config(args.config)
            if args.players is not None and args.players != config.player_count:
                names = tuple(config.name_for_player(i) for i in range(args.players))
                patterns = tuple(config.patterns_for_player(i) for i in range(args.players))
                config = replace(config, player_count=args.players, player_names=names,
                                 player_patterns=patterns)
            engine = AudioEngine(config)
            charts = make_player_charts(config, engine.duration)
            chart = charts[0] if charts else make_chart(config, engine.duration)
            print(f"音乐：{config.music_path.name}，{engine.duration:.3f}s，{engine.sample_rate}Hz")
            print(f"速度：四分音符 = {config.bpm:g}；首拍：{chart.start:.3f}s；目标数：{len(chart.targets)}")
            game_bars = ("自动（用满剩余完整小节）" if config.game_bars == 0
                         else f"{config.game_bars} 小节")
            print(f"拍号：{config.beats_per_bar}/4；循环谱面：{len(config.patterns)} 小节；"
                  f"正式游戏：{game_bars}；错误上限：{config.max_mistakes or '不限'}；玩家：{config.player_count} 人")
            if config.player_count > 1:
                for index, player_chart in enumerate(charts):
                    print(f"  {config.name_for_player(index)}：{len(player_chart.patterns)} 小节循环，"
                          f"目标数 {len(player_chart.targets)}")
            print("配置与音乐检查通过；尚未打开音频设备。")
            return 0
        app = RhythmApp(args.config, enable_input=args.demo_seconds is None,
                        audio_device=args.audio_device, player_count=args.players)
        try:
            from rhythm_game.i18n import set_language
            from rhythm_game.window import RhythmWindow
            set_language(args.lang)
            window = RhythmWindow(app, stage=args.stage, stage_output=args.stage_output,
                                  fullscreen=args.fullscreen, screen=args.screen,
                                  audience=args.audience)
            result = window.run(args.demo_seconds, args.screenshot)
        finally:
            app.close()
        print(f"本轮命中 {result['hits']}，漏拍 {result['misses']}，错误 {result['mistakes']}，"
              f"{'失败' if result['failed'] else '未失败'}，音频欠载 {result['underruns']}")
        for item in result.get("players", ()):
            acc = f"{item['accuracy']:.0%}" if item["accuracy"] is not None else "—"
            state = "已出局" if item["failed"] else "未出局"
            print(f"  {item['name']}：命中 {item['hits']}，漏拍 {item['misses']}，"
                  f"错误 {item['mistakes']}，正确率 {acc}（{state}）")
        estimate = app.engine.latency_summary()
        if estimate["count"]:
            print(f"软件排程至计划 DAC 输出估计：P50 {estimate['p50_ms']:.1f}ms，"
                  f"P95 {estimate['p95_ms']:.1f}ms，最大 {estimate['max_ms']:.1f}ms；非声学实测")
        print(f"软件输入记录：{result['log']}")
        return 0
    except ImportError as exc:
        print(f"缺少运行依赖：{exc}。请先运行 python -m pip install -r requirements.txt", file=sys.stderr)
    except Exception as exc:
        print(f"启动／运行失败：{exc}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
