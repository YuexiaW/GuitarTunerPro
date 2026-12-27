"""应用入口：登录门 + 路由表 + 页面初始化

根组件是个「门」：既没登录也没选「游客」时只挂登录页（pages/login.py），
否则挂正常的应用路由树。登录/退出只是改 session_state 的字段，整棵树自己换过来 ——
不用 page.navigate 跳过去（跳过去要在栈里塞一个 View，返回手势会退回登录页）。

底部导航切换 = 同级路由，路径如下：
    /            调音（PitchPage）
    /metronome   节拍器
    /songs       乐谱
    /mine        我的
"""

import asyncio
import os
from pathlib import Path

import flet as ft

from app.layout import Layout
from app.theme import PHONE_PREVIEW_HEIGHT, PHONE_PREVIEW_WIDTH, install_fonts
from components.app_bar import apply_theme
from core.constants import APP_TITLE
from models.settings import settings_state
from models.state import SessionState, library_state, session_state
from pages.login import LoginPage
from pages.mine import MinePage
from pages.metronome import MetronomePage
from pages.songs import SongsPage
from pages.tuner import PitchPage
from services import accounts, credentials, library, metronome, toast
from services.tuner import attach, start_capture


@ft.component
def App():
    """根组件：把登录态当参数传下去（订阅按参数建立，模块级 import 读不算订阅）"""
    return _Root(session_state)


@ft.component
def _Root(session: SessionState):
    """登录门：登录过 / 选了先逛逛 → 应用；否则 → 登录页"""
    if session.open_app():
        return _app_routes()
    return _login_routes()


def _app_routes() -> ft.Control:
    return ft.Router(
        [
            ft.Route(
                component=Layout,
                outlet=True,
                children=[
                    ft.Route(index=True, component=PitchPage),        # "/"
                    ft.Route(path="metronome", component=MetronomePage),
                    ft.Route(path="songs", component=SongsPage),
                    ft.Route(path="mine", component=MinePage),
                ],
            ),
        ],
        manage_views=True,
    )


def _login_routes() -> ft.Control:
    """登录树全兜底（`:rest*`）：退出登录时路由可能停在 /mine，
    匹配不到时 Router 返回 None（页面直接白屏），所以这里任何路径都落登录页。"""
    return ft.Router(
        [
            ft.Route(index=True, component=LoginPage),
            ft.Route(path=":rest*", component=LoginPage),
        ],
        manage_views=True,
    )


async def main(page: ft.Page):
    """协程入口（flet 支持 async main）：凭据存储与登录态要先读出来，再渲染首帧

    —— 否则已登录的用户会先闪一下登录页再跳进应用。
    """
    install_fonts(page)                  # 内置 Noto Sans SC（UI/中文）+ Outfit（数字读数）
    page.title = APP_TITLE
    page.padding = 0                     # 默认 10 会顶开四周
    page.spacing = 0
    page.bgcolor = ft.Colors.TRANSPARENT  # 底色交给 View 的渐变
    apply_theme(page)                     # 初始主题（切换逻辑在 components/app_bar.py）

    # 桌面端默认按一加 12 的逻辑视口展示成手机竖屏；真实手机/平板保持系统全屏。
    if not page.platform.is_mobile():
        page.window.width = PHONE_PREVIEW_WIDTH
        page.window.height = PHONE_PREVIEW_HEIGHT

    def show_message(text: str, kind: str = "info", **kwargs):
        toast.show(text, kind=kind, **kwargs)

    await credentials.bind(page)         # 官方安全存储：凭据只进保管箱（不可用就不落盘）
    # 配置用官方键值存储（SharedPreferences）；曲库缓存写应用私有目录下的 songbook.json
    prefs = ft.SharedPreferences()
    if not any(service is prefs for service in page.services):
        page.services.append(prefs)
    settings_state.attach(page, prefs)   # save() 用它把写入投到事件循环

    # 曲库缓存目录：官方 StoragePaths 的应用支持目录（web 模式不支持 → 退回本地目录）
    paths = ft.StoragePaths()
    try:
        library.configure(Path(await paths.get_application_support_directory()))
    except ft.FletUnsupportedPlatformException:
        # web 没有文件系统路径：缓存层退回 core/paths 的兜底目录
        library.configure(None)
    print(f"[library] 缓存目录 = {library.cache_path()}", flush=True)

    await settings_state.load()          # 上次的配置（参考音 A4 / 昵称 / 头像 / 服务器地址）
    await accounts.load()                # 本机令牌 + 登录态：决定第一屏是登录页还是应用
    attach(page, on_message=show_message)
    metronome.bind(page)                 # 节拍器点击声：桌面 winsound / 移动端 flet-audio
    page.render_views(App)               # manage_views=True 必须用 render_views
    if not page.platform.is_mobile():
        page.run_task(page.window.center)  # 手机尺寸窗口居中显示，别贴在屏幕角落

    # 曲库在后台：先用本机缓存出内容（离线秒开），再后台拉一次新的。
    # 失败只让乐谱页显示「离线」，不影响调音。
    page.run_task(library.bootstrap, library_state)

    # 已登录就在后台续一对新令牌（失败静默：断网/过期都不打断使用）
    if session_state.signed_in():
        page.run_task(accounts.keep_alive)

    # 本地调试：TUNER_AUTOSTART=1 启动后自动开麦
    if os.environ.get("TUNER_AUTOSTART"):
        async def _auto_start():
            await asyncio.sleep(2.0)
            print("[dbg] autostart", flush=True)
            await start_capture()

        page.run_task(_auto_start)
