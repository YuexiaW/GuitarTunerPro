"""首页主操作按钮：一个位置、两种状态

未监听：整宽绿色渐变主按钮「开始调音」；
监听中：同一个位置变成次要样式的「停止调音」。
状态由 tuner_state.running 驱动，避免旧版两个并排小按钮里总有一个是多余/误导的。
"""

import flet as ft

from app.theme import ACCENT

HEIGHT = 54


def tuner_action(p: dict, *, running: bool, on_start, on_stop,
                 width: float | None = None) -> ft.Container:
    if running:
        return ft.Container(
            key="stop_btn",
            width=width,
            height=HEIGHT,
            border_radius=ft.BorderRadius.all(HEIGHT / 2),
            alignment=ft.Alignment(0, 0),
            animate=ft.Animation(200, ft.AnimationCurve.EASE_OUT),
            ink=True,
            on_click=on_stop,
            tooltip="停止监听麦克风",
            bgcolor=p["surface"],
            border=ft.Border.all(1, ft.Colors.with_opacity(0.18, p["text"])),
            content=ft.Row(
                spacing=8,
                tight=True,
                alignment=ft.MainAxisAlignment.CENTER,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Icon(ft.Icons.STOP_ROUNDED, size=20, color=p["text"]),
                    ft.Text("停止调音", size=16, weight=ft.FontWeight.W_600, color=p["text"]),
                ],
            ),
        )

    return ft.Container(
        key="start_btn",
        width=width,
        height=HEIGHT,
        border_radius=ft.BorderRadius.all(HEIGHT / 2),
        alignment=ft.Alignment(0, 0),
        animate=ft.Animation(200, ft.AnimationCurve.EASE_OUT),
        ink=True,
        on_click=on_start,
        tooltip="打开麦克风，开始实时调音",
        gradient=ft.LinearGradient(
            begin=ft.Alignment(-1, 0), end=ft.Alignment(1, 0),
            colors=[ACCENT, "#2DD4BF"],
        ),
        shadow=ft.BoxShadow(
            blur_radius=20, offset=ft.Offset(0, 8),
            color=ft.Colors.with_opacity(0.30 if p["is_dark"] else 0.24, ACCENT),
        ),
        content=ft.Row(
            spacing=8,
            tight=True,
            alignment=ft.MainAxisAlignment.CENTER,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.MIC_ROUNDED, size=21, color="#04231A"),
                ft.Text("开始调音", size=16, weight=ft.FontWeight.W_700, color="#04231A"),
            ],
        ),
    )
