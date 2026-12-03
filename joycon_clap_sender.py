#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Joy-Con A 键 → 游戏拍掌信号发送器（支持单脚本多手柄或指定玩家分身运行）。

它只做三件事：
    1. 用 pygame 读取 1～3 只 Joy-Con 的按键（默认 A 键 get_button(1)）；
    2. 用按下沿检测保证“按一次只发一次、长按不重复”；
    3. 通过本地 Unix socket 把带时间戳和 player 编号的 JSON 行发给游戏。

游戏侧见 rhythm_game/clap_socket.py。发送器和游戏必须同机运行，
因为 host_time 使用两个进程共享的 perf_counter 时钟。

用法：
    .venv/bin/python joycon_clap_sender.py                     # 自动监听最多 3 只手柄 → 玩家 A/B/C
    .venv/bin/python joycon_clap_sender.py --list              # 列出已连接手柄
    .venv/bin/python joycon_clap_sender.py --devices 0,1,2     # 指定多只手柄顺序对应玩家 A/B/C
    .venv/bin/python joycon_clap_sender.py --device 0 --player 2
    .venv/bin/python joycon_clap_sender.py --button 1
    .venv/bin/python joycon_clap_sender.py --socket /tmp/joycon-clap.sock

先配对 Joy-Con（系统设置 → 蓝牙，按住 SYNC 3 秒），再运行本脚本。
游戏没启动时脚本会每秒重试连接；游戏启动后自动接上。
"""

import argparse
import json
from pathlib import Path
import socket
import sys
import time

PROJECT_ROOT = Path(__file__).resolve().parent
DEFAULT_SOCKET = PROJECT_ROOT / "tmp" / "joycon-clap.sock"
DEFAULT_BUTTON = 1          # SDL 对 Switch 手柄的映射：0=B, 1=A
DEFAULT_RELEASE_MS = 40.0
DEFAULT_MAX_PLAYERS = 3
POLL_SECONDS = 0.002        # 500Hz；实际发现延迟仍受手柄 HID 报告率限制

# 复用上一个实验里的状态机，保证“按住只算一次”的规则只有一份实现。
sys.path.insert(0, str(Path(__file__).resolve().parent))
from experiments.joycon_press_edge import PressEdgeDetector  # noqa: E402


def resolve_socket(value):
    path = Path(value).expanduser() if value else DEFAULT_SOCKET
    return path if path.is_absolute() else (PROJECT_ROOT / path)


def connect(path):
    connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    connection.settimeout(1.0)
    try:
        connection.connect(str(path))
    except OSError:
        connection.close()
        raise
    return connection


def send(connection, message):
    payload = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    connection.sendall(payload + b"\n")


def hello(device, button, player=0, players=None):
    payload = {"v": 1, "type": "hello", "host_time": time.perf_counter(),
               "source": "joycon", "device": device, "button": button, "player": player}
    if players is not None:
        payload["players"] = players
    return payload


def clap(host_time, button, player=0):
    return {"v": 1, "type": "clap", "host_time": host_time,
            "source": "joycon", "button": button, "player": player}


def resolve_bindings(device_count, *, device=None, devices=None, player=None,
                     max_players=DEFAULT_MAX_PLAYERS, button=DEFAULT_BUTTON, buttons=None):
    """解析手柄与玩家槽位的绑定关系，返回 [(player_idx, device_idx, button_idx), ...]。"""
    if device_count <= 0:
        raise ValueError("没有检测到手柄")
    if not 1 <= max_players <= 3:
        raise ValueError("max_players 必须在 1～3 之间")
    if player is not None and not 1 <= player <= 3:
        raise ValueError("player 必须在 1～3 之间")
    if device is not None and devices is not None:
        raise ValueError("--device 和 --devices 不能同时使用")

    if devices is not None:
        raw_devices = [item.strip() for item in str(devices).split(",") if item.strip()]
        if not raw_devices:
            raise ValueError("--devices 不能为空")
        device_indices = []
        for item in raw_devices:
            idx = int(item)
            if not 0 <= idx < device_count:
                raise ValueError(f"设备编号 {idx} 超出范围（0～{device_count - 1}）")
            if idx in device_indices:
                raise ValueError(f"设备编号 {idx} 重复")
            device_indices.append(idx)
        if len(device_indices) > max_players:
            raise ValueError(f"最多绑定 {max_players} 只手柄")
        if player is not None and len(device_indices) > 1:
            raise ValueError("多只手柄时不能同时指定单个 --player")
        player_indices = [player - 1] if player is not None else list(range(len(device_indices)))
    elif device is not None:
        if not 0 <= device < device_count:
            raise ValueError(f"设备编号 {device} 超出范围（0～{device_count - 1}）")
        device_indices = [device]
        player_indices = [(player - 1) if player is not None else 0]
    else:
        if player is not None:
            device_indices = [0]
            player_indices = [player - 1]
        else:
            count = min(device_count, max_players)
            device_indices = list(range(count))
            player_indices = list(range(count))

    if buttons is not None:
        raw_buttons = [int(item.strip()) for item in str(buttons).split(",") if item.strip()]
        if len(raw_buttons) != len(device_indices):
            raise ValueError("--buttons 数量必须与绑定手柄数量一致")
        button_indices = raw_buttons
    else:
        button_indices = [button] * len(device_indices)

    return list(zip(player_indices, device_indices, button_indices))


def run_hardware(device, button, release_ms, socket_path, list_only=False, *,
                 devices=None, player=None, max_players=DEFAULT_MAX_PLAYERS, buttons=None):
    import pygame                  # 延迟导入，--help 不需要 SDL

    # 只初始化视频/事件和手柄，不初始化 pygame.mixer：
    # 发送器不需要音频，mixer 先占用 CoreAudio 可能让 Arcade/sounddevice 打不开输出。
    pygame.display.init()
    pygame.joystick.init()
    count = pygame.joystick.get_count()
    print(f"检测到 {count} 个手柄设备")
    for i in range(count):
        joystick = pygame.joystick.Joystick(i)
        joystick.init()
        print(f"  [{i}] {joystick.get_name()}  按键 {joystick.get_numbuttons()}")
    if list_only:
        return 0
    if count == 0:
        print("\n没有检测到手柄：先在系统设置 → 蓝牙配对 Joy-Con，再重新运行本脚本。")
        return 1

    try:
        bindings = resolve_bindings(
            count, device=device, devices=devices, player=player,
            max_players=max_players, button=button, buttons=buttons,
        )
    except ValueError as exc:
        print(f"\n参数错误：{exc}")
        return 1

    slots = []
    for player_idx, device_idx, button_idx in bindings:
        joystick = pygame.joystick.Joystick(device_idx)
        joystick.init()
        if not 0 <= button_idx < joystick.get_numbuttons():
            print(f"\n手柄 [{device_idx}] 按键编号 {button_idx} 超出范围（0～{joystick.get_numbuttons() - 1}）")
            return 1
        name = joystick.get_name()
        player_label = f"玩家 {chr(65 + player_idx)}"
        print(f"\n{player_label} ← 手柄 [{device_idx}] {name}（按键 {button_idx}）")
        slots.append({
            "player": player_idx,
            "label": player_label,
            "device": name,
            "joystick": joystick,
            "button": button_idx,
            "detector": PressEdgeDetector(release_ms),
        })

    print(f"\n按住只发一次，松开 {release_ms:g} ms 后可再发")
    print(f"游戏 socket：{socket_path}")
    print("游戏没启动时会自动重试。Ctrl+C 退出。\n")

    hello_players = [
        {"player": slot["player"], "device": slot["device"], "button": slot["button"]}
        for slot in slots
    ]
    connection = None
    next_attempt = 0.0
    waiting_printed = False
    presses = 0
    sent = 0
    started_at = time.perf_counter()

    try:
        while slots:
            now = time.perf_counter()
            if connection is None and now >= next_attempt:
                try:
                    connection = connect(socket_path)
                except OSError:
                    if not waiting_printed:
                        print("等待游戏启动并监听 socket……", flush=True)
                        waiting_printed = True
                    next_attempt = time.perf_counter() + 1.0
                else:
                    waiting_printed = False
                    try:
                        first = slots[0]
                        send(connection, hello(
                            first["device"], first["button"], first["player"],
                            players=hello_players if len(slots) > 1 else None,
                        ))
                    except OSError:
                        connection.close()
                        connection = None
                        next_attempt = time.perf_counter() + 1.0
                    else:
                        print("已连接游戏。\n", flush=True)

            try:
                pygame.event.pump()
            except (pygame.error, SystemError) as exc:
                print(f"\n手柄事件轮询失败：{exc}")
                return 1

            now = time.perf_counter()
            active_slots = []
            for slot in slots:
                try:
                    pressed = bool(slot["joystick"].get_button(slot["button"]))
                except (pygame.error, SystemError, KeyError, IndexError) as exc:
                    print(f"\n{slot['label']} 手柄读取失败，已移除：{exc}")
                    continue
                active_slots.append(slot)
                edge = slot["detector"].update(pressed, now)
                if edge is not None and edge.kind == "press" and edge.counted:
                    presses += 1
                    if connection is None:
                        print(f"[{now - started_at:7.3f}s] {slot['label']} 拍掌 #{presses} 未发送：游戏未连接")
                    else:
                        try:
                            send(connection, clap(edge.time, slot["button"], player=slot["player"]))
                        except OSError as exc:
                            print(f"[{now - started_at:7.3f}s] {slot['label']} 拍掌 #{presses} 发送失败：{exc}；重连")
                            connection.close()
                            connection = None
                            next_attempt = 0.0
                        else:
                            sent += 1
                            print(f"[{now - started_at:7.3f}s] {slot['label']} 拍掌 #{presses} 已发送")
            slots = active_slots
            if not slots:
                print("\n所有手柄已断开。")
                return 1

            time.sleep(POLL_SECONDS)
    except KeyboardInterrupt:
        duration = time.perf_counter() - started_at
        print(f"\n已退出，运行 {duration:.1f} 秒")
        print(f"按下 {presses} 次；成功发送 {sent} 次；未发送 {presses - sent} 次")
        return 0
    finally:
        if connection is not None:
            connection.close()
        pygame.quit()


def main(argv=None):
    parser = argparse.ArgumentParser(description="把 1～3 只 Joy-Con 的按下沿发送给节奏游戏")
    parser.add_argument("--list", action="store_true", help="列出手柄后退出")
    parser.add_argument("--device", type=int, default=None, help="指定单只手柄编号")
    parser.add_argument("--devices", default=None, help="按玩家 A/B/C 顺序指定手柄编号，如 0,1,2")
    parser.add_argument("--player", type=int, default=None, choices=(1, 2, 3),
                        help="将单只手柄绑定到指定玩家（1=A, 2=B, 3=C）")
    parser.add_argument("--max-players", type=int, default=DEFAULT_MAX_PLAYERS, choices=(1, 2, 3),
                        help="自动绑定时最多监听的手柄数量（默认 3）")
    parser.add_argument("--button", type=int, default=DEFAULT_BUTTON, help="按键编号，默认 1（A）")
    parser.add_argument("--buttons", default=None, help="按绑定顺序分别指定按键编号，如 1,1,1")
    parser.add_argument("--release-ms", type=float, default=DEFAULT_RELEASE_MS,
                        help=f"松开稳定窗口，默认 {DEFAULT_RELEASE_MS:g} ms")
    parser.add_argument("--socket", default=None,
                        help=f"游戏 socket 路径，默认 {DEFAULT_SOCKET}")
    args = parser.parse_args(argv)
    if not 0 <= args.release_ms <= 1000:
        parser.error("--release-ms 必须在 0～1000 之间")
    return run_hardware(
        args.device, args.button, args.release_ms,
        resolve_socket(args.socket), args.list,
        devices=args.devices, player=args.player,
        max_players=args.max_players, buttons=args.buttons,
    )


if __name__ == "__main__":
    sys.exit(main())
