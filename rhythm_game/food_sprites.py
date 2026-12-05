"""火锅食材（整菜与切片）及菜刀贴图加载、挥刀动画与矢量降级绘制。"""

from __future__ import annotations

import math
from pathlib import Path

import arcade

ASSET_DIR = Path(__file__).resolve().parent.parent / "assets" / "hotpot"

FOOD_KINDS = ("tomato", "meat", "mushroom", "cabbage", "tofu")

# 每种食材切开时喷溅的汁液／碎屑配色
FOOD_JUICE_COLORS = {
    "tomato": ((236, 72, 54), (255, 198, 92), (255, 146, 120)),
    "meat": ((228, 102, 98), (255, 224, 212), (206, 68, 66)),
    "mushroom": ((248, 236, 212), (176, 114, 72), (222, 188, 142)),
    "cabbage": ((124, 206, 108), (224, 244, 178), (88, 170, 86)),
    "tofu": ((255, 246, 224), (242, 206, 142), (255, 232, 196)),
}

# 320x180 菜刀贴图中手柄握持枢轴的归一化坐标（原点在左上角，x 向右，y 向下）
KNIFE_PIVOT = (0.22, 0.372)
KNIFE_ASPECT = 180.0 / 320.0


def load_hotpot_sprites(asset_dir: Path | None = None) -> dict[str, arcade.Texture]:
    """加载 assets/hotpot 中的整菜、切片与菜刀贴图；缺少或无上下文时安全跳过。"""
    directory = ASSET_DIR if asset_dir is None else Path(asset_dir)
    names = [f"{kind}_{variant}" for kind in FOOD_KINDS for variant in ("whole", "slice")]
    names.append("knife")
    textures: dict[str, arcade.Texture] = {}
    for name in names:
        path = directory / f"{name}.png"
        if not path.exists():
            continue
        try:
            textures[name] = arcade.load_texture(str(path))
        except Exception:
            pass
    return textures


def knife_chop_pose(
    elapsed: float,
    *,
    ready_angle: float = -40.0,
    strike_angle: float = 10.0,
) -> tuple[float, float, float]:
    """返回 (angle_deg, dy_frac, flash_intensity)：待命、急劈、触板回弹与抬刀复位。"""
    if elapsed < 0.0 or elapsed >= 0.30:
        return ready_angle, 0.0, 0.0
    if elapsed < 0.055:
        u = elapsed / 0.055
        t = 1.0 - (1.0 - u) ** 2
        angle = ready_angle + (strike_angle - ready_angle) * t
        return angle, 0.12 * t, 1.0 - 0.3 * u
    if elapsed < 0.105:
        u = (elapsed - 0.055) / 0.050
        angle = strike_angle - 3.0 * math.sin(u * math.pi)
        return angle, 0.12 * (1.0 - 0.25 * u), 0.7 * (1.0 - u)
    u = (elapsed - 0.105) / 0.195
    s = u * u * (3.0 - 2.0 * u)
    angle = strike_angle + (ready_angle - strike_angle) * s
    return angle, 0.09 * (1.0 - s), 0.0


def knife_draw_center(
    pivot_x: float,
    pivot_y: float,
    draw_w: float,
    draw_h: float,
    angle_deg: float,
    pivot_uv: tuple[float, float] = KNIFE_PIVOT,
) -> tuple[float, float]:
    """由手柄枢轴位置和顺时针旋转角反推贴图中心（设计坐标，y 向下）。"""
    px_rel = (pivot_uv[0] - 0.5) * draw_w
    py_rel = (pivot_uv[1] - 0.5) * draw_h
    rad = math.radians(angle_deg)
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    rx = px_rel * cos_a - py_rel * sin_a
    ry = px_rel * sin_a + py_rel * cos_a
    return pivot_x - rx, pivot_y - ry


def draw_food_fallback(
    stage,
    kind: str,
    x: float,
    y: float,
    size: float,
    alpha: int = 255,
    *,
    sliced: bool = False,
) -> None:
    """无贴图时的矢量降级造型，保持整菜与切片的视觉区分。"""
    s = size
    a = max(0, min(255, int(alpha)))
    if kind == "tomato":
        if sliced:
            stage._ellipse(x, y, s * 1.02, s * 0.76, (214, 58, 42, a))
            stage._ellipse(x, y, s * 0.84, s * 0.60, (246, 114, 92, a))
            stage._ellipse(x, y, s * 0.32, s * 0.22, (255, 198, 102, a))
        else:
            stage._ellipse(x, y, s, s * 0.92, (222, 66, 48, a))
            stage._ellipse(x - s * 0.18, y - s * 0.2, s * 0.32, s * 0.2, (255, 130, 108, a))
            stage._ellipse(x, y - s * 0.46, s * 0.3, s * 0.14, (74, 148, 84, a))
    elif kind == "meat":
        if sliced:
            stage.w._rounded_fill((x - s * 0.54, y - s * 0.24, s * 1.08, s * 0.48),
                                  (238, 120, 118, a), s * 0.22)
            stage._line(x - s * 0.36, y - s * 0.05, x + s * 0.36, y - s * 0.09, (252, 220, 210, a), 3)
        else:
            stage.w._rounded_fill((x - s * 0.5, y - s * 0.36, s, s * 0.72),
                                  (184, 52, 54, a), s * 0.2)
            stage._line(x - s * 0.28, y - s * 0.1, x + s * 0.28, y - s * 0.14, (250, 224, 212, a), 3)
            stage._line(x - s * 0.26, y + s * 0.12, x + s * 0.24, y + s * 0.06, (250, 224, 212, a), 2)
    elif kind == "mushroom":
        if sliced:
            stage.w._rounded_fill((x - s * 0.13, y - s * 0.02, s * 0.26, s * 0.48),
                                  (248, 236, 212, a), s * 0.1)
            stage._ellipse(x, y - s * 0.1, s * 0.96, s * 0.44, (148, 90, 56, a))
            stage._ellipse(x, y - s * 0.07, s * 0.78, s * 0.30, (246, 232, 206, a))
        else:
            stage.w._rounded_fill((x - s * 0.16, y - s * 0.05, s * 0.32, s * 0.5),
                                  (246, 232, 205, a), s * 0.12)
            stage._ellipse(x, y - s * 0.08, s * 1.05, s * 0.62, (168, 106, 66, a))
            stage._ellipse(x - s * 0.2, y - s * 0.2, s * 0.3, s * 0.16, (208, 150, 104, a))
    elif kind == "cabbage":
        if sliced:
            stage._ellipse(x, y, s * 0.95, s * 0.56, (108, 188, 98, a))
            stage._ellipse(x - s * 0.12, y + s * 0.04, s * 0.44, s * 0.28, (236, 246, 216, a))
        else:
            stage._ellipse(x, y, s, s * 0.92, (96, 172, 96, a))
            stage._ellipse(x, y, s * 0.62, s * 0.55, (150, 205, 130, a))
            stage._line(x - s * 0.3, y, x + s * 0.3, y, (110, 170, 95, a), 2)
    else:  # tofu
        if sliced:
            stage.w._rounded_fill((x - s * 0.48, y - s * 0.24, s * 0.96, s * 0.48),
                                  (246, 224, 176, a), s * 0.1)
            stage.w._rounded_fill((x - s * 0.38, y - s * 0.16, s * 0.76, s * 0.32),
                                  (255, 246, 224, a), s * 0.08)
        else:
            stage.w._rounded_fill((x - s * 0.45, y - s * 0.38, s * 0.9, s * 0.76),
                                  (250, 240, 214, a), s * 0.16)
            stage._ellipse(x + s * 0.12, y - s * 0.1, s * 0.2, s * 0.14, (232, 120, 90, a))


def draw_knife_fallback(
    stage,
    pivot_x: float,
    pivot_y: float,
    draw_w: float,
    draw_h: float,
    angle_deg: float,
) -> None:
    """无贴图时的菜刀降级绘制（用于单测或缺失贴图情况）。"""
    rad = math.radians(angle_deg)
    cos_a, sin_a = math.cos(rad), math.sin(rad)

    def xform(u: float, v: float) -> tuple[float, float]:
        dx = (u - KNIFE_PIVOT[0]) * draw_w
        dy = (v - KNIFE_PIVOT[1]) * draw_h
        return (
            pivot_x + dx * cos_a - dy * sin_a,
            pivot_y + dx * sin_a + dy * cos_a,
        )

    handle = [xform(0.06, 0.28), xform(0.38, 0.28), xform(0.38, 0.44), xform(0.06, 0.44)]
    blade = [xform(0.38, 0.27), xform(0.94, 0.28), xform(0.95, 0.74), xform(0.38, 0.74)]
    edge = [xform(0.38, 0.68), xform(0.95, 0.68), xform(0.95, 0.74), xform(0.38, 0.74)]
    stage._polygon(handle, (118, 66, 38))
    stage._polygon(blade, (214, 222, 232))
    stage._polygon(edge, (248, 250, 255))
