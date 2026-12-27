"""弧形调音表：一个读数居中、带彩色刻度弧和游标的仪表

用 Flet 的 Canvas 画上半圆弧（240°，开口朝下）：
  - 灰色轨道是整个 ±50 音分量程；
  - 中央绿色弧段是 ±5 音分「绿区」；
  - 有读数时，从 0 音分（正上方）到当前偏差画一段进度弧，并用发光圆点标记位置；
  - 没读数但正在监听时，只留一个空心游标，表示「在等声音」。

读数字体/音名由调用方通过 `center` 叠在弧内，不让指针穿过文字。
"""

import math

import flet as ft
import flet.canvas as cv
from flet.controls.painting import Paint, PaintingStyle, StrokeCap

from app.theme import ACCENT, METER_RANGE, WARN
from core.constants import IN_TUNE_CENTS

DIAL_WIDTH = 320
DIAL_HEIGHT = 202
DIAL_READOUT_TOP = 38

_CX = DIAL_WIDTH / 2
_CY = 134
_R = 101.0
_START_DEG = 150.0       # 弧线起点：左下
_SWEEP_DEG = 240.0       # 经过正上方到右下
_ZERO_DEG = 270.0        # 0 音分 = 正上方
_HALF_DEG = _SWEEP_DEG / 2


def _deg(cents: float) -> float:
    """音分 → 圆弧角度（负数在左、正数在右，超量程贴端点）"""
    clamped = max(-METER_RANGE, min(METER_RANGE, cents))
    return _ZERO_DEG + clamped / METER_RANGE * _HALF_DEG


def _stroke(color, width: float, *, cap=StrokeCap.ROUND) -> Paint:
    return Paint(
        color=color,
        style=PaintingStyle.STROKE,
        stroke_width=width,
        stroke_cap=cap,
        anti_alias=True,
    )


def _arc(start_deg: float, sweep_deg: float, color, width: float) -> cv.Arc:
    return cv.Arc(
        x=_CX - _R,
        y=_CY - _R,
        width=_R * 2,
        height=_R * 2,
        start_angle=math.radians(start_deg),
        sweep_angle=math.radians(sweep_deg),
        paint=_stroke(color, width),
    )


def _point(cents: float, radius: float) -> tuple[float, float]:
    rad = math.radians(_deg(cents))
    return _CX + radius * math.cos(rad), _CY + radius * math.sin(rad)


def tuner_dial(
    p: dict,
    *,
    cents: float | None,
    in_tune: bool,
    listening: bool,
    center: ft.Control,
    readout_top: float = DIAL_READOUT_TOP,
) -> ft.Stack:
    """绘制调音表。cents=None 表示尚未识别到有效音高。"""
    shapes: list[cv.Shape] = []
    has_pitch = cents is not None
    tone = ACCENT if in_tune else WARN

    # 1) 整段底轨
    shapes.append(_arc(_START_DEG, _SWEEP_DEG, p["track_bg"], 10))

    # 2) 固定绿区：±5 音分，达标时加一层柔和光晕
    zone_start = _deg(-IN_TUNE_CENTS)
    zone_sweep = _deg(IN_TUNE_CENTS) - zone_start
    if has_pitch and in_tune:
        shapes.append(_arc(zone_start, zone_sweep,
                           ft.Colors.with_opacity(0.24, ACCENT), 22))
    shapes.append(_arc(zone_start, zone_sweep,
                       ft.Colors.with_opacity(0.92, ACCENT), 10))

    # 3) 外圈刻度：每 5 音分一短线，每 25 音分一长线
    tick_colors = p["text_faint"]
    for value in range(-int(METER_RANGE), int(METER_RANGE) + 1, 5):
        major = value % 25 == 0
        inner_r = _R + (6 if major else 7)
        outer_r = _R + (15 if major else 11)
        x1, y1 = _point(value, inner_r)
        x2, y2 = _point(value, outer_r)
        shapes.append(cv.Line(
            x1=x1, y1=y1, x2=x2, y2=y2,
            paint=_stroke(tick_colors if major else p["track_bg"],
                          1.7 if major else 1.2, cap=StrokeCap.ROUND),
        ))

    # 4) 当前读数：进度弧 + 发光游标；无读数但监听中则画空心等待环
    if has_pitch:
        delta = _deg(cents) - _ZERO_DEG
        if abs(delta) > 0.01:
            shapes.append(_arc(min(_ZERO_DEG, _ZERO_DEG + delta), abs(delta),
                               ft.Colors.with_opacity(0.95, tone), 10))
        mx, my = _point(cents, _R)
        shapes.append(cv.Circle(x=mx, y=my, radius=16,
                                paint=Paint(color=ft.Colors.with_opacity(0.16, tone))))
        shapes.append(cv.Circle(x=mx, y=my, radius=8,
                                paint=Paint(color=tone)))
        shapes.append(cv.Circle(x=mx, y=my, radius=3,
                                paint=Paint(color=ft.Colors.with_opacity(0.96, ft.Colors.WHITE))))
    elif listening:
        top_x, top_y = _point(0, _R)
        shapes.append(cv.Circle(
            x=top_x, y=top_y, radius=6,
            paint=Paint(color=ft.Colors.with_opacity(0.55, p["text_dim"]),
                        style=PaintingStyle.STROKE, stroke_width=2),
        ))

    canvas = cv.Canvas(width=DIAL_WIDTH, height=DIAL_HEIGHT, shapes=shapes)
    overlay = ft.Container(
        left=0, right=0, top=readout_top,
        alignment=ft.Alignment(0, 0),
        content=center,
    )
    return ft.Stack(width=DIAL_WIDTH, height=DIAL_HEIGHT, controls=[canvas, overlay])
