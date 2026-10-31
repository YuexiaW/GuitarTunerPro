"""歌谱页（把占位页换成真实现）

两态同页：**曲库列表** ↔ **看谱**（选中某首就切过去，返回回到列表）。
放在同一路由里，不新增 View —— 底部导航的「歌谱」还是同一个同级路由。

设计口径（都是照着真实数据定的）：
  - 列表卡片用**每首第一页当封面**：谱子本身就是白纸黑字的 A4，缩略图天然就是封面，
    不用另做封面图。图里 `cache_width` 是关键 —— 2480px 的原图按 240px 解码，219 张才不卡。
  - 封面用**白纸卡片**（圆角 + 细描边 + 柔光）：暗色 app 里白纸不该直接糊在渐变底上，
    包一层纸感卡片既好看又和「乐谱是一张纸」的直觉一致。
  - 网格用 `GridView`（自带懒加载 + 复用），高度按窗口算死 —— 外壳把内容放在可滚动 Column 里，
    撑高度的控件拿不到约束，必须显式给 height。
  - 曲库有 219 首，搜索框是刚需（按歌名或序号过滤）。
  - 看谱配色**跟随全局主题**（不单独做开关）：深色主题 → 渲染层反色（`color=WHITE` +
    `BlendMode.DIFFERENCE`，零预处理、不给 406 张图生成深色副本），浅色主题 → 白纸。
    判断取 `palette_of(theme.name)["is_dark"]`。

订阅靠参数：SongsPage 零参入口，把 theme_state 传给内层 _Songs（和别的页一致）。
"""

import flet as ft

from app.theme import (
    ACCENT,
    BOTTOM_RESERVE,
    card,
    content_width,
    palette_of,
)
from models.state import LibraryState, ThemeState, library_state, theme_state
from services import library as lib

# --- 尺寸（用户说「再大一点 / 改回去」时一行能改）---
GRID_MAX_EXTENT = 176      # 卡片宽度上限：宽屏自动多列，手机 2 列
CARD_ASPECT = 0.62         # 卡片宽高比（封面 + 标题 + 一行信息）
GRID_TOP_OFFSET = 250      # 网格可用高度 = 窗口高 - 这个值（顶栏 + 表头 + 底部导航预留）
GRID_MAX_HEIGHT = 1500     # 网格高度上限：大屏别拉成一根面条
COVER_CACHE_W = 240        # 封面解码宽度
PAGE_CACHE_W = 1400        # 阅读页解码宽度（2480 的原图降到这个屏幕上看足够清楚）
PAPER_ASPECT = 1 / 1.414   # 纸的宽高比（A4 竖版；用户这 406 页全是 2480x3507）
# 看谱的「纸」撑满内容区宽度（谱子够大才看得清）→ A4 竖版会比屏幕高，下半页靠滚动看。
# 想改成「一屏看整页」，把 _reader 里的 paper_w 换成按可用高度反推即可。

PAPER = "#FFFFFF"
NIGHT_BG = "#0F1115"       # 夜间反色后「纸」变黑，容器底色跟着用主题暗色（图是 A4 比例、铺满整张纸，所以看不出拼接）


@ft.component
def SongsPage():
    """零参入口（Router 用）"""
    return _Songs(theme_state, library_state)


@ft.component
def _Songs(theme: ThemeState, library: LibraryState):
    p = palette_of(theme.name)
    page = ft.context.page
    lib_all = library.songs

    query, set_query = ft.use_state("")
    current, set_current = ft.use_state(None)      # 选中的歌（曲谱 id）；None = 列表态
    index, set_index = ft.use_state(0)             # 当前页号

    song = lib.song_of(lib_all, current) if current else None

    if song is None:
        # 还没有任何数据：首次加载中 / 加载失败（后台没起、地址填错）
        if not lib_all:
            if library.loading or (not library.loaded and not library.error):
                return _loading(p)
            if library.error:
                return _offline(p, page, library)
        shown = lib.search(lib_all, query)
        return _list(p, page, lib_all, shown, query, set_query, library,
                     on_open=lambda key: (set_index(0), set_current(key)))
    return _reader(p, page, song, index, set_index, on_back=lambda: set_current(None))


# ============================================================
# 等待 / 失败：曲库在后台，首次启动或换服务器地址时会走到这里
# ============================================================
def _loading(p: dict) -> ft.Container:
    return ft.Container(
        **card(p, 20, padding=(28, 32)),
        alignment=ft.Alignment(0, 0),
        content=ft.Column(
            spacing=12, tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.ProgressRing(width=26, height=26, stroke_width=3, color=ACCENT),
                ft.Text("正在从服务器取曲库…", size=13, color=p["text_dim"]),
                ft.Text("首次加载后会有本机缓存，之后断网也能看谱",
                        size=11, color=p["text_faint"]),
            ],
        ),
    )


def _offline(p: dict, page, library: LibraryState) -> ft.Container:
    return ft.Container(
        **card(p, 20, padding=(28, 24)),
        alignment=ft.Alignment(0, 0),
        content=ft.Column(
            spacing=10, tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.CLOUD_OFF_ROUNDED, size=34, color=p["text_faint"]),
                ft.Text("曲库还没拉下来", size=14, color=p["text_dim"]),
                ft.Text(library.error or "连不上服务器",
                        size=11, color=p["text_faint"], text_align=ft.TextAlign.CENTER),
                ft.Text("在「我的 → 服务器」确认后台地址（如 http://192.168.1.10:8000）",
                        size=11, color=p["text_faint"], text_align=ft.TextAlign.CENTER),
                ft.Container(
                    padding=ft.Padding.symmetric(vertical=8, horizontal=18),
                    border_radius=ft.BorderRadius.all(12),
                    bgcolor=p["sel_bg"],
                    border=ft.Border.all(1, p["sel_border"]),
                    ink=True,
                    on_click=lambda e: page.run_task(lib.refresh, library),
                    content=ft.Text("重试", size=12, weight=ft.FontWeight.W_600,
                                    color=p["sel_text"]),
                ),
            ],
        ),
    )


# ============================================================
# 列表态：表头（标题 + 计数 + 搜索）+ 封面网格
# ============================================================
def _list(p: dict, page, lib_all, shown, query, set_query, library, on_open) -> ft.Container:
    body = ft.Column(
        spacing=14,
        tight=True,
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[
            _header(p, page, lib_all, shown, query, set_query, library),
            _grid(p, page, shown, on_open) if shown else _empty(p, query, lib_all),
        ],
    )
    return ft.Container(alignment=ft.Alignment(0, -1), content=body)


def _header(p: dict, page, lib_all, shown, query, set_query, library) -> ft.Control:
    lines = [
        ft.Text("歌谱", size=20, weight=ft.FontWeight.W_600, color=p["text"]),
        ft.Text(
            f"{len(shown)} / {len(lib_all)} 首 · 共 {lib.total_pages(lib_all)} 页"
            "　·　点封面看谱",
            size=11, color=p["text_faint"],
        ),
    ]
    if library.error and lib_all:      # 用着缓存但刷新失败：提示一句，不影响看谱
        lines.append(ft.Text(f"离线 · {library.error}", size=10, color=p["text_faint"]))
    title = ft.Column(spacing=2, tight=True, controls=lines)
    field = ft.TextField(
        value=query,
        on_change=lambda e: set_query(e.control.value),
        hint_text="搜索歌名或序号（如「水星」「104」）",
        prefix_icon=ft.Icons.SEARCH_ROUNDED,
        text_size=13,
        dense=True,
        content_padding=ft.Padding.symmetric(vertical=10, horizontal=12),
        border=ft.OutlineInputBorder(
            side=ft.BorderSide(1, p["chip_border"]),
            border_radius=ft.BorderRadius.all(14),
        ),
        bgcolor=p["chip_bg"],
    )
    return ft.ResponsiveRow(
        spacing=12,
        run_spacing=12,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[
            ft.Container(col={"xs": 12, "md": 4}, content=title),
            ft.Container(col={"xs": 12, "md": 8}, content=field),
        ],
    )


def _grid(p: dict, page, shown, on_open) -> ft.GridView:
    h = min(GRID_MAX_HEIGHT, max(320.0, _window_h(page) - GRID_TOP_OFFSET))
    return ft.GridView(
        width=content_width(page),
        height=h,
        max_extent=GRID_MAX_EXTENT,
        child_aspect_ratio=CARD_ASPECT,
        spacing=12,
        run_spacing=12,
        controls=[_card(p, s, on_open) for s in shown],
    )


def _card(p: dict, song: lib.Song, on_open) -> ft.Container:
    cover = ft.Container(                                  # 白纸封面：圆角自带裁剪
        expand=True,
        bgcolor=PAPER,
        border_radius=ft.BorderRadius.all(10),
        alignment=ft.Alignment(0, 0),
        content=ft.Image(
            src=song.cover or song.pages[0],
            fit=ft.BoxFit.CONTAIN,
            cache_width=COVER_CACHE_W,
            filter_quality=ft.FilterQuality.MEDIUM,
        ),
    )
    meta = ft.Row(
        spacing=6,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[
            ft.Container(
                padding=ft.Padding.symmetric(vertical=1, horizontal=6),
                border_radius=ft.BorderRadius.all(8),
                bgcolor=p["sel_bg"],
                content=ft.Text(f"#{song.number}", size=9, color=p["sel_text"]),
            ),
            ft.Text(f"{len(song.pages)} 页", size=10, color=p["text_faint"]),
        ],
    )
    return ft.Container(
        **card(p, 14, padding=(8, 8)),
        ink=True,
        animate=ft.Animation(200, ft.AnimationCurve.EASE_OUT),
        tooltip=f"{song.title}　{song.key}",
        on_click=lambda e: on_open(song.key),
        content=ft.Column(
            expand=True,
            spacing=7,
            tight=True,
            controls=[
                cover,
                ft.Text(song.title, size=12, weight=ft.FontWeight.W_600,
                        color=p["text"], max_lines=1,
                        overflow=ft.TextOverflow.ELLIPSIS, no_wrap=True),
                meta,
            ],
        ),
    )


def _empty(p: dict, query: str, lib_all: tuple) -> ft.Container:
    hint = (f"曲库里现在有 {len(lib_all)} 首" if lib_all else "曲库是空的，去后台「吉他谱库」上传")
    return ft.Container(
        **card(p, 20, padding=(28, 20)),
        alignment=ft.Alignment(0, 0),
        content=ft.Column(
            spacing=8, tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.SEARCH_OFF_ROUNDED, size=34, color=p["text_faint"]),
                ft.Text(f"没找到「{query}」", size=14, color=p["text_dim"]),
                ft.Text(f"换个歌名，或直接输序号　·　{hint}",
                        size=11, color=p["text_faint"]),
            ],
        ),
    )


# ============================================================
# 看谱态：纸 + 翻页 + 缩放
# ============================================================
def _reader(p: dict, page, song: lib.Song, index: int, set_index, on_back) -> ft.Container:
    # 撑满内容区宽度：谱子放大到能看清；高度按 A4 比例跟着长（比屏幕高就滚动看下半页）
    paper_w = content_width(page)
    paper_h = paper_w / PAPER_ASPECT

    # 谱面配色跟全局主题走：深色主题 → 反色（白纸变黑纸），浅色主题 → 白纸
    night = bool(p["is_dark"])
    # 反色是渲染层的（只在 Image 上挂 color + blend，图片文件不动、不生成副本）
    invert = {"color": ft.Colors.WHITE, "color_blend_mode": ft.BlendMode.DIFFERENCE} if night else {}

    view = ft.PageView(
        expand=True,
        snap=True,
        selected_index=index,
        on_change=lambda e: set_index(e.control.selected_index),
        controls=[
            ft.Container(
                alignment=ft.Alignment(0, 0),
                padding=ft.Padding.all(4),
                content=ft.InteractiveViewer(
                    expand=True,
                    min_scale=1.0,
                    max_scale=6.0,
                    pan_enabled=True,
                    scale_enabled=True,
                    content=ft.Image(
                        src=src,
                        fit=ft.BoxFit.CONTAIN,
                        cache_width=PAGE_CACHE_W,
                        filter_quality=ft.FilterQuality.HIGH,
                        **invert,
                    ),
                ),
            )
            for src in song.pages
        ],
    )

    # 一张「纸」：白底 + 圆角 + 柔和投影，暗色 app 里白谱这么放才不刺眼；
    # 夜间纸变黑，底色跟着换成主题暗色（图铺满整张纸，接缝看不出来）
    paper = ft.Container(
        width=paper_w,
        height=paper_h,
        bgcolor=NIGHT_BG if night else PAPER,
        border_radius=ft.BorderRadius.all(16),
        border=ft.Border.all(1, p["surface_border"]),
        clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
        shadow=ft.BoxShadow(
            blur_radius=18 if night else 28,
            spread_radius=0,
            color=ft.Colors.with_opacity(0.30 if night else 0.45, ft.Colors.BLACK),
            offset=ft.Offset(0, 10),
        ),
        content=view,
    )

    # 页码和提示都放在纸**上面**：纸撑满宽度后会比屏幕高，放下面得滚到底才够得到
    controls: list[ft.Control] = [_reader_bar(p, song, index, on_back)]
    if len(song.pages) > 1:
        controls.append(_page_chips(p, song, index, set_index))
    controls.append(ft.Text(
        "滚轮/双指缩放看细节，左右滑或点页码翻页　·　谱面配色跟随主题",
        size=10, color=p["text_faint"], text_align=ft.TextAlign.CENTER,
    ))
    controls.append(ft.Row([paper], alignment=ft.MainAxisAlignment.CENTER))

    body = ft.Column(
        spacing=12,
        tight=True,
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        controls=controls,
    )
    return ft.Container(alignment=ft.Alignment(0, -1), content=body)


def _reader_bar(p: dict, song: lib.Song, index: int, on_back) -> ft.Control:
    return ft.Container(
        **card(p, 18, padding=(8, 10)),
        content=ft.Row(
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.IconButton(
                    icon=ft.Icons.ARROW_BACK_ROUNDED,
                    icon_size=20,
                    icon_color=p["text"],
                    tooltip="返回歌谱列表",
                    on_click=lambda e: on_back(),
                ),
                ft.Column(
                    spacing=1, tight=True, expand=True,
                    controls=[
                        ft.Text(song.title, size=15, weight=ft.FontWeight.W_600,
                                color=p["text"], no_wrap=True,
                                overflow=ft.TextOverflow.ELLIPSIS),
                        ft.Text(f"#{song.number} · 共 {len(song.pages)} 页",
                                size=10, color=p["text_faint"]),
                    ],
                ),
                ft.Container(
                    padding=ft.Padding.symmetric(vertical=4, horizontal=10),
                    border_radius=ft.BorderRadius.all(10),
                    bgcolor=p["sel_bg"],
                    border=ft.Border.all(1, p["sel_border"]),
                    content=ft.Text(f"{index + 1} / {len(song.pages)}",
                                    size=11, weight=ft.FontWeight.W_600,
                                    color=p["sel_text"]),
                ),
            ],
        ),
    )


def _page_chips(p: dict, song: lib.Song, index: int, set_index) -> ft.Row:
    def chip(i: int) -> ft.Container:
        on = i == index
        return ft.Container(
            width=34, height=30,
            alignment=ft.Alignment(0, 0),
            border_radius=ft.BorderRadius.all(10),
            ink=True,
            animate=ft.Animation(180, ft.AnimationCurve.EASE_OUT),
            on_click=lambda e, i=i: set_index(i),
            tooltip=f"第 {i + 1} 页",
            **({"bgcolor": p["sel_bg"], "border": ft.Border.all(1, p["sel_border"])}
               if on else
               {"bgcolor": ft.Colors.TRANSPARENT, "border": ft.Border.all(1, p["chip_border"])}),
            content=ft.Text(str(i + 1), size=12,
                            weight=ft.FontWeight.W_600 if on else ft.FontWeight.W_400,
                            color=p["sel_text"] if on else p["text_dim"]),
        )

    return ft.Row(
        wrap=True, spacing=6, run_spacing=6,
        alignment=ft.MainAxisAlignment.CENTER,
        controls=[chip(i) for i in range(len(song.pages))],
    )


# ============================================================
# 尺寸工具
# ============================================================
def _window_h(page) -> float:
    """窗口高度；拿不到（早期/移动端首帧）时给个默认值（同 theme.window_width 的做法）"""
    try:
        h = page.window.height
    except Exception:
        h = None
    if not h or h < 300:
        return 900.0
    return float(h)
