"""顶部居中提示宿主（全局消息：info / success / warn / error）

放在根 View 的 Stack 最上层：订阅 models.state.toast_state，按类型渲染带色彩的圆角卡片，
固定在页面顶部居中，多条时纵向堆叠（最新在最上），自动消失或点 × 关闭。
"""

import flet as ft

from app.theme import ACCENT, BAD, WARN, content_width, palette_of
from models.state import ToastState, ThemeState, toast_state, theme_state
from services import toast

MAX_WIDTH = 430

_TONES = {
    # kind: (icon, dark-theme color, light-theme color)
    "info": (ft.Icons.INFO_ROUNDED, "#38BDF8", "#0284C7"),
    "success": (ft.Icons.CHECK_CIRCLE_ROUNDED, ACCENT, "#0F8A56"),
    "warn": (ft.Icons.WARNING_AMBER_ROUNDED, WARN, "#B45309"),
    "error": (ft.Icons.ERROR_ROUNDED, BAD, "#DC2626"),
}


@ft.component
def TopToastHost():
    """零参入口，直接放进任意根 Stack 的最后一项即可。"""
    return _TopToast(theme_state, toast_state)


@ft.component
def _TopToast(theme: ThemeState, state: ToastState):
    p = palette_of(theme.name)
    page = ft.context.page
    width = min(content_width(page), MAX_WIDTH)
    items = state.items
    return ft.Container(
        left=0, right=0, top=0,
        padding=ft.Padding.only(top=10),
        alignment=ft.Alignment(0, -1),
        visible=bool(items),
        content=ft.Column(
            spacing=8,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[_toast_card(p, item, width) for item in reversed(items)],
        ),
    )


def _toast_card(p: dict, item: dict, width: float) -> ft.Container:
    icon, dark_tone, light_tone = _TONES.get(item["kind"], _TONES["info"])
    tone = dark_tone if p["is_dark"] else light_tone
    return ft.Container(
        key=f"toast_{item['id']}",
        width=width,
        padding=ft.Padding.symmetric(vertical=12, horizontal=12),
        border_radius=ft.BorderRadius.all(20),
        bgcolor=p["surface"],
        border=ft.Border.all(1, ft.Colors.with_opacity(0.42, dark_tone)),
        shadow=ft.BoxShadow(
            blur_radius=24, offset=ft.Offset(0, 8),
            color=ft.Colors.with_opacity(0.30 if p["is_dark"] else 0.18, dark_tone),
        ),
        content=ft.Row(
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.START,
            controls=[
                ft.Container(
                    width=38, height=38,
                    border_radius=ft.BorderRadius.all(13),
                    bgcolor=ft.Colors.with_opacity(0.16, dark_tone),
                    border=ft.Border.all(1, ft.Colors.with_opacity(0.28, dark_tone)),
                    alignment=ft.Alignment(0, 0),
                    content=ft.Icon(icon, size=21, color=tone),
                ),
                ft.Column(
                    spacing=1, tight=True, expand=True,
                    controls=[
                        ft.Text(item["title"], size=13.5, weight=ft.FontWeight.W_700,
                                color=tone, no_wrap=True),
                        ft.Text(item["message"], size=12.5, color=p["text"]),
                    ],
                ),
                ft.Container(
                    width=28, height=28,
                    border_radius=ft.BorderRadius.all(10),
                    alignment=ft.Alignment(0, 0),
                    ink=True,
                    tooltip="关闭提示",
                    on_click=lambda e, tid=item["id"]: toast.dismiss(tid),
                    content=ft.Icon(ft.Icons.CLOSE_ROUNDED, size=15, color=p["text_faint"]),
                ),
            ],
        ),
    )
