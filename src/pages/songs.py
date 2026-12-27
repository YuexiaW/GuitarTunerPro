"""乐谱页：曲库列表 ↔ 看谱（选中某首切到阅读态，返回回到列表）

手机优先的版式（一加 12 逻辑视口约 412×905，桌面预览约 377×830）：
  - 列表：渐变「乐谱库」头部（标题 + 实时数量/状态 + 搜索框）+ 双列白纸封面网格；
    所有容器显式给宽度，不再用会撑出手机视口的 ResponsiveRow。
  - 阅读：和纸同宽的渐变标题栏、页码胶囊、一屏看整页的 A4 谱纸；深色主题仍用
    渲染层反色，不改图片文件。

数据口径不变：曲库分页来自 services.library，搜索回车下推服务端、输入即时过滤
已加载项；点开某首才拉详情页。
"""

import flet as ft

from app.theme import ACCENT, FONT_DISPLAY, WARN, content_width, palette_of
from models.state import LibraryState, ThemeState, library_state, theme_state
from services import library as lib

# --- 尺寸（想调整时改这里）---
PAGE_MAX_WIDTH = 760        # 宽屏也别把列表拉太宽；手机就是内容区满宽
GRID_MAX_EXTENT = 176      # 卡片宽度上限：手机固定两列，宽屏自动多列
CARD_ASPECT = 0.62         # 卡片宽/高（封面 + 标题 + 信息行）
GRID_TOP_OFFSET = 365      # 网格高度 = 逻辑窗口高 - 顶栏/头部/导航预留
GRID_MAX_HEIGHT = 1600
COVER_CACHE_W = 240        # 封面解码宽度
PAGE_CACHE_W = 1400        # 阅读页解码宽度上限
PAPER_ASPECT = 1 / 1.414   # A4 竖版
READER_CHROME_H = 200      # 阅读态除谱纸外的工具栏/页码/提示预留高度

PAPER = "#FFFFFF"
NIGHT_BG = "#0F1115"       # 夜间反色后「纸」变黑，底色与反色后的纸一致


@ft.component
def SongsPage():
    """零参入口（Router 用）"""
    return _Songs(theme_state, library_state)


@ft.component
def _Songs(theme: ThemeState, library: LibraryState):
    p = palette_of(theme.name)
    page = ft.context.page
    home_w = min(content_width(page), PAGE_MAX_WIDTH)
    lib_all = library.songs

    query, set_query = ft.use_state("")            # 本地过滤词（即时过滤已加载的）
    current, set_current = ft.use_state("")        # 点开的歌 id；空 = 列表态
    index, set_index = ft.use_state(0)             # 当前页号

    def open_song(key: str):
        """点封面：先切到「正在翻开」，详情到了再渲染阅读页"""
        set_index(0)
        set_current(key)
        page.run_task(lib.open_song, library, key)

    def back():
        set_current("")
        library.clear_detail()

    if current:
        song = lib.song_of(lib_all, current)
        title = song.title if song else (library.detail_title or "乐谱")
        if library.detail_key != current or library.detail_loading:
            return _detail_loading(p, title, home_w)
        if library.detail_error:
            return _detail_error(p, library, title=title, on_back=back, width=home_w)
        return _reader(p, page, song, library.detail_pages,
                       index, set_index, on_back=back, width=home_w)

    shown = lib.search(lib_all, query)
    hero = _hero(p, library, shown, query, set_query, page=page, width=home_w)

    if not lib_all:
        if library.loading or (not library.loaded and not library.error):
            body = _loading(p, home_w)
        elif library.error:
            body = _offline(p, page, library, home_w)
        else:
            body = _empty(p, query, lib_all, home_w,
                          on_search_all=None, on_clear=None)
    elif shown:
        body = _grid(p, page, shown, on_open=open_song, library=library, width=home_w)
    else:
        def search_all(e=None):
            page.run_task(lib.refresh, library, query)

        def clear_query(e=None):
            set_query("")
            if library.query:
                page.run_task(lib.refresh, library, "")

        body = _empty(p, query, lib_all, home_w,
                      on_search_all=search_all, on_clear=clear_query)

    return ft.Container(
        width=home_w,
        alignment=ft.Alignment(0, -1),
        content=ft.Column(
            width=home_w,
            spacing=12,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[hero, body],
        ),
    )


# ============================================================
# 头部：渐变乐谱库卡 + 搜索
# ============================================================
def _hero(p: dict, library: LibraryState, shown: list, query: str,
          set_query, *, page, width: float) -> ft.Container:
    inner_w = width - 32
    loaded = len(library.songs)
    searching = bool(query.strip())
    if searching:
        count_value, count_label = str(len(shown)), "首匹配"
    else:
        count_value = str(library.total) if library.total else "…"
        count_label = "首乐谱"

    if library.loading and not loaded:
        status = "正在同步乐谱库…"
    elif library.loading:
        status = "正在更新乐谱库…"
    elif library.error and loaded:
        status = f"离线浏览 · 已加载 {loaded} 首"
    elif not loaded and library.error:
        status = "暂时连接不上乐谱库"
    elif not loaded and library.loaded:
        status = "乐谱库还是空的"
    elif library.has_more():
        status = f"已加载 {loaded} / {library.total} 首 · 继续下滑加载"
    else:
        status = f"共 {loaded} 首 · 已全部加载"

    badge = ft.Container(
        width=46, height=46,
        border_radius=ft.BorderRadius.all(15),
        gradient=ft.LinearGradient(
            begin=ft.Alignment.TOP_LEFT, end=ft.Alignment.BOTTOM_RIGHT,
            colors=[ACCENT, "#0EA5E9"],
        ),
        alignment=ft.Alignment(0, 0),
        shadow=ft.BoxShadow(
            blur_radius=16, offset=ft.Offset(0, 6),
            color=ft.Colors.with_opacity(0.24, ACCENT),
        ),
        content=ft.Icon(ft.Icons.LIBRARY_MUSIC_ROUNDED, size=24, color=ft.Colors.WHITE),
    )
    title_col = ft.Column(
        spacing=0, tight=True, expand=True,
        controls=[
            ft.Text("乐谱", size=26, weight=ft.FontWeight.W_700, color=p["text"]),
            ft.Text(status, size=11, color=p["text_dim"], no_wrap=True,
                    overflow=ft.TextOverflow.ELLIPSIS),
        ],
    )
    count_tile = ft.Container(
        padding=ft.Padding.symmetric(vertical=5, horizontal=11),
        border_radius=ft.BorderRadius.all(15),
        bgcolor=ft.Colors.with_opacity(0.14, ACCENT),
        border=ft.Border.all(1, ft.Colors.with_opacity(0.30, ACCENT)),
        alignment=ft.Alignment(0, 0),
        content=ft.Column(
            spacing=0, tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Text(count_value, size=20, weight=ft.FontWeight.W_700,
                        color=p["sel_text"], height=24, text_align=ft.TextAlign.CENTER,
                        font_family=FONT_DISPLAY),
                ft.Text(count_label, size=9, color=p["text_dim"], no_wrap=True),
            ],
        ),
    )
    top = ft.Row(
        width=inner_w,
        spacing=11,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[badge, title_col, count_tile],
    )
    field = ft.TextField(
        width=inner_w,
        height=46,
        value=query,
        on_change=lambda e: set_query(e.control.value),       # 即时过滤已加载的
        on_submit=lambda e: page.run_task(lib.refresh, library, e.control.value),  # 回车查全库
        hint_text="搜索曲名或序号，回车查全库",
        hint_style=ft.TextStyle(size=13, color=p["text_faint"]),
        prefix_icon=ft.Icons.SEARCH_ROUNDED,
        text_size=13,
        dense=True,
        content_padding=ft.Padding.symmetric(vertical=10, horizontal=6),
        border={
            ft.ControlState.DEFAULT: ft.OutlineInputBorder(
                side=ft.BorderSide(1, p["surface_border"]),
                border_radius=ft.BorderRadius.all(15),
            ),
            ft.ControlState.FOCUSED: ft.OutlineInputBorder(
                side=ft.BorderSide(1.5, p["sel_text"]),
                border_radius=ft.BorderRadius.all(15),
            ),
        },
        bgcolor=p["surface"],
        color=p["text"],
        cursor_color=ACCENT,
    )

    return ft.Container(
        width=width,
        padding=ft.Padding.symmetric(vertical=14, horizontal=16),
        border_radius=ft.BorderRadius.all(28),
        gradient=ft.LinearGradient(
            begin=ft.Alignment(-1, -1), end=ft.Alignment(1, 1),
            colors=p["hero_gradient"],
        ),
        border=ft.Border.all(1, p["surface_border"]),
        shadow=ft.BoxShadow(
            blur_radius=24, offset=ft.Offset(0, 9),
            color=ft.Colors.with_opacity(0.24 if p["is_dark"] else 0.08, "#000000"),
        ),
        content=ft.Column(
            width=inner_w,
            spacing=10,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[top, field],
        ),
    )


# ============================================================
# 等待 / 失败 / 空：都保持和列表相同的限宽卡片风格
# ============================================================
def _state_card(p: dict, *, width: float, icon, title: str, detail: str,
                tone: str = ACCENT, extra: list[ft.Control] | None = None) -> ft.Container:
    fg = p["sel_text"] if tone == ACCENT else (tone if p["is_dark"] else "#B45309")
    return ft.Container(
        width=width,
        padding=ft.Padding.symmetric(vertical=26, horizontal=20),
        border_radius=ft.BorderRadius.all(26),
        bgcolor=p["surface"],
        border=ft.Border.all(1, p["surface_border"]),
        alignment=ft.Alignment(0, 0),
        content=ft.Column(
            spacing=8,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Container(
                    width=58, height=58,
                    border_radius=ft.BorderRadius.all(29),
                    bgcolor=ft.Colors.with_opacity(0.14, tone),
                    border=ft.Border.all(1, ft.Colors.with_opacity(0.28, tone)),
                    alignment=ft.Alignment(0, 0),
                    content=icon,
                ),
                ft.Container(height=2),
                ft.Text(title, size=16, weight=ft.FontWeight.W_700, color=p["text"],
                        text_align=ft.TextAlign.CENTER),
                ft.Text(detail, size=11.5, color=p["text_dim"], text_align=ft.TextAlign.CENTER),
                *(extra or []),
            ],
        ),
    )


def _loading(p: dict, width: float) -> ft.Container:
    return _state_card(
        p, width=width,
        icon=ft.ProgressRing(width=26, height=26, stroke_width=3, color=p["sel_text"]),
        title="正在同步乐谱库…",
        detail="首次加载会自动缓存，之后断网也能看已下载的乐谱",
    )


def _offline(p: dict, page, library: LibraryState, width: float) -> ft.Container:
    retry = ft.Container(
        margin=ft.Margin.only(top=4),
        padding=ft.Padding.symmetric(vertical=9, horizontal=20),
        border_radius=ft.BorderRadius.all(13),
        gradient=ft.LinearGradient(
            begin=ft.Alignment(-1, 0), end=ft.Alignment(1, 0),
            colors=[ACCENT, "#2DD4BF"],
        ),
        ink=True,
        on_click=lambda e: page.run_task(lib.refresh, library),
        content=ft.Row(
            spacing=6, tight=True, alignment=ft.MainAxisAlignment.CENTER,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.REFRESH_ROUNDED, size=16, color="#04231A"),
                ft.Text("重新加载", size=12.5, weight=ft.FontWeight.W_700, color="#04231A"),
            ],
        ),
    )
    return _state_card(
        p, width=width, tone=WARN,
        icon=ft.Icon(ft.Icons.CLOUD_OFF_ROUNDED, size=28,
                     color=WARN if p["is_dark"] else "#B45309"),
        title="乐谱库暂时连不上",
        detail=(library.error or "连不上服务器")
        + "\n在「我的 → 服务器」确认后台地址后重试",
        extra=[retry],
    )


def _empty(p: dict, query: str, lib_all: tuple, width: float, *,
           on_search_all, on_clear) -> ft.Container:
    extra: list[ft.Control] = []
    if query.strip():
        title = f"没有找到「{query.strip()}」"
        detail = "已加载的乐谱里没有匹配，可以直接搜索全库"
        if on_search_all is not None:
            extra.append(ft.Container(height=4))
            extra.append(ft.Row(
                spacing=8,
                alignment=ft.MainAxisAlignment.CENTER,
                controls=[
                    ft.Container(
                        padding=ft.Padding.symmetric(vertical=8, horizontal=16),
                        border_radius=ft.BorderRadius.all(12),
                        gradient=ft.LinearGradient(
                            begin=ft.Alignment(-1, 0), end=ft.Alignment(1, 0),
                            colors=[ACCENT, "#2DD4BF"],
                        ),
                        ink=True,
                        on_click=on_search_all,
                        content=ft.Text("搜索全库", size=12, weight=ft.FontWeight.W_700,
                                        color="#04231A"),
                    ),
                    ft.Container(
                        padding=ft.Padding.symmetric(vertical=8, horizontal=16),
                        border_radius=ft.BorderRadius.all(12),
                        bgcolor=p["track_bg"],
                        border=ft.Border.all(1, p["surface_border"]),
                        ink=True,
                        on_click=on_clear,
                        content=ft.Text("清空搜索", size=12, color=p["text_dim"]),
                    ),
                ],
            ))
    else:
        title = "乐谱库还是空的"
        detail = "稍后重试，或在后台曲库添加乐谱"
    return _state_card(
        p, width=width,
        icon=ft.Icon(ft.Icons.SEARCH_OFF_ROUNDED, size=28,
                     color=ft.Colors.with_opacity(0.9, p["text_dim"])),
        title=title, detail=detail, tone=ACCENT, extra=extra,
    )


def _detail_loading(p: dict, title: str, width: float) -> ft.Container:
    return _state_card(
        p, width=width,
        icon=ft.ProgressRing(width=26, height=26, stroke_width=3, color=p["sel_text"]),
        title="正在翻开乐谱…",
        detail=title,
    )


def _detail_error(p: dict, library: LibraryState, *, title: str,
                  on_back, width: float) -> ft.Container:
    back = ft.Container(
        margin=ft.Margin.only(top=4),
        padding=ft.Padding.symmetric(vertical=8, horizontal=18),
        border_radius=ft.BorderRadius.all(12),
        bgcolor=ft.Colors.with_opacity(0.14, ACCENT),
        border=ft.Border.all(1, ft.Colors.with_opacity(0.30, ACCENT)),
        ink=True,
        on_click=lambda e: on_back(),
        content=ft.Row(
            spacing=5, tight=True,
            controls=[
                ft.Icon(ft.Icons.ARROW_BACK_ROUNDED, size=15, color=p["sel_text"]),
                ft.Text("返回乐谱列表", size=12, weight=ft.FontWeight.W_600, color=p["sel_text"]),
            ],
        ),
    )
    return _state_card(
        p, width=width, tone=WARN,
        icon=ft.Icon(ft.Icons.ERROR_OUTLINE_ROUNDED, size=28,
                     color=WARN if p["is_dark"] else "#B45309"),
        title=f"《{title}》暂时打不开",
        detail=library.detail_error or "稍后再试",
        extra=[back],
    )


# ============================================================
# 列表网格 + 封面卡片
# ============================================================
def _grid(p: dict, page, shown, *, on_open, library: LibraryState,
          width: float) -> ft.GridView:
    h = min(GRID_MAX_HEIGHT, max(320.0, _window_h(page) - GRID_TOP_OFFSET))

    def on_scroll(e):
        """快滚到底就拉下一页；load_more 内部有 loading 保护，重复触发无副作用"""
        if e.max_scroll_extent and e.pixels >= e.max_scroll_extent - 160:
            page.run_task(lib.load_more, library)

    return ft.GridView(
        width=width,
        height=h,
        max_extent=GRID_MAX_EXTENT,
        child_aspect_ratio=CARD_ASPECT,
        spacing=12,
        run_spacing=13,
        on_scroll=on_scroll,
        controls=[_card(p, s, on_open) for s in shown],
    )


def _card(p: dict, song: lib.Song, on_open) -> ft.Container:
    # 封面保持白纸感（谱子本身就是白纸黑字），加载中也不闪白块
    cover = ft.Container(
        expand=True,
        bgcolor=PAPER,
        border_radius=ft.BorderRadius.all(11),
        clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
        border=ft.Border.all(1, ft.Colors.with_opacity(0.08, ft.Colors.BLACK)),
        alignment=ft.Alignment(0, 0),
        content=ft.Image(
            src=song.cover or "",
            fit=ft.BoxFit.CONTAIN,
            cache_width=COVER_CACHE_W,
            filter_quality=ft.FilterQuality.MEDIUM,
        ),
    )
    meta = ft.Row(
        spacing=4,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[
            ft.Container(
                padding=ft.Padding.symmetric(vertical=2, horizontal=7),
                border_radius=ft.BorderRadius.all(8),
                bgcolor=p["sel_bg"],
                content=ft.Text(f"#{song.number:03d}", size=9.5,
                                weight=ft.FontWeight.W_600, color=p["sel_text"],
                                font_family=FONT_DISPLAY),
            ),
            ft.Container(expand=True),
            ft.Icon(ft.Icons.AUTO_STORIES_ROUNDED, size=11, color=p["text_faint"]),
            ft.Text(f"{song.page_count} 页", size=10, color=p["text_faint"]),
        ],
    )
    return ft.Container(
        bgcolor=p["surface"],
        border_radius=ft.BorderRadius.all(20),
        border=ft.Border.all(1, p["surface_border"]),
        padding=ft.Padding.all(8),
        ink=True,
        animate=ft.Animation(200, ft.AnimationCurve.EASE_OUT),
        tooltip=f"{song.title} · {song.page_count} 页",
        on_click=lambda e: on_open(song.key),
        content=ft.Column(
            expand=True,
            spacing=6,
            tight=True,
            controls=[
                cover,
                ft.Text(song.title, size=13.5, weight=ft.FontWeight.W_600,
                        color=p["text"], max_lines=1,
                        overflow=ft.TextOverflow.ELLIPSIS, no_wrap=True),
                meta,
            ],
        ),
    )


# ============================================================
# 看谱态：同宽渐变工具栏 + 页码胶囊 + 一屏看整页的纸
# ============================================================
def _reader(p: dict, page, song: lib.Song | None, pages: tuple[str, ...],
            index: int, set_index, *, on_back, width: float) -> ft.Container:
    title = song.title if song else "乐谱"
    number = song.number if song else 0

    # 一屏看整整一页：宽度取「内容区宽度」与「按可用高度反推的宽度」的小者。
    avail_w = width
    avail_h = max(320.0, _window_h(page) - READER_CHROME_H)
    paper_w = min(avail_w, avail_h * PAPER_ASPECT)
    paper_h = paper_w / PAPER_ASPECT
    inner_w, inner_h = paper_w - 8, paper_h - 8           # 减掉纸内 padding(4)
    cache_w = int(min(PAGE_CACHE_W, max(750.0, paper_w * 3)))

    night = bool(p["is_dark"])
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
                        width=inner_w,
                        height=inner_h,
                        fit=ft.BoxFit.CONTAIN,
                        cache_width=cache_w,
                        filter_quality=ft.FilterQuality.HIGH,
                        **invert,
                    ),
                ),
            )
            for src in pages
        ],
    )
    paper = ft.Container(
        width=paper_w,
        height=paper_h,
        bgcolor=NIGHT_BG if night else PAPER,
        border_radius=ft.BorderRadius.all(18),
        border=ft.Border.all(
            1, ft.Colors.with_opacity(0.16, ft.Colors.WHITE) if night else p["surface_border"]
        ),
        clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
        shadow=ft.BoxShadow(
            blur_radius=20 if night else 28,
            spread_radius=0,
            color=ft.Colors.with_opacity(0.32 if night else 0.42, ft.Colors.BLACK),
            offset=ft.Offset(0, 10),
        ),
        content=view,
    )

    controls: list[ft.Control] = [
        _reader_bar(p, title, number, pages, index, on_back, width=paper_w)
    ]
    if len(pages) > 1:
        controls.append(_page_chips(p, pages, index, set_index))
    controls.append(ft.Text(
        "双指或滚轮缩放 · 左右滑动或点页码翻页" if len(pages) > 1
        else "双指或滚轮缩放查看谱面细节",
        size=10.5, color=p["text_faint"], text_align=ft.TextAlign.CENTER,
    ))
    controls.append(ft.Row([paper], alignment=ft.MainAxisAlignment.CENTER))

    return ft.Container(
        width=paper_w,
        alignment=ft.Alignment(0, -1),
        content=ft.Column(
            width=paper_w,
            spacing=10,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=controls,
        ),
    )


def _reader_bar(p: dict, title: str, number: int, pages: tuple[str, ...],
                index: int, on_back, *, width: float) -> ft.Control:
    back = ft.Container(
        width=38, height=38,
        border_radius=ft.BorderRadius.all(13),
        bgcolor=p["track_bg"],
        border=ft.Border.all(1, p["surface_border"]),
        alignment=ft.Alignment(0, 0),
        ink=True,
        tooltip="返回乐谱列表",
        on_click=lambda e: on_back(),
        content=ft.Icon(ft.Icons.ARROW_BACK_ROUNDED, size=20, color=p["text"]),
    )
    return ft.Container(
        width=width,
        padding=ft.Padding.symmetric(vertical=9, horizontal=9),
        border_radius=ft.BorderRadius.all(22),
        gradient=ft.LinearGradient(
            begin=ft.Alignment(-1, -1), end=ft.Alignment(1, 1),
            colors=p["hero_gradient"],
        ),
        border=ft.Border.all(1, p["surface_border"]),
        shadow=ft.BoxShadow(
            blur_radius=20, offset=ft.Offset(0, 8),
            color=ft.Colors.with_opacity(0.24 if p["is_dark"] else 0.08, "#000000"),
        ),
        content=ft.Row(
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                back,
                ft.Column(
                    spacing=0, tight=True, expand=True,
                    controls=[
                        ft.Text(title, size=16, weight=ft.FontWeight.W_700,
                                color=p["text"], no_wrap=True,
                                overflow=ft.TextOverflow.ELLIPSIS),
                        ft.Text(f"#{number} · 共 {len(pages)} 页",
                                size=10.5, color=p["text_dim"], no_wrap=True),
                    ],
                ),
                ft.Container(
                    padding=ft.Padding.symmetric(vertical=5, horizontal=10),
                    border_radius=ft.BorderRadius.all(11),
                    bgcolor=ft.Colors.with_opacity(0.14, ACCENT),
                    border=ft.Border.all(1, ft.Colors.with_opacity(0.34, ACCENT)),
                    content=ft.Text(f"{index + 1} / {len(pages)}", size=11,
                                    weight=ft.FontWeight.W_700, color=p["sel_text"],
                                    font_family=FONT_DISPLAY),
                ),
            ],
        ),
    )


def _page_chips(p: dict, pages: tuple[str, ...], index: int, set_index) -> ft.Row:
    def chip(i: int) -> ft.Container:
        on = i == index
        style = dict(
            gradient=ft.LinearGradient(
                begin=ft.Alignment(-1, 0), end=ft.Alignment(1, 0),
                colors=[ACCENT, "#2DD4BF"],
            ),
            border=ft.Border.all(1, ft.Colors.with_opacity(0.35, ACCENT)),
        ) if on else dict(
            bgcolor=p["surface"],
            border=ft.Border.all(1, p["surface_border"]),
        )
        return ft.Container(
            width=38, height=34,
            alignment=ft.Alignment(0, 0),
            border_radius=ft.BorderRadius.all(12),
            ink=True,
            animate=ft.Animation(180, ft.AnimationCurve.EASE_OUT),
            on_click=lambda e, i=i: set_index(i),
            tooltip=f"第 {i + 1} 页",
            **style,
            content=ft.Text(str(i + 1), size=12,
                            weight=ft.FontWeight.W_700 if on else ft.FontWeight.W_500,
                            color="#04231A" if on else p["text_dim"]),
        )

    return ft.Row(
        width=None, wrap=True, spacing=7, run_spacing=7,
        alignment=ft.MainAxisAlignment.CENTER,
        controls=[chip(i) for i in range(len(pages))],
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
