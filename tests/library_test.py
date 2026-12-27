"""曲库（services/library.py）回归测试：载荷解析、缓存往返、离线回退

全部走接口层（httpx.MockTransport 顶替真实网络），假服务器按后端的
``{code, msg, data}`` 信封回 ``/v1/score/songs``：
    api 拼地址 → library.parse 解析 → state 更新 / 缓存落盘。

不联网、不碰真实配置：数据目录指到 pytest 的 tmp_path。
跑法： uv run pytest tests/library_test.py
"""

import json
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from models.state import LibraryState  # noqa: E402  （必须在 sys.path 之后导入）

BASE = "http://tuner.test"

#: 后台 /v1/score/songs 的 data（字段与 app.modules.score.schemas 对齐）
PAYLOAD = {
    "total": 2,
    "pages": 3,
    "songs": [
        {
            "id": "s1",
            "number": 101,
            "title": "水星记",
            "pageCount": 2,
            "coverUrl": "/media/scores/s1/cover.jpg",
            "pages": [
                {"pageNo": 1, "url": "/media/scores/s1/p001.png", "width": 2480, "height": 3507},
                {"pageNo": 2, "url": "/media/scores/s1/p002.png", "width": 2480, "height": 3507},
            ],
        },
        {
            "id": "s2",
            "number": 1,
            "title": "后来",
            "pageCount": 1,
            "coverUrl": "/media/scores/s2/cover.jpg",
            "pages": [{"pageNo": 1, "url": "/media/scores/s2/p001.png"}],
        },
    ],
}


class FakeScoreServer:
    """只实现 ``GET /v1/score/songs``；``offline`` 用来演断网。"""

    def __init__(self):
        self.offline = False
        self.payload = PAYLOAD
        self.calls: list[str] = []

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request.url.path)
        if self.offline:
            raise httpx.ConnectError("no route to host", request=request)
        if request.url.path.endswith("/v1/score/songs"):
            return httpx.Response(200, json={"code": 200, "msg": "曲库", "data": self.payload})
        return httpx.Response(404, json={"code": 40400, "msg": "没有这个接口", "data": None})


@pytest.fixture()
def env(tmp_path):
    """接口层 → 假服务器；缓存目录 → tmp_path（songbook.json 是独立文件）"""
    from services import api, library

    server = FakeScoreServer()
    api.configure(transport=server.transport(), base_url=BASE)
    library.configure(tmp_path)          # 对应 main() 里注入的 StoragePaths 目录
    yield server, library, tmp_path
    library.configure(None)
    api.configure(transport=None, base_url=None)


def _state():
    return LibraryState()


# ============================================================
# 解析：相对路径拼基址 / 脏数据跳过 / 封面兜底
# ============================================================
def test_parse_builds_absolute_urls(env):
    _, library, _ = env
    songs = library.parse(PAYLOAD, BASE)

    assert [s.title for s in songs] == ["水星记", "后来"]
    assert songs[0].pages == (
        f"{BASE}/media/scores/s1/p001.png",
        f"{BASE}/media/scores/s1/p002.png",
    )
    assert songs[0].cover == f"{BASE}/media/scores/s1/cover.jpg"
    assert library.total_pages(songs) == 3


def test_parse_keeps_absolute_urls_and_skips_empty_songs(env):
    """已经是绝对地址（s3 签名 URL）不要重复拼；没页的歌整首丢掉。"""
    _, library, _ = env
    payload = {
        "songs": [
            {
                "id": "s3",
                "number": 3,
                "title": "签名的",
                "pages": [{"pageNo": 1, "url": "https://bucket.example/x.png?sig=abc"}],
            },
            {"id": "s4", "number": 4, "title": "没页的", "pages": []},
            {"id": "s5", "number": 5, "title": "坏页的", "pages": [{"pageNo": 1}]},
            "这不是字典",
        ]
    }
    songs = library.parse(payload, BASE)

    assert [s.title for s in songs] == ["签名的"]
    assert songs[0].pages == ("https://bucket.example/x.png?sig=abc",)
    assert songs[0].cover == "https://bucket.example/x.png?sig=abc"   # 没封面 → 用第一页


# ============================================================
# 加载：成功写缓存 / 失败保留旧数据
# ============================================================
@pytest.mark.asyncio
async def test_refresh_updates_state_and_writes_cache(env):
    server, library, data_dir = env
    state = _state()

    ok = await library.refresh(state)

    assert ok is True
    assert state.loaded is True
    assert [s.title for s in state.songs] == ["水星记", "后来"]
    assert server.calls == ["/v1/score/songs"]
    cache = json.loads((data_dir / library.CACHE_FILE).read_text(encoding="utf-8"))
    assert cache["total"] == 2


@pytest.mark.asyncio
async def test_refresh_failure_keeps_previous_songs(env):
    """断网不该把已经拿到的曲库弄没，只记一条离线原因。"""
    server, library, _ = env
    state = _state()
    await library.refresh(state)
    before = state.songs

    server.offline = True
    ok = await library.refresh(state)

    assert ok is False
    assert state.songs == before
    assert state.error                     # "连不上服务器（…）"
    assert state.loaded is True


# ============================================================
# 启动：先出缓存，再刷新
# ============================================================
@pytest.mark.asyncio
async def test_bootstrap_uses_cache_when_offline(env):
    server, library, _ = env
    warm = _state()
    await library.refresh(warm)            # 先联网拿一次，写入缓存

    server.offline = True                  # 模拟冷启动时没网
    cold = _state()
    await library.bootstrap(cold)

    assert [s.title for s in cold.songs] == ["水星记", "后来"]
    assert cold.error                      # 仍然标出离线


@pytest.mark.asyncio
async def test_bootstrap_without_cache_surfaces_error(env):
    server, library, _ = env
    server.offline = True
    state = _state()

    await library.bootstrap(state)

    assert state.songs == ()
    assert state.loaded is False
    assert "连不上服务器" in state.error


# ============================================================
# 查询
# ============================================================
def test_search_by_title_and_number(env):
    _, library, _ = env
    songs = library.parse(PAYLOAD, BASE)

    assert [s.title for s in library.search(songs, "水星")] == ["水星记"]
    assert [s.title for s in library.search(songs, "101")] == ["水星记"]
    assert len(library.search(songs, "")) == 2
    assert library.search(songs, "不存在的歌") == []
    assert library.song_of(songs, "s2").title == "后来"
    assert library.song_of(songs, "nope") is None
