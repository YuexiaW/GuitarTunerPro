"""壳布局（路由的 outlet 宿主）

一个 View 承载所有底部导航页（同级菜单 = 一层 View），点导航只换 outlet 子树：
  背景：View.decoration 渐变 + 三个模糊光斑
  顶部：AppBar 三段槽（logo / 应用名 + 实时状态 / 使用说明 + 主题切换）
  底部：自绘悬浮毛玻璃层（只有导航条 —— 它才是全局的），内容从玻璃底下滑过被糊掉

调音页的「开始/停止」按钮**不在这里**：那是调音页自己的操作，归 pages/tuner.py 内容区。

订阅规则（踩过的坑）：组件**只对作为参数传入**的 observable 订阅 ——
Router 是零参调用 `route.component()`，所以这里写成「零参入口 + 把状态当参数传给内层组件」，
内层 _Shell 收到 theme 这个 observable，主题一变整棵重渲染。
"""

import asyncio

import flet as ft

from app.theme import ACCENT, BOTTOM_RESERVE, blobs, bottom_bar_width, palette_of
from components.app_bar import top_bar
from components.nav_dock import nav_dock, nav_index
from components.top_toast import TopToastHost
from core.constants import HELP_TEXT
from models.state import ThemeState, theme_state
from services import toast
from services.tuner import go


@ft.component
def Layout():
    """零参入口（Router 用）：取路由信息，把可观察状态传给内层"""
    outlet = ft.use_route_outlet()
    location = ft.use_route_location()
    return _Shell(outlet, location, theme_state)


@ft.component
def _Shell(outlet: ft.Control, location: str, theme: ThemeState):
    p = palette_of(theme.name)               # 参数里的 observable：读它 = 订阅
    page = ft.context.page

    def show_help(e=None):
        toast.info(HELP_TEXT, title="使用说明", duration=8.0)

    # 背景光斑是 3 层高斯模糊，移动端重建代价最高 —— 用 memo 钉住，切页不再重造
    backdrop = ft.use_memo(lambda: blobs(p), [theme.name])
    # 顶栏也是静态的（logo / 标题 / 两个图标按钮），同样只在换主题时重建
    bar = ft.use_memo(lambda: top_bar(p, on_help=show_help), [theme.name])

    # 点击后立刻高亮：真实选中态要等 push_route 往返回才更新，
    # 这几百毫秒里如果什么都不变，用户看到的就是「点了没反应」
    pending, set_pending = ft.use_state("")
    pending_ref = ft.use_ref("")             # timeout 里判「还是不是这一次点击」

    async def _pending_timeout(target: str):
        """兜底：2 秒还没切过去（路由被拦下/异常），把界面还给 outlet，别一直转圈"""
        await asyncio.sleep(2.0)
        if pending_ref.current == target:    # 期间又点了别的页就别清
            set_pending("")

    def _watch_pending():
        pending_ref.current = pending
        if pending:
            page.run_task(_pending_timeout, pending)
        return None

    ft.use_effect(_watch_pending, [pending])
    ft.use_effect(lambda: set_pending("") if pending else None, [location])

    def on_nav_select(route: str):
        """切页：先亮起来，再停采集 + 换 outlet（逻辑在 services.tuner.go）"""
        if route == location:                # 已经在这一页：不切，也别摆加载态
            return
        set_pending(route)
        go(page, route, location)

    # 点了但 outlet 还没换过来 = 正在切页（真实选中态要等 push_route 往返）
    switching = bool(pending) and nav_index(pending) != nav_index(location)

    return ft.View(
        route="/",                           # 同级菜单共用一层 View（Router manage_views）
        padding=0,
        spacing=0,
        bgcolor=ft.Colors.TRANSPARENT,
        decoration=ft.BoxDecoration(
            gradient=ft.LinearGradient(
                begin=ft.Alignment(-1, -1), end=ft.Alignment(1, 1),
                colors=p["gradient"],
            )
        ),
        appbar=bar,
        controls=[
            ft.Stack(
                expand=True,
                controls=[
                    *backdrop,                       # [0..2] 背景光斑（在内容与玻璃之下）
                    ft.Container(                    # [3] 内容层（Stack 内 expand 无效 → 四边定位）
                        left=0, right=0, top=0, bottom=0,
                        content=ft.Column(
                            expand=True,
                            scroll=ft.ScrollMode.AUTO,
                            spacing=14,
                            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                            controls=[
                                ft.Container(height=8),      # 顶栏与内容之间留一点气口
                                ft.AnimatedSwitcher(
                                    # 点下去到 outlet 换过来的这一两百毫秒，内容区立刻换成
                                    # 「正在打开…」而不是让旧页面僵着 —— 否则看着就是卡顿
                                    _switching(p, bottom_bar_width(page)) if switching else outlet,
                                    # 160/130：原来 300/200 的淡入淡出本身就占了半秒，
                                    # 加在两次客户端往返之上就成了「点了要等一下」
                                    duration=160,
                                    reverse_duration=130,
                                    transition=ft.AnimatedSwitcherTransition.FADE,
                                    switch_in_curve=ft.AnimationCurve.EASE_OUT,
                                    switch_out_curve=ft.AnimationCurve.EASE_OUT,
                                ),
                                # 末尾留白：卡片滚到玻璃下面被糊掉（留白要放在滚动内容里）
                                ft.Container(height=BOTTOM_RESERVE),
                            ],
                        ),
                    ),
                    nav_dock(p, index=nav_index(pending or location), on_select=on_nav_select,
                             width=bottom_bar_width(page)),   # [4] 宽屏对齐卡片，窄屏随窗口
                    TopToastHost(),                           # [5] 顶部居中全局提示
                ],
            ),
        ],
    )


def _switching(p: dict, width: float | None) -> ft.Container:
    """切页占位：点下去到 outlet 换过来之间的这一两百毫秒

    旧页面僵在屏幕上最像「卡住」，所以先换成这个：转圈 + 一句「正在打开…」。
    高度压到 200，淡入淡出时布局不会上下大幅跳。
    """
    return ft.Container(
        width=width,
        height=200,
        alignment=ft.Alignment(0, 0),
        content=ft.Column(
            spacing=10,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.ProgressRing(width=24, height=24, stroke_width=3, color=ACCENT),
                ft.Text("正在打开…", size=12, color=p["text_dim"]),
            ],
        ),
    )
