"""我的：一加 12 手机视口优先的个人中心

从上到下：
  1. 渐变资料卡：头像（点按换头像）+ 昵称（点按改昵称）+ 登录状态 + 三项真实统计；
  2. 整宽绿色渐变主行动卡「开始调音」；
  3. 四宫格快捷入口：调音 / 节拍器 / 乐谱 / 参考音，彩色圆角图标；
  4. 「设置与偏好」：账号、参考音 A4、服务器，统一圆角列表；
  5. 暖色「调音小贴士」卡（点开看完整使用说明）+ 页脚版本 / GitHub 项目源码入口。

手机单列、显式宽度，不再用未受限的 ResponsiveRow（旧版在 377 逻辑宽的预览窗口里
会把卡片撑出屏幕）。主题切换仍只在 components/app_bar.py，这里只按 palette 取色。
"""

import flet as ft

from app.theme import (
    ACCENT,
    BAD,
    CHIP_ROW_SPACING,
    FONT_DISPLAY,
    WARN,
    chip_style,
    content_width,
    palette_of,
    selected_text,
)
from components.nav_dock import NAV_ITEMS
from core.constants import (
    APP_REPO,
    APP_VERSION,
    A4_OPTIONS,
    A4_STANDARD,
    AVATAR_CHOICES,
    HELP_TEXT,
    NICKNAME_MAX,
    ROUTE_TUNER,
)
from models.settings import SettingsState, settings_state
from models.state import SessionState, ThemeState, session_state, theme_state
from services import accounts, toast
from services.tuner import go

MINE_MAX_WIDTH = 460
A4_COL = {"xs": 4}              # 参考音候选：对话框里每行 3 个
AVATAR_COL = {"xs": 4}          # 头像候选：每行 3 个

# 图标配色：深色用亮色、浅色压深，保证两套主题都有对比度
_TONES = {
    "accent": (ACCENT, "#0F8A56"),
    "amber": (WARN, "#B45309"),
    "sky": ("#38BDF8", "#0284C7"),
    "violet": ("#A78BFA", "#7C3AED"),
}


def _tone(p: dict, name: str) -> str:
    dark, light = _TONES[name]
    return dark if p["is_dark"] else light


@ft.component
def MinePage():
    """零参入口（Router 用）"""
    return _Mine(theme_state, settings_state, session_state)


@ft.component
def _Mine(theme: ThemeState, settings: SettingsState, session: SessionState):
    p = palette_of(theme.name)
    page = ft.context.page
    home_w = min(content_width(page), MINE_MAX_WIDTH)

    return ft.Container(
        width=home_w,
        alignment=ft.Alignment(0, -1),
        content=ft.Column(
            width=home_w,
            spacing=12,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                _profile_hero(p, settings, session, page, width=home_w),
                _cta(p, page, width=home_w),
                _shortcuts(p, settings, page, width=home_w),
                ft.Container(height=3),
                _section_title(p, "设置与偏好", width=home_w),
                _settings_card(p, settings, session, page, width=home_w),
                _tip_card(p, width=home_w),
                _footer(p, width=home_w),
            ],
        ),
    )


# ============================================================
# 渐变资料卡：头像 + 昵称 + 登录状态 + 三项真实统计
# ============================================================
def _profile_hero(p: dict, settings: SettingsState, session: SessionState,
                  page, *, width: float) -> ft.Container:
    inner_w = width - 36
    ring = ft.Container(
        width=72, height=72,
        border_radius=ft.BorderRadius.all(36),
        gradient=ft.LinearGradient(
            begin=ft.Alignment.TOP_LEFT, end=ft.Alignment.BOTTOM_RIGHT,
            colors=[ACCENT, "#0EA5E9"],
        ),
        padding=ft.Padding.all(3),
        ink=True,
        tooltip="换头像",
        on_click=lambda e: _pick_avatar(page, p, settings),
        shadow=ft.BoxShadow(
            blur_radius=18, offset=ft.Offset(0, 6),
            color=ft.Colors.with_opacity(0.24, ACCENT),
        ),
        content=ft.Container(
            bgcolor=p["avatar_bg"],
            border_radius=ft.BorderRadius.all(33),
            alignment=ft.Alignment(0, 0),
            content=ft.Text(settings.avatar, size=31),
        ),
    )
    if session.signed_in():
        status, status_color = f"已登录 · {session.user}", p["sel_text"]
    else:
        status = "游客模式 · 本机使用"
        status_color = p["text_dim"]
    name_block = ft.Container(
        expand=True,
        ink=True,
        border_radius=ft.BorderRadius.all(14),
        padding=ft.Padding.symmetric(vertical=4, horizontal=4),
        tooltip="修改昵称",
        on_click=lambda e: _edit_nickname(page, p, settings),
        content=ft.Column(
            spacing=2, tight=True,
            controls=[
                ft.Text(settings.nickname, size=24, weight=ft.FontWeight.W_700,
                        color=p["text"], max_lines=1,
                        overflow=ft.TextOverflow.ELLIPSIS, no_wrap=True),
                ft.Text(status, size=11.5, weight=ft.FontWeight.W_500,
                        color=status_color, no_wrap=True,
                        overflow=ft.TextOverflow.ELLIPSIS),
            ],
        ),
    )
    edit_btn = ft.Container(
        width=34, height=34,
        border_radius=ft.BorderRadius.all(12),
        bgcolor=p["track_bg"],
        border=ft.Border.all(1, p["surface_border"]),
        alignment=ft.Alignment(0, 0),
        ink=True,
        tooltip="编辑个人资料",
        on_click=lambda e: _edit_nickname(page, p, settings),
        content=ft.Icon(ft.Icons.EDIT_ROUNDED, size=16, color=p["text_dim"]),
    )
    top = ft.Row(
        width=inner_w,
        spacing=12,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[ring, name_block, edit_btn],
    )

    stats_row = ft.Row(
        width=inner_w,
        spacing=0,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[
            _stat(p, "调音次数", str(settings.sessions)),
            _stat_divider(p),
            _stat(p, "调准次数", str(settings.in_tune_hits)),
            _stat_divider(p),
            _stat(p, "使用天数", str(settings.days_used())),
        ],
    )
    stats = ft.Container(
        width=inner_w,
        padding=ft.Padding.symmetric(vertical=10, horizontal=6),
        border_radius=ft.BorderRadius.all(18),
        bgcolor=p["track_bg"],
        border=ft.Border.all(1, p["surface_border"]),
        content=stats_row,
    )
    return ft.Container(
        width=width,
        padding=ft.Padding.all(18),
        border_radius=ft.BorderRadius.all(30),
        gradient=ft.LinearGradient(
            begin=ft.Alignment(-1, -1), end=ft.Alignment(1, 1),
            colors=p["hero_gradient"],
        ),
        border=ft.Border.all(1, p["surface_border"]),
        shadow=ft.BoxShadow(
            blur_radius=26, offset=ft.Offset(0, 10),
            color=ft.Colors.with_opacity(0.26 if p["is_dark"] else 0.08, "#000000"),
        ),
        content=ft.Column(
            width=inner_w,
            spacing=14,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[top, stats],
        ),
    )


def _stat(p: dict, label: str, value: str) -> ft.Container:
    return ft.Container(
        expand=1,
        alignment=ft.Alignment(0, 0),
        content=ft.Column(
            spacing=0, tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Text(value, size=22, weight=ft.FontWeight.W_700,
                        color=p["text"], height=27, text_align=ft.TextAlign.CENTER,
                        font_family=FONT_DISPLAY),
                ft.Text(label, size=10.5, color=p["text_dim"], no_wrap=True),
            ],
        ),
    )


def _stat_divider(p: dict) -> ft.Container:
    return ft.Container(width=1, height=28,
                        bgcolor=ft.Colors.with_opacity(0.16, p["text"]))


# ============================================================
# 主行动卡：整宽绿渐变，一点就回调音页
# ============================================================
def _cta(p: dict, page, *, width: float) -> ft.Container:
    ink = "#04231A"
    return ft.Container(
        key="mine_start_tuning",
        width=width,
        padding=ft.Padding.symmetric(vertical=13, horizontal=16),
        border_radius=ft.BorderRadius.all(26),
        gradient=ft.LinearGradient(
            begin=ft.Alignment(-1, 0), end=ft.Alignment(1, 0),
            colors=[ACCENT, "#2DD4BF"],
        ),
        ink=True,
        on_click=lambda e: go(page, ROUTE_TUNER, page.route),
        tooltip="去调音页，打开麦克风实时检测",
        shadow=ft.BoxShadow(
            blur_radius=20, offset=ft.Offset(0, 8),
            color=ft.Colors.with_opacity(0.30 if p["is_dark"] else 0.24, ACCENT),
        ),
        content=ft.Row(
            spacing=12,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Container(
                    width=42, height=42,
                    border_radius=ft.BorderRadius.all(14),
                    bgcolor=ft.Colors.with_opacity(0.16, ink),
                    alignment=ft.Alignment(0, 0),
                    content=ft.Icon(ft.Icons.MIC_ROUNDED, size=22, color=ink),
                ),
                ft.Column(
                    spacing=1, tight=True, expand=True,
                    controls=[
                        ft.Text("开始调音", size=17, weight=ft.FontWeight.W_700, color=ink),
                        ft.Text("打开麦克风，实时看音高与音分偏差",
                                size=11, color=ft.Colors.with_opacity(0.74, ink),
                                no_wrap=True, overflow=ft.TextOverflow.ELLIPSIS),
                    ],
                ),
                ft.Container(
                    width=34, height=34,
                    border_radius=ft.BorderRadius.all(17),
                    bgcolor=ft.Colors.with_opacity(0.14, ink),
                    alignment=ft.Alignment(0, 0),
                    content=ft.Icon(ft.Icons.ARROW_FORWARD_ROUNDED, size=20, color=ink),
                ),
            ],
        ),
    )


# ============================================================
# 快捷入口：彩色圆角图标四宫格
# ============================================================
def _shortcuts(p: dict, settings: SettingsState, page, *, width: float) -> ft.Container:
    tones = {"/": "accent", "/metronome": "amber", "/songs": "sky"}
    cells = [
        _shortcut(p, label, icon, desc, tones.get(route, "accent"),
                  lambda e, r=route: go(page, r, page.route))
        for route, label, icon, desc in NAV_ITEMS[:3]
    ]
    cells.append(_shortcut(
        p, "参考音", ft.Icons.GRAPHIC_EQ_ROUNDED, "选择参考音 A4", "violet",
        lambda e: _pick_a4(page, p, settings),
    ))
    return ft.Container(
        width=width,
        padding=ft.Padding.symmetric(vertical=8, horizontal=6),
        border_radius=ft.BorderRadius.all(24),
        bgcolor=p["surface"],
        border=ft.Border.all(1, p["surface_border"]),
        content=ft.Row(spacing=2, vertical_alignment=ft.CrossAxisAlignment.CENTER,
                       controls=cells),
    )


def _shortcut(p: dict, label: str, icon, tooltip: str, tone_name: str,
              on_click) -> ft.Container:
    tone = _tone(p, tone_name)
    return ft.Container(
        expand=1,
        ink=True,
        border_radius=ft.BorderRadius.all(18),
        padding=ft.Padding.symmetric(vertical=8, horizontal=2),
        tooltip=tooltip,
        on_click=on_click,
        content=ft.Column(
            spacing=5, tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Container(
                    width=38, height=38,
                    border_radius=ft.BorderRadius.all(13),
                    bgcolor=ft.Colors.with_opacity(0.15, tone),
                    border=ft.Border.all(1, ft.Colors.with_opacity(0.24, tone)),
                    alignment=ft.Alignment(0, 0),
                    content=ft.Icon(icon, size=21, color=tone),
                ),
                ft.Text(label, size=11.5, weight=ft.FontWeight.W_500,
                        color=p["text_dim"], no_wrap=True),
            ],
        ),
    )


# ============================================================
# 设置与偏好
# ============================================================
def _section_title(p: dict, title: str, *, width: float) -> ft.Container:
    return ft.Container(
        width=width,
        padding=ft.Padding.only(left=4),
        content=ft.Row(
            spacing=7,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Container(width=3, height=13, border_radius=ft.BorderRadius.all(2),
                             bgcolor=ACCENT),
                ft.Text(title, size=12, weight=ft.FontWeight.W_600, color=p["text_dim"]),
            ],
        ),
    )


def _settings_card(p: dict, settings: SettingsState, session: SessionState,
                   page, *, width: float) -> ft.Container:
    async def on_account_click(e):
        await _account_action(page, p, session, settings)

    rows = [
        _row(p, ft.Icons.ACCOUNT_CIRCLE_ROUNDED, "账号", _account_label(session),
             "sky", on_click=on_account_click),
        _row(p, ft.Icons.GRAPHIC_EQ_ROUNDED, "参考音 A4", f"{settings.a4:g} Hz",
             "accent", on_click=lambda e: _pick_a4(page, p, settings)),
        _row(p, ft.Icons.DNS_ROUNDED, "服务器", _host_label(settings.server),
             "violet", on_click=lambda e: _edit_server(page, p, settings)),
    ]
    controls: list[ft.Container] = []
    for i, row in enumerate(rows):
        if i:
            controls.append(ft.Container(height=1, margin=ft.Margin.symmetric(horizontal=8),
                                         bgcolor=p["line"]))
        controls.append(row)
    return ft.Container(
        width=width,
        padding=ft.Padding.symmetric(vertical=6, horizontal=6),
        border_radius=ft.BorderRadius.all(24),
        bgcolor=p["surface"],
        border=ft.Border.all(1, p["surface_border"]),
        content=ft.Column(spacing=0, tight=True, controls=controls),
    )


def _row(p: dict, icon, label: str, value: str = "", tone_name: str = "accent",
         on_click=None) -> ft.Container:
    """一行「彩色圆角图标 + 标题 + 右值 + 箭头」（可点的带水波）"""
    tappable = on_click is not None
    tone = _tone(p, tone_name)
    return ft.Container(
        padding=ft.Padding.symmetric(vertical=9, horizontal=6),
        border_radius=ft.BorderRadius.all(16),
        ink=tappable,
        tooltip=label if tappable else None,
        on_click=on_click,
        content=ft.Row(
            spacing=11,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Container(
                    width=36, height=36,
                    border_radius=ft.BorderRadius.all(12),
                    bgcolor=ft.Colors.with_opacity(0.14, tone),
                    border=ft.Border.all(1, ft.Colors.with_opacity(0.22, tone)),
                    alignment=ft.Alignment(0, 0),
                    content=ft.Icon(icon, size=18, color=tone),
                ),
                ft.Text(label, size=14, weight=ft.FontWeight.W_500,
                        color=p["text"], expand=True),
                ft.Text(value, size=12, color=p["text_dim"], no_wrap=True),
                ft.Icon(ft.Icons.CHEVRON_RIGHT_ROUNDED, size=17,
                        color=p["text_faint"], visible=tappable),
            ],
        ),
    )


def _tip_card(p: dict, *, width: float) -> ft.Container:
    fg = WARN if p["is_dark"] else "#B45309"
    return ft.Container(
        width=width,
        padding=ft.Padding.symmetric(vertical=13, horizontal=14),
        border_radius=ft.BorderRadius.all(24),
        bgcolor=ft.Colors.with_opacity(0.10, WARN),
        border=ft.Border.all(1, ft.Colors.with_opacity(0.28, WARN)),
        ink=True,
        tooltip="查看使用说明",
        on_click=lambda e: toast.info(HELP_TEXT, title="使用说明", duration=8.0),
        content=ft.Row(
            spacing=11,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Container(
                    width=38, height=38,
                    border_radius=ft.BorderRadius.all(13),
                    bgcolor=ft.Colors.with_opacity(0.16, WARN),
                    alignment=ft.Alignment(0, 0),
                    content=ft.Icon(ft.Icons.TIPS_AND_UPDATES_ROUNDED, size=20, color=fg),
                ),
                ft.Column(
                    spacing=1, tight=True, expand=True,
                    controls=[
                        ft.Text("调音小贴士", size=13.5, weight=ft.FontWeight.W_700, color=fg),
                        ft.Text("靠近麦克风轻拨单根弦，指针落进绿区就准了。",
                                size=11.5, color=p["text_dim"], max_lines=1,
                                overflow=ft.TextOverflow.ELLIPSIS, no_wrap=True),
                    ],
                ),
                ft.Icon(ft.Icons.CHEVRON_RIGHT_ROUNDED, size=18, color=fg),
            ],
        ),
    )


def _footer(p: dict, *, width: float) -> ft.Container:
    return ft.Container(
        width=width,
        padding=ft.Padding.symmetric(vertical=3),
        content=ft.Row(
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=7,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Text(f"吉他调音器 v{APP_VERSION}", size=10.5, color=p["text_faint"]),
                ft.Container(width=3, height=3, border_radius=ft.BorderRadius.all(2),
                             bgcolor=p["text_faint"]),
                ft.Container(
                    border_radius=ft.BorderRadius.all(9),
                    padding=ft.Padding.symmetric(vertical=4, horizontal=6),
                    ink=True,
                    tooltip="打开项目地址",
                    on_click=_open_repo,
                    content=ft.Row(
                        spacing=4, tight=True,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.Icon(ft.Icons.CODE_ROUNDED, size=13, color=p["text_dim"]),
                            ft.Text("GitHub 项目源码", size=10.5, color=p["text_dim"]),
                            ft.Icon(ft.Icons.OPEN_IN_NEW_ROUNDED, size=12, color=p["text_dim"]),
                        ],
                    ),
                ),
            ],
        ),
    )


# ============================================================
# 对话框：改昵称 / 换头像 / 换参考音 / 服务器
# ============================================================
def _edit_nickname(page, p: dict, settings: SettingsState):
    field = ft.TextField(
        value=settings.nickname,
        max_length=NICKNAME_MAX,
        autofocus=True,
        text_size=14,
        dense=True,
        border=ft.OutlineInputBorder(
            side=ft.BorderSide(1, p["chip_border"]),
            border_radius=ft.BorderRadius.all(12),
        ),
        bgcolor=p["chip_bg"],
        on_submit=lambda e: _save_nickname(page, settings, field.value),
    )

    def save(e=None):
        _save_nickname(page, settings, field.value)

    page.show_dialog(ft.AlertDialog(
        title=ft.Text("修改昵称", size=16),
        content=field,
        actions=[
            ft.TextButton("取消", on_click=lambda e: page.pop_dialog()),
            ft.Button("保存", on_click=save),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    ))


def _save_nickname(page, settings: SettingsState, value: str):
    settings.set_nickname(value)        # 空值会被退回默认昵称
    page.pop_dialog()


def _host_label(url: str) -> str:
    """服务器行右侧的值：去掉协议头，太长就截断（完整地址在对话框里看）"""
    host = (url or "").replace("http://", "").replace("https://", "").rstrip("/")
    return host if len(host) <= 24 else f"{host[:22]}…"


def _edit_server(page, p: dict, settings: SettingsState):
    """改后端地址：默认连本机 9000，手机跑就填电脑的局域网 IP"""
    field = ft.TextField(
        value=settings.server,
        hint_text="http://192.168.1.10:9000",
        text_size=14,
        dense=True,
        border=ft.OutlineInputBorder(
            side=ft.BorderSide(1, p["chip_border"]),
            border_radius=ft.BorderRadius.all(12),
        ),
        bgcolor=p["chip_bg"],
        on_submit=lambda e: _save_server(page, settings, field.value),
    )

    def save(e=None):
        _save_server(page, settings, field.value)

    page.show_dialog(ft.AlertDialog(
        title=ft.Text("服务器地址", size=16),
        content=ft.Column(
            spacing=10, tight=True,
            controls=[
                field,
                ft.Text("登录/注册连的就是这台服务器。手机上跑要填电脑的局域网地址"
                        "（如 http://192.168.1.10:9000），留空回默认。",
                        size=11, color=p["text_faint"]),
            ],
        ),
        actions=[
            ft.TextButton("取消", on_click=lambda e: page.pop_dialog()),
            ft.Button("保存", on_click=save),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    ))


def _save_server(page, settings: SettingsState, value: str):
    settings.set_server(value)          # 空值/缺协议头都在 set_server 里归一化
    page.pop_dialog()


def _pick_avatar(page, p: dict, settings: SettingsState):
    def pick(e, emoji: str):
        settings.set_avatar(emoji)
        page.pop_dialog()

    options = [
        ft.Container(
            col=AVATAR_COL,
            alignment=ft.Alignment(0, 0),
            padding=ft.Padding.symmetric(vertical=10, horizontal=6),
            border_radius=ft.BorderRadius.all(16),
            ink=True,
            on_click=lambda e, m=emoji: pick(e, m),
            **chip_style(p, emoji == settings.avatar),
            content=ft.Text(emoji, size=26),
        )
        for emoji in AVATAR_CHOICES
    ]
    page.show_dialog(ft.AlertDialog(
        title=ft.Text("选择头像", size=16),
        content=ft.ResponsiveRow(spacing=8, run_spacing=8, controls=options),
        actions=[ft.TextButton("取消", on_click=lambda e: page.pop_dialog())],
        actions_alignment=ft.MainAxisAlignment.END,
    ))


def _pick_a4(page, p: dict, settings: SettingsState):
    def pick(e, value: float):
        settings.set_a4(value)
        page.pop_dialog()

    options = [
        ft.Container(
            col=A4_COL,
            alignment=ft.Alignment(0, 0),
            padding=ft.Padding.symmetric(vertical=8, horizontal=4),
            border_radius=ft.BorderRadius.all(16),
            ink=True,
            on_click=lambda e, v=value: pick(e, v),
            **chip_style(p, abs(value - settings.a4) < 0.01),
            content=ft.Column(
                spacing=0, tight=True,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Text(f"{value:g}", size=14,
                            weight=ft.FontWeight.W_700 if abs(value - settings.a4) < 0.01
                            else ft.FontWeight.W_400,
                            color=selected_text(p, abs(value - settings.a4) < 0.01)),
                    ft.Text("标准" if abs(value - A4_STANDARD) < 0.01 else "Hz",
                            size=9, color=p["text_faint"]),
                ],
            ),
        )
        for value in A4_OPTIONS
    ]
    page.show_dialog(ft.AlertDialog(
        title=ft.Text("参考音 A4", size=16),
        content=ft.Column(
            spacing=12, tight=True,
            controls=[
                ft.ResponsiveRow(spacing=CHIP_ROW_SPACING, run_spacing=CHIP_ROW_SPACING,
                                 controls=options),
                ft.Text("调音时按这个 A4 换算每根弦的目标频率：440 Hz 是标准音高，"
                        "442/435 给合奏，432/415 用于老录音与古典音高。",
                        size=11, color=p["text_faint"]),
            ],
        ),
        actions=[ft.TextButton("取消", on_click=lambda e: page.pop_dialog())],
        actions_alignment=ft.MainAxisAlignment.END,
    ))


# ============================================================
# 账号：状态行 / 退出登录 / 去登录
# ============================================================
def _account_label(session: SessionState) -> str:
    """账号行右侧的值：登录了显示用户名，游客显示「游客」"""
    if session.signed_in():
        return session.user
    return "游客" if session.guest else "未登录"


async def _account_action(page, p: dict, session: SessionState, settings: SettingsState):
    """点账号行：登录过 → 问一句再退出；游客 → 回登录页"""
    if not session.signed_in():
        await accounts.back_to_login()   # 只清游客身份 → 根组件换成登录页
        return

    async def confirm(e=None):
        page.pop_dialog()
        await accounts.sign_out()        # 登录态 + 昵称/头像一起回默认

    page.show_dialog(ft.AlertDialog(
        title=ft.Text("退出登录", size=16),
        content=ft.Text(
            "退出后要重新登录才能同步账号资料；调音与乐谱不受影响。",
            size=13, color=p["text_dim"],
        ),
        actions=[
            ft.TextButton("取消", on_click=lambda e: page.pop_dialog()),
            ft.Button("退出", bgcolor=BAD, color=ft.Colors.WHITE, on_click=confirm),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    ))


async def _open_repo(e):
    """打开项目地址：0.90 起 page.launch_url 废弃，改用 UrlLauncher（协程，必须 await）"""
    await ft.UrlLauncher().launch_url(APP_REPO)
