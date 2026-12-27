"""识别模式切换：自动识别 / 精准识别（整宽分段控件）

它决定下面那排弦钮怎么工作：
  自动识别：不用选弦 —— 按测到的频率自己找最近的那根；
  精准识别：先认准一根弦 —— 偏差只相对它算（点弦钮也会自动切到精准）。

旧版是两片居中的小胶囊；新版把它做成等宽的整条分段控件，选中项实心绿，
在手机窄屏上更好点、也一眼能看出现在是哪种模式。
"""

import flet as ft

from app.theme import ACCENT
from core.constants import MODE_AUTO, MODE_PRECISE

HEIGHT = 44
INNER_HEIGHT = 36

_OPTIONS = (
    (MODE_AUTO, "自动识别", ft.Icons.AUTO_AWESOME_ROUNDED, "不用选弦，自己识别你在拨哪根"),
    (MODE_PRECISE, "精准识别", ft.Icons.CENTER_FOCUS_STRONG_ROUNDED, "先认准一根弦，偏差只相对它算"),
)


def mode_switch(p: dict, *, mode: str, on_pick, width: float | None = None) -> ft.Container:
    """整宽分段控件；on_pick(mode) 交给 services.tuner.set_mode 处理。"""
    return ft.Container(
        width=width,
        height=HEIGHT,
        border_radius=ft.BorderRadius.all(16),
        padding=4,
        bgcolor=p["track_bg"],
        border=ft.Border.all(1, p["surface_border"]),
        content=ft.Row(
            spacing=4,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                _option(p, key, label, icon, tip,
                        selected=key == mode, on_pick=on_pick)
                for key, label, icon, tip in _OPTIONS
            ],
        ),
    )


def _option(p: dict, key: str, label: str, icon, tip: str, *,
            selected: bool, on_pick) -> ft.Container:
    """一片选项：选中 = 绿渐变实心胶囊 + 深色粗体字；未选中只留文字/图标。"""
    fg = "#04231A" if selected else p["text_dim"]
    common = dict(
        key=f"mode_{key}",
        expand=1,
        height=INNER_HEIGHT,
        border_radius=ft.BorderRadius.all(12),
        alignment=ft.Alignment(0, 0),
        animate=ft.Animation(200, ft.AnimationCurve.EASE_OUT),
        ink=True,
        tooltip=tip,
        on_click=lambda e, k=key: on_pick(k),
        content=ft.Row(
            spacing=6,
            tight=True,
            alignment=ft.MainAxisAlignment.CENTER,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(icon, size=16, color=fg),
                ft.Text(label, size=13, no_wrap=True,
                        weight=ft.FontWeight.W_700 if selected else ft.FontWeight.W_500,
                        color=fg),
            ],
        ),
    )
    if selected:
        return ft.Container(
            gradient=ft.LinearGradient(
                begin=ft.Alignment(-1, 0), end=ft.Alignment(1, 0),
                colors=[ACCENT, "#2DD4BF"],
            ),
            shadow=ft.BoxShadow(
                blur_radius=14, offset=ft.Offset(0, 4),
                color=ft.Colors.with_opacity(0.24, ACCENT),
            ),
            **common,
        )
    return ft.Container(bgcolor=ft.Colors.TRANSPARENT, **common)
