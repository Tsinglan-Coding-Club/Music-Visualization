"""面向 Pyodide + HTML5 Canvas2D 的轻量 Arcade 兼容层。

仅覆盖本项目实际使用的 2D 绘制、相机、窗口、纹理、文字、键盘与音效接口。
通过 set_canvas_bridge / set_sound_bridge 注入浏览器桥接对象，也支持在桌面 Python 中用 Mock 测试。
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
from types import SimpleNamespace


MOUSE_BUTTON_LEFT = 1

key = SimpleNamespace(
    SPACE=32,
    ENTER=13,
    NUM_ENTER=10013,
    TAB=9,
    F1=112,
    F2=113,
    F5=116,
    R=82,
    P=80,
    S=83,
    J=74,
    K=75,
    L=76,
    A=65,
    C=67,
    X=88,
    V=86,
    BACKSPACE=8,
    DELETE=46,
    ESCAPE=27,
    LEFT=37,
    RIGHT=39,
    UP=38,
    DOWN=40,
    HOME=36,
    END=35,
    MOD_SHIFT=1,
    MOD_CTRL=2,
    MOD_COMMAND=4,
)


@dataclass(frozen=True)
class Rect:
    left: float
    right: float
    bottom: float
    top: float

    @property
    def width(self) -> float:
        return self.right - self.left

    @property
    def height(self) -> float:
        return self.top - self.bottom

    @property
    def x(self) -> float:
        return (self.left + self.right) * 0.5

    @property
    def y(self) -> float:
        return (self.bottom + self.top) * 0.5


def LRBT(left: float, right: float, bottom: float, top: float) -> Rect:
    return Rect(float(left), float(right), float(bottom), float(top))


def LBWH(left: float, bottom: float, width: float, height: float) -> Rect:
    l = float(left)
    b = float(bottom)
    return Rect(l, l + float(width), b, b + float(height))


class Texture:
    def __init__(self, image, width: int, height: int, path: str = ""):
        self.image = image
        self.width = int(width)
        self.height = int(height)
        self.path = path


class Sound:
    def __init__(self, path: str):
        self.path = str(path)


class _DummyContext:
    """非 None 哨兵对象，确保 launcher_ui 启用 PNG 贴图路径而非纯矢量降级。"""

    def __init__(self):
        self.screen = self

    def read(self, *args, **kwargs):
        return b""


class _NoopCanvasBridge:
    def clear(self, r, g, b, a, width, height):
        pass

    def use_camera(self, vx, vy, vw, vh, p_left, p_right, p_bottom, p_top, scissor, win_w, win_h):
        pass

    def draw_line(self, x1, y1, x2, y2, r, g, b, a, width):
        pass

    def draw_circle(self, cx, cy, rx, ry, r, g, b, a, filled, border_width):
        pass

    def draw_ellipse(self, cx, cy, rx, ry, tilt_rad, r, g, b, a, filled, border_width):
        pass

    def draw_arc_filled(self, cx, cy, rx, ry, tilt_rad, start_rad, end_rad, r, g, b, a):
        pass

    def draw_rect_filled(self, cx, cy, w, h, tilt_rad, r, g, b, a):
        pass

    def draw_polygon_filled(self, flat_points, r, g, b, a):
        pass

    def draw_texture(self, image, cx, cy, w, h, angle_rad, alpha_norm):
        pass

    def draw_text(self, text, x, y, font_css, r, g, b, a, align, baseline):
        pass

    def measure_text(self, text, font_css) -> float:
        return len(text) * 10.0

    def get_image(self, path):
        return None


_canvas_bridge = _NoopCanvasBridge()
_sound_bridge = None
_active_window: "Window | None" = None
_active_camera: "Camera2D | None" = None
_loaded_textures: dict[str, Texture] = {}
_measure_cache: dict[tuple[str, str], float] = {}


def set_canvas_bridge(bridge) -> None:
    global _canvas_bridge
    _canvas_bridge = bridge if bridge is not None else _NoopCanvasBridge()
    _loaded_textures.clear()
    _measure_cache.clear()


def set_sound_bridge(bridge) -> None:
    global _sound_bridge
    _sound_bridge = bridge


def get_active_window() -> "Window | None":
    return _active_window


def _rgba(color) -> tuple[int, int, int, int]:
    if len(color) >= 4:
        return int(color[0]), int(color[1]), int(color[2]), int(color[3])
    return int(color[0]), int(color[1]), int(color[2]), 255


def _camera_params() -> tuple[float, float, float, float, float, float]:
    """返回 (vy, p_bottom, scale_y, win_w, win_h, scale_x)。"""
    win = _active_window
    win_w = float(win.width) if win is not None else 1280.0
    win_h = float(win.height) if win is not None else 800.0
    cam = _active_camera
    if cam is None or cam.projection is None:
        return 0.0, 0.0, 1.0, win_w, win_h, 1.0
    proj = cam.projection
    vp = cam.viewport or LBWH(0, 0, win_w, win_h)
    pw = max(proj.right - proj.left, 1e-6)
    ph = max(proj.top - proj.bottom, 1e-6)
    return vp.bottom, proj.bottom, vp.height / ph, win_w, win_h, vp.width / pw


def _to_canvas_y(ay: float) -> float:
    vy, p_bottom, scale_y, _, win_h, _ = _camera_params()
    return win_h - (vy + (ay - p_bottom) * scale_y)


def _scale_y() -> float:
    _, _, scale_y, _, _, _ = _camera_params()
    return scale_y


def _css_font(font_size_pt: float, font_name, bold: bool = False) -> str:
    names: list[str] = []
    if isinstance(font_name, str):
        raw = [font_name]
    elif font_name:
        raw = list(font_name)
    else:
        raw = []
    for item in raw:
        name = str(item).strip()
        if name and name not in names:
            names.append(name)
    for fallback in (
        "PingFang SC", "SF Pro Text", "Inter", "Microsoft YaHei",
        "Noto Sans CJK SC", "Helvetica Neue", "Arial", "Noto Music", "sans-serif",
    ):
        if fallback not in names:
            names.append(fallback)
    quoted = ", ".join(
        n if n in ("sans-serif", "serif", "monospace") else f'"{n}"'
        for n in names
    )
    weight = "600" if bold else "400"
    px = max(1.0, float(font_size_pt) * (4.0 / 3.0))
    return f"{weight} {px:.2f}px {quoted}"


class Camera2D:
    def __init__(self, position=(0, 0), projection=None, viewport=None, window=None):
        self.position = position
        self.projection = projection
        self.viewport = viewport
        self.scissor = None
        self.window = window

    def use(self):
        global _active_camera
        _active_camera = self
        win = self.window or _active_window
        win_w = float(win.width) if win is not None else 1280.0
        win_h = float(win.height) if win is not None else 800.0
        proj = self.projection or LRBT(0, win_w, 0, win_h)
        vp = self.viewport or LBWH(0, 0, win_w, win_h)
        scissor = None
        if self.scissor is not None:
            scissor = (
                float(self.scissor.left),
                float(self.scissor.bottom),
                float(self.scissor.width),
                float(self.scissor.height),
            )
        _canvas_bridge.use_camera(
            float(vp.left),
            float(vp.bottom),
            float(vp.width),
            float(vp.height),
            float(proj.left),
            float(proj.right),
            float(proj.bottom),
            float(proj.top),
            scissor,
            win_w,
            win_h,
        )


class Window:
    def __init__(
        self,
        width: int,
        height: int,
        title: str = "",
        fullscreen: bool = False,
        screen=None,
        resizable: bool = True,
        visible: bool = True,
        update_rate: float = 1 / 60,
        draw_rate: float = 1 / 60,
        vsync: bool = False,
        enable_polling: bool = False,
    ):
        global _active_window
        self.width = int(width)
        self.height = int(height)
        self.title = title
        self.fullscreen = fullscreen
        self.background_color = (0, 0, 0)
        self.ctx = _DummyContext()
        _active_window = self

    def clear(self):
        r, g, b, a = _rgba(self.background_color)
        _canvas_bridge.clear(r, g, b, a, float(self.width), float(self.height))

    def get_framebuffer_size(self) -> tuple[int, int]:
        return self.width, self.height

    def switch_to(self):
        pass

    def close(self):
        global _active_window, _active_camera
        if _active_window is self:
            _active_window = None
        if _active_camera is not None and _active_camera.window is self:
            _active_camera = None

    def on_update(self, delta_time: float):
        pass

    def on_draw(self):
        pass

    def on_resize(self, width: int, height: int):
        pass

    def on_key_press(self, symbol: int, modifiers: int):
        pass

    def on_key_release(self, symbol: int, modifiers: int):
        pass

    def on_text(self, text: str):
        pass

    def on_mouse_press(self, x: float, y: float, button: int, modifiers: int):
        pass

    def on_deactivate(self):
        pass


class Text:
    def __init__(
        self,
        text: str,
        x: float,
        y: float,
        color=(255, 255, 255, 255),
        font_size: float = 12,
        width: int = 0,
        align: str = "left",
        font_name=("Arial",),
        bold: bool = False,
        italic: bool = False,
        anchor_x: str = "left",
        anchor_y: str = "baseline",
    ):
        self.text = str(text)
        self.x = float(x)
        self.y = float(y)
        self.color = color
        self.font_size = float(font_size)
        self.width = width
        self.align = align
        self.font_name = font_name
        self.bold = bold
        self.italic = italic
        self.anchor_x = anchor_x
        self.anchor_y = anchor_y

    @property
    def content_width(self) -> float:
        if not self.text:
            return 0.0
        font_css = _css_font(self.font_size, self.font_name, bool(self.bold))
        key_pair = (self.text, font_css)
        cached = _measure_cache.get(key_pair)
        if cached is None:
            cached = float(_canvas_bridge.measure_text(self.text, font_css))
            if len(_measure_cache) > 4096:
                _measure_cache.clear()
            _measure_cache[key_pair] = cached
        return cached

    def draw(self):
        if not self.text:
            return
        r, g, b, a = _rgba(self.color)
        font_css = _css_font(self.font_size, self.font_name, bool(self.bold))
        align = self.anchor_x if self.anchor_x in ("left", "center", "right") else "left"
        baseline = {
            "top": "top",
            "center": "middle",
            "bottom": "bottom",
        }.get(self.anchor_y, "alphabetic")
        _canvas_bridge.draw_text(
            self.text,
            float(self.x),
            _to_canvas_y(float(self.y)),
            font_css,
            r,
            g,
            b,
            a,
            align,
            baseline,
        )


def get_screens():
    return []


def run():
    # 浏览器模式下主循环由 requestAnimationFrame 驱动，此处不阻塞。
    return None


def load_font(path: str):
    return None


def load_texture(path: str) -> Texture:
    key_path = str(path)
    cached = _loaded_textures.get(key_path)
    if cached is not None:
        return cached
    info = _canvas_bridge.get_image(key_path)
    if info is None:
        raise FileNotFoundError(f"找不到贴图：{key_path}")
    tex = Texture(info["image"], info["width"], info["height"], key_path)
    _loaded_textures[key_path] = tex
    return tex


def load_sound(path: str) -> Sound:
    return Sound(str(path))


def play_sound(sound: Sound | None):
    if sound is None or _sound_bridge is None:
        return None
    try:
        _sound_bridge.play_sfx(sound.path)
    except Exception:
        pass
    return None


def draw_line(start_x: float, start_y: float, end_x: float, end_y: float, color, line_width: float = 1):
    r, g, b, a = _rgba(color)
    _canvas_bridge.draw_line(
        float(start_x),
        _to_canvas_y(float(start_y)),
        float(end_x),
        _to_canvas_y(float(end_y)),
        r,
        g,
        b,
        a,
        max(0.5, float(line_width)),
    )


def draw_circle_filled(center_x: float, center_y: float, radius: float, color, tilt_angle: float = 0, num_segments: int = 32):
    r, g, b, a = _rgba(color)
    rad = max(0.0, float(radius))
    _canvas_bridge.draw_circle(
        float(center_x),
        _to_canvas_y(float(center_y)),
        rad,
        rad * _scale_y(),
        r,
        g,
        b,
        a,
        True,
        0.0,
    )


def draw_circle_outline(center_x: float, center_y: float, radius: float, color, border_width: float = 1, tilt_angle: float = 0, num_segments: int = 32):
    r, g, b, a = _rgba(color)
    rad = max(0.0, float(radius))
    _canvas_bridge.draw_circle(
        float(center_x),
        _to_canvas_y(float(center_y)),
        rad,
        rad * _scale_y(),
        r,
        g,
        b,
        a,
        False,
        max(0.5, float(border_width)),
    )


def draw_ellipse_filled(center_x: float, center_y: float, width: float, height: float, color, tilt_angle: float = 0, num_segments: int = 32):
    r, g, b, a = _rgba(color)
    _canvas_bridge.draw_ellipse(
        float(center_x),
        _to_canvas_y(float(center_y)),
        max(0.0, float(width) * 0.5),
        max(0.0, float(height) * 0.5 * _scale_y()),
        math.radians(float(tilt_angle)),
        r,
        g,
        b,
        a,
        True,
        0.0,
    )


def draw_ellipse_outline(center_x: float, center_y: float, width: float, height: float, color, border_width: float = 1, tilt_angle: float = 0, num_segments: int = 32):
    r, g, b, a = _rgba(color)
    _canvas_bridge.draw_ellipse(
        float(center_x),
        _to_canvas_y(float(center_y)),
        max(0.0, float(width) * 0.5),
        max(0.0, float(height) * 0.5 * _scale_y()),
        math.radians(float(tilt_angle)),
        r,
        g,
        b,
        a,
        False,
        max(0.5, float(border_width)),
    )


def draw_arc_filled(center_x: float, center_y: float, width: float, height: float, color, start_angle: float, end_angle: float, tilt_angle: float = 0, num_segments: int = 128):
    r, g, b, a = _rgba(color)
    _canvas_bridge.draw_arc_filled(
        float(center_x),
        _to_canvas_y(float(center_y)),
        max(0.0, float(width) * 0.5),
        max(0.0, float(height) * 0.5 * _scale_y()),
        math.radians(float(tilt_angle)),
        -math.radians(float(start_angle)),
        -math.radians(float(end_angle)),
        r,
        g,
        b,
        a,
    )


def draw_lbwh_rectangle_filled(left: float, bottom: float, width: float, height: float, color):
    r, g, b, a = _rgba(color)
    w = float(width)
    h = float(height) * _scale_y()
    cx = float(left) + w * 0.5
    cy = _to_canvas_y(float(bottom) + float(height) * 0.5)
    _canvas_bridge.draw_rect_filled(cx, cy, w, h, 0.0, r, g, b, a)


def draw_rect_filled(rect: Rect, color, tilt_angle: float = 0):
    r, g, b, a = _rgba(color)
    _canvas_bridge.draw_rect_filled(
        float(rect.x),
        _to_canvas_y(float(rect.y)),
        float(rect.width),
        float(rect.height) * _scale_y(),
        math.radians(float(tilt_angle)),
        r,
        g,
        b,
        a,
    )


def draw_triangle_filled(x1: float, y1: float, x2: float, y2: float, x3: float, y3: float, color):
    draw_polygon_filled(((x1, y1), (x2, y2), (x3, y3)), color)


def draw_polygon_filled(point_list, color):
    points = list(point_list)
    if len(points) < 3:
        return
    r, g, b, a = _rgba(color)
    flat: list[float] = []
    for px, py in points:
        flat.append(float(px))
        flat.append(_to_canvas_y(float(py)))
    _canvas_bridge.draw_polygon_filled(flat, r, g, b, a)


def draw_texture_rect(texture: Texture | None, rect: Rect, angle: float = 0.0, alpha: int = 255):
    if texture is None or texture.image is None:
        return
    a = max(0.0, min(1.0, float(alpha) / 255.0))
    if a <= 0.0:
        return
    _canvas_bridge.draw_texture(
        texture.image,
        float(rect.x),
        _to_canvas_y(float(rect.y)),
        float(rect.width),
        float(rect.height) * _scale_y(),
        math.radians(float(angle)),
        a,
    )
