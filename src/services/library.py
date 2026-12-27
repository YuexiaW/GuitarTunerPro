"""services/library.py —— 曲库（后台**分页**接口 + 本机缓存 + 按需拉详情）

曲库在后台（Stratum-Single 的 ``GET /v1/score/songs``，公开只读、游客也能看），
客户端分页滚动加载，搜索下推给服务端；点开某首才拉它的页（列表项不带 pages）。

数据流：

    refresh(state)      第 1 页（换关键词就是重新搜）      列表 3.3KB
    load_more(state)    第 N+1 页追加                     每页 ~3KB
    open_song(state,key) 单首详情（含全部页 URL）          ~0.5KB

缓存放**独立文件** ``<应用数据目录>/songbook.json``（``core/paths.py`` 定目录，
``main()`` 里用官方 ``ft.StoragePaths`` 覆盖成应用支持目录）。整段载荷几十 KB，
塞进 ``SharedPreferences`` 会让那个（桌面端 Flet 应用共用的）键值文件整体变重。

三条都是踩出来的：

  - **接口给的是相对路径**（``/media/...``），绝对地址在这里拼。服务器地址能在
    「我的 → 服务器」里改，所以缓存存**原始载荷**、URL 每次按当前基址重拼。
  - **失败不覆盖缓存**：拉不到就保留已加载的歌（离线优先，断网不该把歌谱弄没）。
  - **脏数据一律跳过**：缺 id / 没标题的项不进列表，别让整页崩掉。
"""

import json
from dataclasses import dataclass
from pathlib import Path

from core.paths import data_dir
from services import api

#: 每页首数（服务端默认 20，客户端显式传，两边保持一致）
PAGE_SIZE = 20
#: 曲库缓存文件名（独立文件，不进 SharedPreferences —— 见模块注释）
CACHE_FILE = "songbook.json"
#: 缓存格式版本：结构变了就换，老缓存直接丢弃（不写迁移代码）
CACHE_VERSION = 2

#: 应用私有目录（``main()`` 里用官方 ``ft.StoragePaths`` 取了注入）
_data_dir: Path | None = None


@dataclass(frozen=True)
class Song:
    """列表项（**不含 pages**）：点开某首才去拉详情里的页"""

    key: str                    # 曲谱 id（后台主键）
    number: int                 # 曲库序号（列表按它排）
    title: str
    page_count: int             # 页数（服务端冗余字段，点开前先显示）
    cover: str | None           # 封面（后台 400px 缩略图，绝对 URL）


# ============================================================
# 缓存文件
# ============================================================
def configure(directory=None) -> None:
    """main() 里注入应用私有目录（官方 ``ft.StoragePaths`` 的 support 目录）"""
    global _data_dir
    _data_dir = Path(directory) if directory else None


def cache_path() -> Path:
    return (_data_dir or data_dir()) / CACHE_FILE


def read_cache() -> dict:
    """读缓存；不存在 / 版本不符 / 坏了都当空"""
    try:
        data = json.loads(cache_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or data.get("version") != CACHE_VERSION:
        return {}
    return data


def write_cache(state):
    """把当前**已加载**的列表落盘（首屏只缓存第一页，滚多少存多少）"""
    payload = {
        "version": CACHE_VERSION,
        "total": state.total,
        "query": state.query,
        "songs": [
            {
                "id": song.key,
                "number": song.number,
                "title": song.title,
                "pageCount": song.page_count,
                "coverUrl": song.cover,
            }
            for song in state.songs
        ],
    }
    try:
        path = cache_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    except OSError as ex:
        print(f"[library] 写缓存失败：{type(ex).__name__}: {ex}", flush=True)


# ============================================================
# 载荷 → 数据结构（唯一的解析入口）
# ============================================================
def _absolute(url, base: str) -> str:
    """相对路径拼基址；已经是绝对地址（s3 签名 URL）原样返回"""
    text = url if isinstance(url, str) else ""
    if not text:
        return ""
    if "://" in text:
        return text
    return f"{base.rstrip('/')}/{text.lstrip('/')}"


def _base(base: str | None) -> str:
    return (base or api.base_url()).rstrip("/")


def parse_page(payload: dict, base: str | None = None) -> tuple[tuple[Song, ...], int, int]:
    """分页载荷 → ``(records, total, current)``"""
    root = _base(base)
    items: list[Song] = []
    for raw in payload.get("records") or []:
        if not isinstance(raw, dict) or not raw.get("id"):
            continue                                   # 脏数据跳过
        items.append(
            Song(
                key=str(raw["id"]),
                number=int(raw.get("number") or 0),
                title=str(raw.get("title") or ""),
                page_count=int(raw.get("pageCount") or 0),
                cover=_absolute(raw.get("coverUrl"), root) or None,
            )
        )
    total = int(payload.get("total") or 0)
    current = int(payload.get("current") or 1)
    return tuple(items), total, current


def parse_cache(payload: dict, base: str | None = None) -> tuple[tuple[Song, ...], int, str]:
    """缓存载荷 → ``(songs, total, query)``（与 parse_page 同构，字段名来自缓存格式）"""
    root = _base(base)
    items = [
        Song(
            key=str(raw["id"]),
            number=int(raw.get("number") or 0),
            title=str(raw.get("title") or ""),
            page_count=int(raw.get("pageCount") or 0),
            cover=_absolute(raw.get("coverUrl"), root) or None,
        )
        for raw in (payload.get("songs") or [])
        if isinstance(raw, dict) and raw.get("id")
    ]
    return tuple(items), int(payload.get("total") or 0), str(payload.get("query") or "")


def parse_detail(payload: dict, base: str | None = None) -> tuple[tuple[str, ...], str]:
    """详情载荷 → ``(pages, title)``"""
    root = _base(base)
    pages = tuple(
        url
        for url in (
            _absolute(page.get("url"), root)
            for page in (payload.get("pages") or [])
            if isinstance(page, dict)
        )
        if url
    )
    return pages, str(payload.get("title") or "")


# ============================================================
# 对外：分页加载
# ============================================================
async def refresh(state, query: str | None = None) -> bool:
    """拉第 1 页（``query`` 给了就换关键词重新搜）；失败保留现有列表。"""
    text = state.query if query is None else query
    state.loading = True
    try:
        payload = await api.songs(1, PAGE_SIZE, text or None)
    except api.ApiError as ex:
        state.error = ex.message
        return False
    except Exception as ex:  # noqa: BLE001 —— 后台任务抛别的错也不该把界面带崩
        state.error = f"曲库加载失败（{type(ex).__name__}）"
        print(f"[library] refresh failed: {type(ex).__name__}: {ex}", flush=True)
        return False
    finally:
        state.loading = False

    songs, total, current = parse_page(payload)
    state.set_page(songs, total=total, page=current, query=text)
    if not text:                      # 只缓存整库快照；搜索结果不覆盖（否则冷启动只剩几条）
        write_cache(state)
    return True


async def load_more(state) -> bool:
    """追加下一页；到底了 / 正在加载就什么都不做。"""
    if state.loading or not state.has_more():
        return False
    state.loading = True
    try:
        payload = await api.songs(state.page + 1, PAGE_SIZE, state.query or None)
    except api.ApiError as ex:
        state.error = ex.message
        return False
    except Exception as ex:  # noqa: BLE001
        state.error = f"加载更多失败（{type(ex).__name__}）"
        print(f"[library] load_more failed: {type(ex).__name__}: {ex}", flush=True)
        return False
    finally:
        state.loading = False

    songs, total, current = parse_page(payload)
    state.set_page(songs, total=total, page=current, query=state.query, append=True)
    if not state.query:
        write_cache(state)
    return True


async def open_song(state, key: str) -> bool:
    """点开某首：拉它的页（详情里有全部页 URL）。"""
    state.detail_key = key
    state.detail_pages = ()
    state.detail_error = ""
    state.detail_loading = True
    try:
        payload = await api.song(key)
    except api.ApiError as ex:
        state.detail_error = ex.message
        return False
    except Exception as ex:  # noqa: BLE001
        state.detail_error = f"打不开这首（{type(ex).__name__}）"
        print(f"[library] open_song failed: {type(ex).__name__}: {ex}", flush=True)
        return False
    finally:
        state.detail_loading = False

    pages, title = parse_detail(payload)
    if not pages:
        state.detail_error = "这首还没有页面"
        return False
    state.detail_title = title
    state.detail_pages = pages
    return True


async def bootstrap(state):
    """启动时调一次：先用缓存出内容（离线秒开），再拉第 1 页

    整个函数不抛异常：它跑在 ``page.run_task`` 里，异常冒出去会落到 Flet 的
    事件循环上，表现是「界面卡住、点什么都没反应」，很难查。
    """
    try:
        cached = read_cache()
        if cached:
            songs, total, query = parse_cache(cached)
            if songs:
                state.set_page(songs, total=total, page=max(1, len(songs) // PAGE_SIZE + 1),
                               query=query)
        await refresh(state)
    except Exception as ex:  # noqa: BLE001
        state.error = f"曲库加载失败（{type(ex).__name__}）"
        print(f"[library] bootstrap failed: {type(ex).__name__}: {ex}", flush=True)


# ============================================================
# 查询（页面只读这些）
# ============================================================
def search(lib: tuple[Song, ...], query: str) -> list[Song]:
    """本地过滤（**只过滤已加载的**，即时反馈）；全库搜索靠 refresh(query) 走服务端"""
    q = (query or "").strip().lower()
    if not q:
        return list(lib)
    return [s for s in lib if q in s.title.lower() or q in str(s.number)]


def song_of(lib: tuple[Song, ...], key: str) -> Song | None:
    for s in lib:
        if s.key == key:
            return s
    return None


__all__ = [
    "CACHE_FILE",
    "CACHE_VERSION",
    "PAGE_SIZE",
    "Song",
    "bootstrap",
    "cache_path",
    "configure",
    "load_more",
    "open_song",
    "parse_cache",
    "parse_detail",
    "parse_page",
    "read_cache",
    "refresh",
    "search",
    "song_of",
    "write_cache",
]
