"""登录页（后端账号）—— 手机优先的渐变品牌卡 + 表单卡

进应用的第一屏：既没登录也没选「游客」时，根组件只挂这一页（门在 app/app.py 的 _Root）。
账号在服务器上（services/accounts.py → services/api.py），登录/注册走
``/v1/app/auth/*``；本机只存令牌（凭据存储）。连不上服务器时给一句人话，
「先逛逛」照样能进应用调音看乐谱。

版式：
  渐变底 + 模糊光斑（同全局壳）
  单列居中、限宽 430（手机约 365）：上方是渐变的品牌/卖点卡，
  下方是实底表单卡（整宽登录/注册分段控件、输入框、渐变主按钮、游客入口、服务器提示）。
  手机竖屏完整居中；注册多一个确认密码也无需横向滚动。

订阅靠参数：LoginPage 零参入口，把 theme_state 传给内层；登录成功后 accounts 改
session_state，根组件重建整棵树，本页卸载，所以这里不订阅登录态。
"""

import flet as ft

from app.theme import ACCENT, BAD, blobs, content_width, palette_of
from components.top_toast import TopToastHost
from core.constants import (
    APP_NAME,
    AUTH_PASSWORD_MIN,
    AUTH_USERNAME_MAX,
    AUTH_USERNAME_MIN,
    DEFAULT_AVATAR,
)
from models.state import ThemeState, theme_state
from services import accounts

LOGIN_MAX_WIDTH = 430
CARD_RADIUS = 28
FIELD_RADIUS = 15
INK = "#04231A"


@ft.component
def LoginPage():
    """零参入口（Router 用）"""
    return _Login(theme_state)


@ft.component
def _Login(theme: ThemeState):
    p = palette_of(theme.name)
    page = ft.context.page
    home_w = min(content_width(page), LOGIN_MAX_WIDTH)

    # 这些只活在这一页：用 use_state，不新增全局 observable
    mode, set_mode = ft.use_state("login")        # "login" / "register"
    username, set_username = ft.use_state("")
    password, set_password = ft.use_state("")
    confirm, set_confirm = ft.use_state("")
    error, set_error = ft.use_state("")
    busy, set_busy = ft.use_state(False)          # 请求在路上：按钮锁一下

    login_mode = mode == "login"
    endpoint = accounts.server()

    # ---------- 动作（沿用原有业务逻辑） ----------
    def switch(target: str):
        """登录 / 注册切换：清空密码与报错，用户名留着"""
        if busy or target == mode:
            return
        set_mode(target)
        set_password("")
        set_confirm("")
        set_error("")

    def edited(setter):
        def handler(e):
            setter(e.control.value)
            if error:
                set_error("")
        return handler

    async def submit(e=None):
        if busy:
            return
        if not login_mode and password != confirm:
            set_error("两次输入的密码不一样")
            return
        set_error("")
        set_busy(True)
        try:
            if login_mode:
                ok, message, account = await accounts.login(username, password)
            else:
                ok, message, account = await accounts.register(username, password)
        finally:
            set_busy(False)
        if not ok or account is None:
            set_error(message)
            return
        # 成功后 session_state 已改 → 根组件的门打开，本页卸载

    async def enter_as_guest(e=None):
        if busy:
            return
        await accounts.enter_guest()

    # ---------- 表单内部宽度 ----------
    inner_w = home_w - 36          # 表单卡左右各 18
    hero_inner_w = home_w - 32     # 品牌卡左右各 16

    def field(*, value, on_change, hint, icon, secret=False) -> ft.TextField:
        field_bg = "#0F1824" if p["is_dark"] else "#F5F8FA"
        border_default = (ft.Colors.with_opacity(0.14, ft.Colors.WHITE)
                          if p["is_dark"] else ft.Colors.with_opacity(0.10, ft.Colors.BLACK))
        return ft.TextField(
            width=inner_w,
            value=value,
            on_change=on_change,
            hint_text=hint,
            hint_style=ft.TextStyle(size=13, color=p["text_faint"]),
            prefix_icon=icon,
            password=secret,
            can_reveal_password=secret,
            text_size=14,
            color=p["text"],
            cursor_color=ACCENT,
            dense=True,
            border={
                ft.ControlState.DEFAULT: ft.OutlineInputBorder(
                    side=ft.BorderSide(1, border_default),
                    border_radius=ft.BorderRadius.all(FIELD_RADIUS),
                ),
                ft.ControlState.FOCUSED: ft.OutlineInputBorder(
                    side=ft.BorderSide(1.5, p["sel_text"]),
                    border_radius=ft.BorderRadius.all(FIELD_RADIUS),
                ),
            },
            bgcolor=field_bg,
            content_padding=ft.Padding.symmetric(vertical=13, horizontal=8),
            on_submit=submit,
        )

    def tab(label: str, icon, target: str) -> ft.Container:
        on = mode == target
        fg = INK if on else p["text_dim"]
        common = dict(
            expand=True,
            height=38,
            alignment=ft.Alignment(0, 0),
            border_radius=ft.BorderRadius.all(13),
            ink=True,
            animate=ft.Animation(180, ft.AnimationCurve.EASE_OUT),
            on_click=lambda e, t=target: switch(t),
            content=ft.Row(
                spacing=6, tight=True,
                alignment=ft.MainAxisAlignment.CENTER,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Icon(icon, size=17, color=fg),
                    ft.Text(label, size=13.5,
                            weight=ft.FontWeight.W_700 if on else ft.FontWeight.W_500,
                            color=fg, no_wrap=True),
                ],
            ),
        )
        if on:
            return ft.Container(
                gradient=ft.LinearGradient(
                    begin=ft.Alignment(-1, 0), end=ft.Alignment(1, 0),
                    colors=[ACCENT, "#2DD4BF"],
                ),
                shadow=ft.BoxShadow(
                    blur_radius=14, offset=ft.Offset(0, 4),
                    color=ft.Colors.with_opacity(0.22, ACCENT),
                ),
                **common,
            )
        return ft.Container(bgcolor=ft.Colors.TRANSPARENT, **common)

    tabs = ft.Container(
        width=inner_w,
        height=46,
        padding=4,
        border_radius=ft.BorderRadius.all(17),
        bgcolor=p["track_bg"],
        border=ft.Border.all(1, p["surface_border"]),
        content=ft.Row(
            spacing=4,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                tab("登录", ft.Icons.LOGIN_ROUNDED, "login"),
                tab("注册", ft.Icons.PERSON_ADD_ROUNDED, "register"),
            ],
        ),
    )
    heading = ft.Column(
        spacing=2, tight=True,
        horizontal_alignment=ft.CrossAxisAlignment.START,
        controls=[
            ft.Text("欢迎回来" if login_mode else "创建账号",
                    size=23, weight=ft.FontWeight.W_700, color=p["text"]),
            ft.Text("登录后同步资料，换台设备也能接着用" if login_mode
                    else "注册后自动登录，昵称和偏好跟着账号走",
                    size=11.5, color=p["text_dim"]),
        ],
    )

    bad_fg = BAD if p["is_dark"] else "#DC2626"
    error_box = ft.Container(
        width=inner_w,
        padding=ft.Padding.symmetric(vertical=9, horizontal=11),
        border_radius=ft.BorderRadius.all(12),
        bgcolor=ft.Colors.with_opacity(0.12, BAD),
        border=ft.Border.all(1, ft.Colors.with_opacity(0.30, BAD)),
        content=ft.Row(
            spacing=7,
            vertical_alignment=ft.CrossAxisAlignment.START,
            controls=[
                ft.Icon(ft.Icons.ERROR_OUTLINE_ROUNDED, size=16, color=bad_fg),
                ft.Text(error, size=11.5, color=bad_fg, expand=True),
            ],
        ),
    ) if error else ft.Container(height=0)

    submit_label = (("登录中…" if busy else "登录") if login_mode
                    else ("注册中…" if busy else "注册并进入"))
    submit_btn = ft.Container(
        key="login_submit",
        width=inner_w,
        height=52,
        border_radius=ft.BorderRadius.all(26),
        alignment=ft.Alignment(0, 0),
        animate=ft.Animation(180, ft.AnimationCurve.EASE_OUT),
        opacity=0.72 if busy else 1.0,
        ink=not busy,
        on_click=submit,
        gradient=ft.LinearGradient(
            begin=ft.Alignment(-1, 0), end=ft.Alignment(1, 0),
            colors=[ACCENT, "#2DD4BF"],
        ),
        shadow=ft.BoxShadow(
            blur_radius=20, offset=ft.Offset(0, 8),
            color=ft.Colors.with_opacity(0.28 if p["is_dark"] else 0.22, ACCENT),
        ),
        content=ft.Row(
            spacing=8, tight=True,
            alignment=ft.MainAxisAlignment.CENTER,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                (ft.ProgressRing(width=18, height=18, stroke_width=2.4, color=INK)
                 if busy else
                 ft.Icon(ft.Icons.LOGIN_ROUNDED if login_mode
                         else ft.Icons.ROCKET_LAUNCH_ROUNDED,
                         size=20, color=INK)),
                ft.Text(submit_label, size=16, weight=ft.FontWeight.W_700, color=INK),
            ],
        ),
    )
    divider = ft.Row(
        width=inner_w,
        spacing=8,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[
            ft.Container(height=1, expand=True, bgcolor=p["line"]),
            ft.Text("或", size=10.5, color=p["text_faint"]),
            ft.Container(height=1, expand=True, bgcolor=p["line"]),
        ],
    )
    guest_btn = ft.Container(
        key="login_guest",
        width=inner_w,
        height=46,
        border_radius=ft.BorderRadius.all(16),
        bgcolor=ft.Colors.TRANSPARENT,
        border=ft.Border.all(1, p["chip_border"]),
        alignment=ft.Alignment(0, 0),
        ink=not busy,
        tooltip="不登录也能调音、用节拍器和看乐谱",
        on_click=enter_as_guest,
        content=ft.Row(
            spacing=7, tight=True,
            alignment=ft.MainAxisAlignment.CENTER,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.EXPLORE_ROUNDED, size=18, color=p["sel_text"]),
                ft.Text("先逛逛，不登录", size=13.5, weight=ft.FontWeight.W_600,
                        color=p["text_dim"], no_wrap=True),
            ],
        ),
    )
    server_info = ft.Column(
        spacing=2, tight=True,
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[
            ft.Row(
                spacing=5, tight=True,
                alignment=ft.MainAxisAlignment.CENTER,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Icon(ft.Icons.DNS_OUTLINED, size=12, color=p["text_faint"]),
                    ft.Text(f"服务器 · {endpoint}", size=10.5, color=p["text_faint"]),
                ],
            ),
            ft.Text("游客也能使用 · 地址可在「我的 → 服务器」修改",
                    size=10, color=p["text_faint"], text_align=ft.TextAlign.CENTER),
        ],
    )
    fields_column = ft.Column(
        width=inner_w,
        spacing=10,
        tight=True,
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[
            field(value=username, on_change=edited(set_username),
                  hint=f"用户名（{AUTH_USERNAME_MIN}~{AUTH_USERNAME_MAX} 个字）",
                  icon=ft.Icons.PERSON_OUTLINE_ROUNDED),
            field(value=password, on_change=edited(set_password),
                  hint=f"密码（至少 {AUTH_PASSWORD_MIN} 位，含字母数字）",
                  icon=ft.Icons.LOCK_OUTLINE_ROUNDED, secret=True),
            *([] if login_mode else [
                field(value=confirm, on_change=edited(set_confirm),
                      hint="再输一次密码",
                      icon=ft.Icons.LOCK_RESET_ROUNDED, secret=True),
            ]),
        ],
    )
    form_card = ft.Container(
        width=home_w,
        padding=ft.Padding.symmetric(vertical=17, horizontal=18),
        border_radius=ft.BorderRadius.all(CARD_RADIUS),
        bgcolor=p["surface"],
        border=ft.Border.all(1, p["surface_border"]),
        shadow=ft.BoxShadow(
            blur_radius=24, offset=ft.Offset(0, 9),
            color=ft.Colors.with_opacity(0.24 if p["is_dark"] else 0.08, "#000000"),
        ),
        content=ft.Column(
            spacing=0,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                tabs,
                ft.Container(height=13),
                ft.Container(width=inner_w, alignment=ft.Alignment(-1, 0), content=heading),
                ft.Container(height=13),
                fields_column,
                *([ft.Container(height=10), error_box] if error else []),
                ft.Container(height=14),
                submit_btn,
                ft.Container(height=9),
                divider,
                ft.Container(height=9),
                guest_btn,
                ft.Container(height=11),
                server_info,
            ],
        ),
    )

    return ft.View(
        route="/login",
        padding=0,
        spacing=0,
        bgcolor=ft.Colors.TRANSPARENT,
        decoration=ft.BoxDecoration(
            gradient=ft.LinearGradient(
                begin=ft.Alignment(-1, -1), end=ft.Alignment(1, 1),
                colors=p["gradient"],
            )
        ),
        controls=[
            ft.Stack(
                expand=True,
                controls=[
                    *blobs(p),
                    ft.Container(
                        left=0, right=0, top=0, bottom=0,
                        content=ft.Column(
                            expand=True,
                            scroll=ft.ScrollMode.AUTO,
                            alignment=ft.MainAxisAlignment.CENTER,
                            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                            spacing=0,
                            controls=[
                                ft.Container(
                                    width=home_w,
                                    padding=ft.Padding.symmetric(vertical=18),
                                    content=ft.Column(
                                        width=home_w,
                                        spacing=14,
                                        tight=True,
                                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                                        controls=[
                                            _brand_hero(p, width=home_w, inner_w=hero_inner_w),
                                            form_card,
                                        ],
                                    ),
                                ),
                            ],
                        ),
                    ),
                    TopToastHost(),
                ],
            ),
        ],
    )


# ============================================================
# 渐变品牌卡：logo / 标题 / 标语 / 三个彩色卖点胶囊
# ============================================================
def _brand_hero(p: dict, *, width: float, inner_w: float) -> ft.Container:
    logo = ft.Container(
        width=68, height=68,
        border_radius=ft.BorderRadius.all(22),
        gradient=ft.LinearGradient(
            begin=ft.Alignment.TOP_LEFT, end=ft.Alignment.BOTTOM_RIGHT,
            colors=[ACCENT, "#0EA5E9"],
        ),
        border=ft.Border.all(1, ft.Colors.with_opacity(0.28, ft.Colors.WHITE)),
        alignment=ft.Alignment(0, 0),
        shadow=ft.BoxShadow(
            blur_radius=22, offset=ft.Offset(0, 8),
            color=ft.Colors.with_opacity(0.28, ACCENT),
        ),
        content=ft.Text(DEFAULT_AVATAR, size=34),
    )
    features = (
        (ft.Icons.GRAPHIC_EQ_ROUNDED, "实时调音"),
        (ft.Icons.LIBRARY_MUSIC_ROUNDED, "219 首乐谱"),
        (ft.Icons.NOTIFICATIONS_ACTIVE_ROUNDED, "准音提醒"),
    )
    chips = ft.Row(
        width=inner_w,
        spacing=6,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[
            ft.Container(
                expand=True,
                height=30,
                border_radius=ft.BorderRadius.all(11),
                bgcolor=p["track_bg"],
                border=ft.Border.all(1, p["surface_border"]),
                alignment=ft.Alignment(0, 0),
                content=ft.Row(
                    spacing=4, tight=True,
                    alignment=ft.MainAxisAlignment.CENTER,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.Icon(icon, size=14, color=p["sel_text"]),
                        ft.Text(text, size=11, weight=ft.FontWeight.W_500,
                                color=p["text_dim"], no_wrap=True),
                    ],
                ),
            )
            for icon, text in features
        ],
    )
    return ft.Container(
        width=width,
        padding=ft.Padding.symmetric(vertical=18, horizontal=16),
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
            spacing=0,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                logo,
                ft.Container(height=10),
                ft.Text(APP_NAME, size=30, weight=ft.FontWeight.W_700, color=p["text"]),
                ft.Container(height=2),
                ft.Text("拨一下弦，就知道准不准", size=13, color=p["text_dim"]),
                ft.Container(height=14),
                chips,
            ],
        ),
    )
