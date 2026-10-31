"""services/library.py —— 曲库（后台曲谱服务 + 本机缓存）

歌谱不再打进安装包：曲库放后台（Stratum-Single 的 ``GET /v1/score/songs``，公开只读、
游客也能看），客户端只留最近一次拿到的列表。断网时用缓存照旧翻谱。

三条都是踩出来的：

  - **接口给的是相对路径**（``/media/...``），绝对地址在这里拼。服务器地址能在
    「我的 → 服务器」里改，所以缓存存**原始载荷**、URL 每次按当前基址重拼 ——
    换了地址图片就跟着换，不用清缓存。
  - **失败不覆盖缓存**：拉不到就保留上次的歌（离线优先，和登录态一样，断网不该把
    已缓存的歌谱一起弄没）。
  - **脏数据一律跳过**：少页 / 没页的歌在列表里没有意义，不该让整页崩掉。

后台那端的表结构与上传逻辑见 Stratum-Single 的 ``app/modules/score``。
"""

import json
from dataclasses import dataclass
from pathlib import Path

from models.settings import data_dir
from services import api

#: 列表缓存（整段载荷，约 100KB）。放普通文件而不是系统保管箱 —— 那个塞不下这么大的值。
CACHE_FILE = "songbook.json"


@dataclass(frozen=True)
class Song:
    key: str                    # 曲谱 id（后台主键）
    number: int                 # 曲库序号（列表按它排）
    title: str
    cover: str | None           # 封面（后台生成的 400px 缩略图，绝对 URL）
    pages: tuple[str, ...]      # 每页绝对 URL，直接喂 ft.Image(src=)


# ============================================================
# 载荷 → 歌（唯一的解析入口）
# ============================================================
def _absolute(url, base: str) -> str:
    """相对路径拼基址；已经是绝对地址（s3 签名 URL）原样返回"""
    text = url if isinstance(url, str) else ""
    if not text:
        return ""
    if "://" in text:
        return text
    return f"{base.rstrip('/')}/{text.lstrip('/')}"


def parse(payload: dict, base: str | None = None) -> tuple[Song, ...]:
    """后台载荷 → ``tuple[Song, ...]``（``base`` 默认取当前服务器地址）"""
    root = (base or api.base_url()).rstrip("/")
    found: list[Song] = []
    raw_songs = payload.get("songs") if isinstance(payload, dict) else None
    for raw in raw_songs or []:
        if not isinstance(raw, dict):
            continue
        pages = tuple(
            url
            for url in (
                _absolute(page.get("url"), root)
                for page in (raw.get("pages") or [])
                if isinstance(page, dict)
            )
            if url
        )
        if not pages:                       # 没页的歌在列表里没有意义
            continue
        found.append(
            Song(
                key=str(raw.get("id") or ""),
                number=int(raw.get("number") or 0),
                title=str(raw.get("title") or raw.get("id") or ""),
                cover=_absolute(raw.get("coverUrl"), root) or pages[0],
                pages=pages,
            )
        )
    return tuple(found)


# ============================================================
# 缓存（原始载荷，不是 Song —— 换服务器地址后 URL 要重拼）
# ============================================================
def _cache_path() -> Path:
    return data_dir() / CACHE_FILE


def read_cache() -> dict:
    """读缓存；不存在 / 坏了都当空（首次启动就是这样）"""
    try:
        data = json.loads(_cache_path().read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_cache(payload: dict):
    """整段覆盖写。失败只影响下次冷启动，不该打断本次使用。"""
    try:
        path = _cache_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False), "utf-8")
    except OSError:
        pass


# ============================================================
# 对外：加载（state 由页面订阅）
# ============================================================
async def refresh(state) -> bool:
    """拉一次曲库并更新 ``state``；失败保留旧数据，只把原因写进 ``state.error``"""
    state.loading = True
    try:
        payload = await api.songs()
    except api.ApiError as ex:
        state.error = ex.message
        return False
    except Exception as ex:  # noqa: BLE001 —— 后台任务抛别的错也不该把界面带崩
        state.error = f"曲库加载失败（{type(ex).__name__}）"
        print(f"[library] refresh failed: {type(ex).__name__}: {ex}", flush=True)
        return False
    finally:
        state.loading = False

    state.set_songs(parse(payload))
    write_cache(payload)
    return True


async def bootstrap(state):
    """启动时调一次：先让缓存出内容（离线秒开），再拉一次新的

    整个函数不抛异常：它跑在 ``page.run_task`` 里，异常冒出去会落到 Flet 的
    事件循环上，表现是「界面卡住、点什么都没反应」，很难查。
    """
    try:
        cached = read_cache()
        if cached:
            songs = parse(cached)
            if songs:
                state.set_songs(songs)
        await refresh(state)
    except Exception as ex:  # noqa: BLE001
        state.error = f"曲库加载失败（{type(ex).__name__}）"
        print(f"[library] bootstrap failed: {type(ex).__name__}: {ex}", flush=True)


# ============================================================
# 查询（页面只读这些，不碰载荷）
# ============================================================
def total_pages(lib: tuple[Song, ...]) -> int:
    return sum(len(s.pages) for s in lib)


def search(lib: tuple[Song, ...], query: str) -> list[Song]:
    """按歌名或序号过滤（空查询=全部）"""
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
    "Song",
    "bootstrap",
    "parse",
    "read_cache",
    "refresh",
    "search",
    "song_of",
    "total_pages",
    "write_cache",
]
