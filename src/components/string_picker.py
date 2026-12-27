"""六弦选择器：3 列 × 2 行的大号触控卡片

替代旧版「两列圆形弦钮围着装饰琴头」的版式：每根弦一张可点的圆角卡片，
直接写清音名、弦号和目标频率。自动模式高亮正在识别到的那根；
精准模式高亮锁定的目标，点任意一张卡片即可切换目标弦。
"""

import flet as ft

from app.theme import ACCENT, item_style, selected_text

BASE_HEIGHT = 50
BASE_GAP = 8
COLUMNS = 3


def string_picker(
    p: dict,
    strings: dict[str, float],
    numbers: dict[str, int],
    *,
    active: str | None,
    on_pick,
    width: float | None = None,
) -> ft.Column:
    notes = tuple(strings)
    rows = [
        ft.Row(
            spacing=BASE_GAP,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                _chip(p, note, numbers[note], strings[note],
                      selected=note == active, on_pick=on_pick)
                for note in notes[i:i + COLUMNS]
            ],
        )
        for i in range(0, len(notes), COLUMNS)
    ]
    return ft.Column(
        width=width,
        spacing=BASE_GAP,
        tight=True,
        horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        controls=rows,
    )


def _chip(p: dict, note: str, number: int, freq: float, *,
          selected: bool, on_pick) -> ft.Container:
    fg = selected_text(p, selected)
    faint_fg = ft.Colors.with_opacity(0.78, fg)
    # 未选中的卡片给一点淡淡的实底，和卡片背景拉开层次 —— 一眼看出这是六个可点的按钮；
    # 选中仍用项目统一的绿色淡底 + 绿描边。
    style = item_style(p, selected) if selected else dict(
        bgcolor=ft.Colors.with_opacity(0.055, p["text"]),
        border=ft.Border.all(1, ft.Colors.with_opacity(0.055, p["text"])),
    )
    return ft.Container(
        key=f"str_pick_{number}",
        expand=1,
        height=BASE_HEIGHT,
        border_radius=ft.BorderRadius.all(15),
        alignment=ft.Alignment(0, 0),
        animate=ft.Animation(200, ft.AnimationCurve.EASE_OUT),
        ink=True,
        tooltip=f"{number} 弦 {note} · 目标 {freq:.2f} Hz（点一下锁定这根弦）",
        on_click=lambda e, n=note: on_pick(n),
        **style,
        content=ft.Column(
            spacing=0,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Row(
                    spacing=5,
                    tight=True,
                    alignment=ft.MainAxisAlignment.CENTER,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.Text(note, size=17, weight=ft.FontWeight.W_700,
                                color=fg, no_wrap=True),
                        ft.Container(
                            padding=ft.Padding.symmetric(horizontal=5, vertical=1),
                            border_radius=ft.BorderRadius.all(6),
                            bgcolor=(ft.Colors.with_opacity(0.16, ACCENT) if selected
                                     else p["track_bg"]),
                            content=ft.Text(f"{number}弦", size=9, no_wrap=True,
                                            weight=ft.FontWeight.W_600,
                                            color=fg if selected else p["text_dim"]),
                        ),
                    ],
                ),
                ft.Text(f"{freq:.2f} Hz", size=10, color=faint_fg, no_wrap=True),
            ],
        ),
    )
