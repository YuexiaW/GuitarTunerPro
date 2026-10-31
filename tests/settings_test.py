"""settings_state.load() 的服务器地址迁移

8000 是旧版本的默认值（那上面通常是别的网关，只回 502），所以存着它等于「用户
没改过」，要跟着新默认 9000 走；自定义地址（局域网 IP / 域名）必须原样保留。
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from core.constants import API_BASE_URL, LEGACY_API_BASE_URLS  # noqa: E402


@pytest.fixture()
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("FLET_APP_STORAGE_DATA", str(tmp_path))
    from models.settings import settings_state

    # path() 会缓存第一次算出的路径；单例在别的用例里用过就指向别的 tmp_path
    monkeypatch.delattr(settings_state, "_path", raising=False)
    monkeypatch.setattr(settings_state, "server", API_BASE_URL)   # 每个用例从默认值起
    yield settings_state, tmp_path


def _write(tmp_path: Path, server: str) -> None:
    (tmp_path / "settings.json").write_text(
        json.dumps({"server": server}, ensure_ascii=False), encoding="utf-8"
    )


def test_default_points_at_meridian_port():
    """常量本身就指向 9000（meridian serve 的默认端口）。"""
    assert API_BASE_URL == "http://127.0.0.1:9000"
    assert "http://127.0.0.1:8000" in LEGACY_API_BASE_URLS


def test_legacy_default_follows_new_default(settings):
    state, tmp_path = settings
    _write(tmp_path, "http://127.0.0.1:8000")

    state.load()

    assert state.server == API_BASE_URL


def test_custom_lan_address_is_respected(settings):
    state, tmp_path = settings
    _write(tmp_path, "http://192.168.1.10:9000")

    state.load()

    assert state.server == "http://192.168.1.10:9000"


def test_legacy_value_with_trailing_slash_is_also_migrated(settings):
    state, tmp_path = settings
    _write(tmp_path, "http://127.0.0.1:8000/")

    state.load()

    assert state.server == API_BASE_URL
