"""登录页（后端账号）

进应用的第一屏：既没登录也没选「游客」时，根组件只挂这一页（门在 app/app.py 的 _Root）。
账号在服务器上（services/accounts.py → services/api.py），登录/注册走
``/v1/app/auth/*``；本机只存令牌（凭据存储）。连不上服务器时给一句人话，
「先逛逛」照样能进应用调音看谱。

版式（跟全局壳同一套调色板与配方）：
  渐变底 + 三个模糊光斑（app.theme.blobs，和壳布局一个样）
  宽屏两栏：左品牌（logo / 应用名 / 三条卖点），右表单卡；手机上下叠成一屏
  表单卡里 登录 / 注册 两态共用一套字段（注册多一个「确认密码」）
  底部「先逛逛」= 游客进入：不登录也能用，「我的」页的账号行可以再回来登录

订阅靠参数：LoginPage 零参入口（Router 用），把 theme_state 传给内层 ——
登录成功后 accounts 改 session_state，根组件据此重建整棵树，这一页随即卸载，
所以这一页自己不订阅登录态。
"""

import flet as ft

from app.theme import ACCENT, BAD, blobs, card, content_width, palette_of
from core.constants import (
    APP_NAME,
    AUTH_PASSWORD_MIN,
    AUTH_USERNAME_MAX,
    AUTH_USERNAME_MIN,
    DEFAULT_AVATAR,
)
from models.state import ThemeState, theme_state
from services import accounts

CARD_RADIUS = 24
FIELD_RADIUS = 14


@ft.component
def LoginPage():
    """零参入口（Router 用）"""
    return _Login(theme_state)


@ft.component
def _Login(theme: ThemeState):
    p = palette_of(theme.name)
    page = ft.context.page

    # 这几项只活在这一页：用 use_state，别为它新增全局 observable
    mode, set_mode = ft.use_state("login")        # "login" / "register"
    username, set_username = ft.use_state("")
    password, set_password = ft.use_state("")
    confirm, set_confirm = ft.use_state("")
    error, set_error = ft.use_state("")
    busy, set_busy = ft.use_state(False)          # 请求在路上：按钮锁一下，别点两次

    login_mode = mode == "login"
    endpoint = accounts.server()                  # 连的是哪台服务器（底部那行提示）

    # ---------- 动作 ----------
    def switch(target: str):
        """登录 / 注册 切换：清空密码与报错（用户名留着，多半是同一个想接着用）"""
        set_mode(target)
        set_password("")
        set_confirm("")
        set_error("")

    def edited(setter):
        """输入框 on_change：写回 state + 顺手清掉上一条报错"""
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
        set_busy(True)                            # 请求要过网络，按钮先锁住
        try:
            if login_mode:
                ok, message, account = await accounts.login(username, password)
            else:
                ok, message, account = await accounts.register(username, password)
        finally:
            set_busy(False)
        if not ok or account is None:
            set_error(message)                    # 文案来自服务端（如「用户名或密码错误」）
            return
        # 成功后 session_state 已在 accounts 里改过 → 根组件的门打开，本页卸载

    async def enter_as_guest(e=None):
        await accounts.enter_guest()

    # ---------- 控件 ----------
    def field(*, value, on_change, hint, icon, secret=False) -> ft.TextField:
        return ft.TextField(
            value=value,
            on_change=on_change,
            hint_text=hint,
            prefix_icon=icon,
            password=secret,
            can_reveal_password=secret,      # 密码框右边的「小眼睛」
            text_size=14,
            dense=True,
            # 1.0 起描边写在 border 上（border_radius/border_color 已标废弃）
            border=ft.OutlineInputBorder(
                side=ft.BorderSide(1, p["chip_border"]),
                border_radius=ft.BorderRadius.all(FIELD_RADIUS),
            ),
            bgcolor=p["chip_bg"],
            content_padding=ft.Padding.symmetric(vertical=14, horizontal=12),
            on_submit=submit,                # 回车直接提交
        )

    def tab(label: str, target: str) -> ft.Container:
        on = mode == target
        return ft.Container(
            expand=True,
            height=38,
            alignment=ft.Alignment(0, 0),
            border_radius=ft.BorderRadius.all(12),
            ink=True,
            animate=ft.Animation(180, ft.AnimationCurve.EASE_OUT),
            on_click=lambda e, t=target: switch(t),
            bgcolor=p["sel_bg"] if on else ft.Colors.TRANSPARENT,
            border=ft.Border.all(1, p["sel_border"] if on else p["chip_border"]),
            content=ft.Text(label, size=13,
                            weight=ft.FontWeight.W_600 if on else ft.FontWeight.W_400,
                            color=p["sel_text"] if on else p["text_dim"],
                            no_wrap=True),
        )

    form = ft.Column(
        spacing=12,
        tight=True,
        horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        controls=[
            ft.Row(spacing=8, controls=[tab("登录", "login"), tab("注册", "register")]),
            ft.Column(
                spacing=3, tight=True,
                controls=[
                    ft.Text("欢迎回来" if login_mode else "创建账号",
                            size=18, weight=ft.FontWeight.W_600, color=p["text"]),
                    ft.Text("账号在服务器上，换台设备登录资料也在" if login_mode
                            else "注册后自动登录，昵称跟着账号走",
                            size=11, color=p["text_faint"]),
                ],
            ),
            ft.Container(height=2),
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
            ft.Text(error, size=11, color=BAD, visible=bool(error)),
            ft.Button(
                ("登录中…" if busy else "登录") if login_mode
                else ("注册中…" if busy else "注册并进入"),
                height=44,
                bgcolor=ACCENT,
                color="#04231A",                 # 绿底上用深色字（和「去调音」一致）
                disabled=busy,                   # 请求在路上：别让人点第二次
                on_click=submit,
            ),
            ft.Row(
                alignment=ft.MainAxisAlignment.CENTER,
                controls=[ft.TextButton("先逛逛，不登录", on_click=enter_as_guest)],
            ),
            ft.Text(
                f"服务器：{endpoint} · 连不上就在「我的 → 服务器」里改地址",
                size=10, color=p["text_faint"], text_align=ft.TextAlign.CENTER,
            ),
        ],
    )

    columns = ft.ResponsiveRow(
        spacing=28,
        run_spacing=24,
        alignment=ft.MainAxisAlignment.CENTER,      # 两栏整体居中，别把右边空出一大片
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[
            ft.Container(col={"xs": 12, "md": 5, "lg": 4}, content=_brand(p)),
            ft.Container(
                col={"xs": 12, "md": 6, "lg": 5},
                content=ft.Container(**card(p, CARD_RADIUS, padding=(22, 22)), content=form),
            ),
        ],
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
                    *blobs(p),                       # [0..2] 背景光斑
                    ft.Container(                    # [3] 内容层（Stack 内 expand 无效 → 四边定位）
                        left=0, right=0, top=0, bottom=0,
                        content=ft.Column(
                            expand=True,
                            scroll=ft.ScrollMode.AUTO,
                            alignment=ft.MainAxisAlignment.CENTER,
                            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                            spacing=0,
                            controls=[
                                ft.Container(
                                    width=content_width(page),   # 内容区宽度上限（同其它页一致）
                                    padding=ft.Padding.symmetric(vertical=28, horizontal=8),
                                    content=columns,
                                ),
                            ],
                        ),
                    ),
                ],
            ),
        ],
    )


# ============================================================
# 左栏：品牌（手机上也显示，只是变成表单上方的一段）
# ============================================================
def _brand(p: dict) -> ft.Control:
    features = (
        (ft.Icons.GRAPHIC_EQ_ROUNDED, "实时音高检测，六根弦自动识别"),
        (ft.Icons.LIBRARY_MUSIC_ROUNDED, "219 首乐谱，边弹边看"),
        (ft.Icons.NOTIFICATIONS_ACTIVE_ROUNDED, "进绿区「叮」一声，±5 音分"),
    )
    return ft.Column(
        spacing=18,
        tight=True,
        controls=[
            ft.Container(
                width=64, height=64,
                border_radius=ft.BorderRadius.all(20),
                gradient=ft.LinearGradient(
                    begin=ft.Alignment.TOP_LEFT, end=ft.Alignment.BOTTOM_RIGHT,
                    colors=[ACCENT, "#0EA5E9"],
                ),
                alignment=ft.Alignment(0, 0),
                content=ft.Text(DEFAULT_AVATAR, size=30),
            ),
            ft.Column(
                spacing=6, tight=True,
                controls=[
                    ft.Text(APP_NAME, size=28, weight=ft.FontWeight.W_700, color=p["text"]),
                    ft.Text("拨一下弦，就知道准不准", size=13, color=p["text_dim"]),
                ],
            ),
            ft.Column(
                spacing=10, tight=True,
                controls=[
                    ft.Row(
                        spacing=8,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.Icon(icon, size=16, color=ACCENT),
                            ft.Text(text, size=12, color=p["text_faint"], expand=True),
                        ],
                    )
                    for icon, text in features
                ],
            ),
        ],
    )
