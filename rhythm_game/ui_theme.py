"""统一桌面与舞台 UI 的字体栈、字号层级、8px 网格与语言图标绘制规范。"""

from __future__ import annotations

# 中英文共用同一组现代无衬线字体，避免混排与字母/符号之间出现粗细撕裂。
UI_FONTS = (
    "PingFang SC",
    "SF Pro Text",
    "Inter",
    "Microsoft YaHei",
    "Noto Sans CJK SC",
    "Helvetica Neue",
    "Arial",
)

# 7 级桌面端字号体系（1280 × 800 逻辑像素）
TYPE_KPI = 44
TYPE_H1 = 28
TYPE_H2 = 22
TYPE_H3 = 18
TYPE_BODY = 15
TYPE_LABEL = 14
TYPE_CAPTION = 12

# 桌面端 8px 空间网格常量
DESKTOP_MARGIN_X = 40
DESKTOP_RIGHT_X = 1232
DESKTOP_HEADER_H = 96
DESKTOP_HEADER_CENTER_Y = 48
DESKTOP_FOOTER_Y = 704
DESKTOP_FOOTER_CENTER_Y = 752

_DARK_BG = (41, 22, 27)
_DARK_BORDER = (100, 58, 53)
_DARK_ACTIVE = (255, 196, 92)
_DARK_MUTED = (204, 178, 168)

_LIGHT_BG = (255, 250, 241)
_LIGHT_BORDER = (220, 190, 160)
_LIGHT_ACTIVE = (132, 68, 92)
_LIGHT_MUTED = (132, 102, 88)


def draw_lang_icon_button(target, rect, lang: str, *, dark: bool = True, scale: float = 1.0,
                          key_prefix: str = "lang") -> None:
    """绘制标准 `文 / A` 双语切换图标按钮，当前激活语种高亮加粗。"""
    left, top, width, height = rect
    is_zh = lang == "zh"

    if dark:
        bg, border, active_c, muted_c, slash_c = (
            _DARK_BG, _DARK_BORDER, _DARK_ACTIVE, _DARK_MUTED, (150, 114, 102),
        )
    else:
        bg, border, active_c, muted_c, slash_c = (
            _LIGHT_BG, _LIGHT_BORDER, _LIGHT_ACTIVE, _LIGHT_MUTED, (176, 148, 132),
        )

    if hasattr(target, "_pill"):
        target._pill(rect, bg, border, radius=round(12 * scale))
        draw_line = target._line
        draw_text = target._text
    else:
        target._card(rect, bg, radius=round(10 * scale), border=border)
        draw_line = target._line
        draw_text = target._text

    cx = left + width / 2
    cy = top + height / 2
    # 中央斜线 `/`
    dx = 5.0 * scale
    dy = 7.5 * scale
    draw_line(cx - dx, cy + dy, cx + dx, cy - dy, slash_c, max(1.5, 1.8 * scale))

    # 左上角 “文”，右下角 “A”
    glyph_size = round(14 * scale)
    ox = 11.5 * scale
    oy = 4.5 * scale
    draw_text(
        f"{key_prefix}-zh",
        "文",
        cx - ox,
        cy - oy,
        glyph_size,
        active_c if is_zh else muted_c,
        anchor_x="center",
        anchor_y="center",
        bold=is_zh,
    )
    draw_text(
        f"{key_prefix}-en",
        "A",
        cx + ox,
        cy + oy,
        glyph_size,
        active_c if not is_zh else muted_c,
        anchor_x="center",
        anchor_y="center",
        bold=not is_zh,
    )
