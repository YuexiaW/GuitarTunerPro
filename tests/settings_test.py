"""偏好（models/settings.py）的读写测试

配置走官方 ``ft.SharedPreferences``，所以这里用一个 FakePrefs 顶掉它、一个 FakePage
顶掉 `page.run_task`：

- `load()` 是协程，直接 await；
- `save()` 是同步 fire-and-forget，往 FakePage 里投协程，测试里 `await page.drain()` 收尾。
"""

import asyncio
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from core.constants import A4_STANDARD, API_BASE_URL, LEGACY_API_BASE_URLS  # noqa: E402
from models.settings import SETTINGS_KEY  # noqa: E402


class FakePrefs:
    """ft.SharedPreferences 的替身（值只收 str / int / float / bool / list[str]）"""

    def __init__(self) -> None:
        self.data: dict[str, object] = {}

    async def get(self, key: str):
        return self.data.get(key)

    async def set(self, key: str, value) -> None:
        self.data[key] = value


class FakePage:
    """只实现 main() 用到的 run_task：把协程投到当前事件循环"""

    def __init__(self) -> None:
        self.tasks: list[asyncio.Future] = []

    def run_task(self, handler, *args, **kwargs):
        task = asyncio.ensure_future(handler(*args, **kwargs))
        self.tasks.append(task)
        return task

    async def drain(self) -> None:
        if self.tasks:
            await asyncio.gather(*self.tasks)
            self.tasks.clear()


@pytest.fixture()
def box():
    """(state, prefs, page)：新实例，不污染模块级单例"""
    from models.settings import SettingsState

    prefs = FakePrefs()
    state = SettingsState()
    page = FakePage()
    state.attach(page, prefs)
    return state, prefs, page


def test_default_points_at_meridian_port():
    """常量本身指向 9000（meridian serve 的默认端口），旧默认 8000 在迁移列表里。"""
    assert API_BASE_URL == "http://127.0.0.1:9000"
    assert "http://127.0.0.1:8000" in LEGACY_API_BASE_URLS


async def test_load_reads_stored_settings(box):
    state, prefs, _ = box
    prefs.data[SETTINGS_KEY] = json.dumps(
        {
            "a4": 442.0,
            "nickname": "月间",
            "avatar": "🎵",
            "server": "http://192.168.1.10:9000",
            "sessions": 3,
            "in_tune_hits": 7,
            "first_run": "2026-10-01",
        },
        ensure_ascii=False,
    )

    await state.load()

    assert state.a4 == 442.0
    assert state.nickname == "月间"
    assert state.avatar == "🎵"
    assert state.server == "http://192.168.1.10:9000"
    assert state.sessions == 3 and state.in_tune_hits == 7
    assert state.first_run == "2026-10-01"


async def test_legacy_default_follows_new_default(box):
    state, prefs, _ = box
    prefs.data[SETTINGS_KEY] = json.dumps({"server": "http://127.0.0.1:8000"})

    await state.load()

    assert state.server == API_BASE_URL


async def test_custom_lan_address_is_respected(box):
    state, prefs, _ = box
    prefs.data[SETTINGS_KEY] = json.dumps({"server": "http://192.168.1.10:9000"})

    await state.load()

    assert state.server == "http://192.168.1.10:9000"


async def test_load_without_stored_value_keeps_defaults(box):
    state, _, _ = box

    await state.load()

    assert state.a4 == A4_STANDARD
    assert state.nickname == "吉他手"


async def test_save_writes_whole_payload(box):
    state, prefs, page = box

    state.set_a4(442.0)
    state.set_nickname("  月间  ")
    state.set_server("192.168.1.10:9000/")
    await page.drain()

    payload = json.loads(prefs.data[SETTINGS_KEY])            # type: ignore[arg-type]
    assert payload["a4"] == 442.0
    assert payload["nickname"] == "月间"                     # 去空白
    assert payload["server"] == "http://192.168.1.10:9000"   # 补 scheme、去尾斜杠


async def test_save_is_noop_without_attach():
    """main() 还没 attach（或测试里裸用）时不能炸，也不能写"""
    from models.settings import SettingsState

    state = SettingsState()
    state.set_a4(442.0)                  # 同步回调里不能抛
    assert state.a4 == 442.0


async def test_corrupt_payload_falls_back_to_defaults(box):
    state, prefs, _ = box
    prefs.data[SETTINGS_KEY] = "{不是 JSON"

    await state.load()

    assert state.a4 == A4_STANDARD
