"""账号 + 凭据存储的回归测试（全部走接口层，不联网）

用 httpx.MockTransport 顶替真实网络：假服务器按后端的约定回 ``{code, msg, data}`` 信封，
所以这一套测的是**真实链路** —— api 拼地址/拆信封 → accounts 落令牌/推状态 → 页面拿到结果。

不碰真实配置：文件落 pytest 的 tmp_path（FLET_APP_STORAGE_DATA 指过去），
「系统保管箱」用内存里的假实现替身（不需要真插件）。
跑法： uv run pytest tests/accounts_test.py
"""

import json
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

PASSWORD = "guitar123"


# ============================================================
# 替身：系统保管箱 / 假后端
# ============================================================
class FakeStore:
    """假的系统保管箱：只记 key -> JSON 字符串"""

    def __init__(self):
        self.data: dict[str, str] = {}
        self.raise_on_set = False

    async def contains_key(self, key):
        return key in self.data

    async def get(self, key):
        return self.data.get(key)

    async def set(self, key, value):
        if self.raise_on_set:
            raise RuntimeError("keychain locked")
        self.data[key] = value


class FakeServer:
    """按后端契约回的迷你服务器（路径与字段都对齐 app.modules.app_user）"""

    def __init__(self):
        self.users: dict[str, dict] = {}      # username(casefold) -> 记录
        self.tokens: dict[str, str] = {}      # access token -> username
        self.refresh_tokens: dict[str, str] = {}
        self.calls: list[str] = []            # 走过的路径（断言"本地拦截时没发请求"）
        self.offline = False                  # 连不上
        self.broken = False                   # 回一段不是 JSON 的东西
        self._seq = 0

    # ---- httpx 传输 ----
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.calls.append(path)
        if self.offline:
            raise httpx.ConnectError("no route to host", request=request)
        if self.broken:
            return httpx.Response(502, text="<html>bad gateway</html>")

        body = json.loads(request.content or b"{}")
        if path.endswith("/register"):
            return self._register(body)
        if path.endswith("/login"):
            return self._login(body)
        if path.endswith("/refresh"):
            return self._refresh(body)
        if path.endswith("/me"):
            return self._me(request)
        if path.endswith("/logout"):
            return self._ok({"count": 0})
        return httpx.Response(404, json={"code": 40400, "msg": "没有这个接口", "data": None})

    # ---- 各接口 ----
    def _register(self, body: dict) -> httpx.Response:
        name = str(body.get("username") or "").strip()
        key = name.casefold()
        if key in self.users:
            return httpx.Response(409, json={"code": 40900, "msg": "该用户名已被占用", "data": None})
        self.users[key] = {"username": name, "password": body.get("password"), "nickname": name}
        return self._ok(self._issue(self.users[key]), status=201)

    def _login(self, body: dict) -> httpx.Response:
        key = str(body.get("username") or "").strip().casefold()
        record = self.users.get(key)
        if record is None or record["password"] != body.get("password"):
            return httpx.Response(401, json={"code": 40101, "msg": "用户名或密码错误", "data": None})
        return self._ok(self._issue(record))

    def _refresh(self, body: dict) -> httpx.Response:
        name = self.refresh_tokens.pop(str(body.get("refreshToken") or ""), None)
        if name is None:
            return httpx.Response(401, json={"code": 40112, "msg": "凭证无效", "data": None})
        return self._ok(self._issue(self.users[name.casefold()]))

    def _me(self, request: httpx.Request) -> httpx.Response:
        token = request.headers.get("authorization", "")[len("Bearer "):]
        name = self.tokens.get(token)
        if name is None:
            return httpx.Response(401, json={"code": 40112, "msg": "凭证无效", "data": None})
        record = self.users[name.casefold()]
        return self._ok({"id": "u-1", "username": record["username"],
                         "nickname": record["nickname"], "avatarUrl": None})

    # ---- 工具 ----
    def _issue(self, record: dict) -> dict:
        self._seq += 1
        token, refresh = f"access-{self._seq}", f"refresh-{self._seq}"
        self.tokens[token] = record["username"]
        self.refresh_tokens[refresh] = record["username"]
        return {"token": token, "refreshToken": refresh, "userId": "u-1"}

    @staticmethod
    def _ok(data: dict, *, status: int = 200) -> httpx.Response:
        return httpx.Response(status, json={"code": 200, "msg": "成功", "data": data})


# ============================================================
# 夹具
# ============================================================
@pytest.fixture()
def store(tmp_path, monkeypatch):
    """每个用例都从「没有保管箱、没有会话」开始（store 只用来确认没落文件）"""
    monkeypatch.setenv("FLET_APP_STORAGE_DATA", str(tmp_path))
    from models.settings import settings_state
    from models.state import session_state
    from services import accounts, api, credentials

    monkeypatch.setattr(credentials, "_storage", None)
    monkeypatch.setattr(credentials, "_usable", False)
    monkeypatch.setattr(accounts, "_state", {"token": "", "refresh": "", "user": "",
                                             "nickname": "", "avatar": ""})
    api.configure(transport=None, base_url=None)
    settings_state.server = "http://127.0.0.1:8000"
    settings_state.nickname = "吉他手"
    settings_state.avatar = "🎸"
    session_state.set()
    return tmp_path


@pytest.fixture()
def acc(store):
    from services import accounts
    return accounts


@pytest.fixture()
def server(store):
    """把接口层接到假服务器上（base_url 固定，避免用例互相污染端口）"""
    from services import api
    fake = FakeServer()
    api.configure(transport=fake.transport(), base_url="http://testserver")
    return fake


@pytest.fixture()
def secure(store, monkeypatch):
    """把后端切成「系统保管箱可用」"""
    from services import credentials
    fake = FakeStore()
    monkeypatch.setattr(credentials, "_storage", fake)
    monkeypatch.setattr(credentials, "_usable", True)
    return fake


def session_in(fake: "FakeStore") -> dict:
    """保管箱里那份会话（值是一段 JSON 字符串）；没有就是空 dict"""
    raw = fake.data.get("session")
    return json.loads(raw) if raw else {}


# ============================================================
# 注册 / 登录
# ============================================================
async def test_register_then_session_is_stored(acc, server, secure):
    from models.state import session_state

    ok, message, account = await acc.register("月间", PASSWORD)
    assert ok, message
    assert account.username == "月间" and account.nickname == "月间"
    assert session_state.signed_in()

    data = session_in(secure)
    assert data["token"].startswith("access-")
    assert data["refresh_token"].startswith("refresh-")
    assert data["user"] == "月间"
    assert data["guest"] is False
    # 密码与摘要都不该落到本机
    assert PASSWORD not in json.dumps(data, ensure_ascii=False)
    assert "password" not in data and "hash" not in data


async def test_username_uses_server_nickname(acc, server):
    server.users["月间"] = {"username": "月间", "password": PASSWORD, "nickname": "弹琴的人"}
    ok, message, account = await acc.login("月间", PASSWORD)
    assert ok, message
    assert account.nickname == "弹琴的人"
    assert "弹琴的人" in message


async def test_register_rejects_duplicate(acc, server):
    await acc.register("月间", PASSWORD)
    ok, message, account = await acc.register("月间", PASSWORD)
    assert not ok and account is None
    assert "已被占用" in message


async def test_login_wrong_password(acc, server):
    await acc.register("月间", PASSWORD)
    ok, message, account = await acc.login("月间", "wrong123")
    assert not ok and account is None
    assert "用户名或密码错误" in message


async def test_login_unknown_user(acc, server):
    ok, message, _ = await acc.login("nobody", PASSWORD)
    assert not ok and "用户名或密码错误" in message


async def test_empty_input_is_rejected_locally(acc, server):
    ok, message, _ = await acc.login("", "")
    assert not ok and message == "请输入用户名和密码"
    assert server.calls == []          # 没联网就拦下来了


async def test_weak_password_never_reaches_server(acc, server):
    ok, message, _ = await acc.register("月间", "abcdefgh")     # 没有数字
    assert not ok and "字母和数字" in message
    assert server.calls == []


async def test_offline_message_is_actionable(acc, server):
    server.offline = True
    ok, message, _ = await acc.login("月间", PASSWORD)
    assert not ok
    assert "连不上服务器" in message


async def test_broken_response_is_reported(acc, server):
    server.broken = True
    ok, message, _ = await acc.login("月间", PASSWORD)
    assert not ok and "看不懂" in message


async def test_password_strength_rules(acc):
    assert "至少 8 位" in acc.check_password("abc1")
    assert "字母和数字" in acc.check_password("abcdefgh")
    assert "字母和数字" in acc.check_password("12345678")
    assert acc.check_password(PASSWORD) == ""


def test_username_rules(acc):
    assert acc.check_username("月间") == ""
    assert acc.check_username("a") != ""
    assert acc.check_username("月 间") != ""
    assert acc.check_username("月间!") != ""
    assert acc.check_username("x" * 21) != ""


# ============================================================
# 令牌：续期
# ============================================================
async def test_keep_alive_refreshes_tokens(acc, server, secure):
    await acc.register("月间", PASSWORD)
    old = session_in(secure)["token"]

    assert await acc.keep_alive() is True
    assert "/v1/app/auth/refresh" in server.calls
    new = session_in(secure)["token"]
    assert new != old and new.startswith("access-")
    # 刷新后新令牌能直接调 /me
    from services import api
    assert (await api.me(new))["username"] == "月间"


async def test_keep_alive_failure_is_silent(acc, server, secure):
    from models.state import session_state

    await acc.register("月间", PASSWORD)
    before = session_in(secure)
    server.offline = True

    assert await acc.keep_alive() is False
    assert session_in(secure)["token"] == before["token"]     # 会话不动
    assert session_state.signed_in()                        # 没把人踢出去


async def test_keep_alive_without_refresh_token(acc, secure):
    assert await acc.keep_alive() is False


# ============================================================
# 登录态：启动恢复 / 游客 / 退出
# ============================================================
async def test_load_restores_session(acc, server, secure):
    from models.settings import settings_state
    from models.state import session_state

    await acc.register("月间", PASSWORD)

    # 模拟重启：内存清空，只剩存储
    acc._forget_state()
    session_state.set()
    settings_state.nickname = "吉他手"

    await acc.load()
    assert session_state.user == "月间"
    assert settings_state.nickname == "月间"


async def test_load_drops_session_without_token(acc, secure):
    from models.state import session_state

    # 保管箱里只有用户名、没有令牌（旧版本残留 / 被手工清过）
    secure.data["session"] = json.dumps({"user": "月间", "guest": False})
    await acc.load()
    assert not session_state.signed_in()      # 没令牌 = 没登录，别装得像登录了


async def test_guest_session(acc, secure):
    from models.state import session_state

    await acc.enter_guest()
    assert session_state.guest and not session_state.signed_in()
    assert session_in(secure) == {"user": "", "guest": True}


async def test_sign_out_clears_everything(acc, server, secure):
    from models.settings import settings_state
    from models.state import session_state

    await acc.register("月间", PASSWORD)
    await acc.sign_out()

    assert not session_state.signed_in() and not session_state.guest
    assert settings_state.nickname == "吉他手"
    stored = session_in(secure)
    assert stored == {"user": "", "guest": False}
    assert "/v1/app/auth/logout" in server.calls


async def test_guest_can_go_back_to_login(acc, secure):
    from models.state import session_state

    await acc.enter_guest()
    await acc.back_to_login()
    assert not session_state.open_app()


# ============================================================
# 服务器地址
# ============================================================
def test_server_address_is_normalised(acc):
    from core.constants import API_BASE_URL
    from models.settings import settings_state

    settings_state.set_server("192.168.1.10:8000/")
    assert acc.server() == "http://192.168.1.10:8000"
    settings_state.set_server("")
    assert acc.server() == API_BASE_URL        # 清空 → 回默认（meridian 的 9000）


async def test_requests_go_to_configured_server(acc, server, secure):
    """base_url 复位后，请求应该打到 settings 里的地址"""
    from services import api
    from models.settings import settings_state

    api.configure(transport=server.transport(), base_url=None)
    settings_state.set_server("127.0.0.1:9999")

    seen: list[str] = []
    original = server.handle

    def spy(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return original(request)

    api.configure(transport=httpx.MockTransport(spy), base_url=None)
    await acc.register("月间", PASSWORD)
    assert seen and seen[0].startswith("http://127.0.0.1:9999/v1/app/auth/register")


# ============================================================
# 系统保管箱后端
# ============================================================
async def test_secure_backend_keeps_tokens_out_of_files(acc, server, secure, store):
    await acc.register("月间", PASSWORD)
    assert json.loads(secure.data["session"])["user"] == "月间"
    assert not (store / "session.json").exists()      # 保管箱可用时不落盘


async def test_missing_backend_writes_nothing(acc, server, store):
    """保管箱不可用时：本次会话照常可用，但**不落任何明文文件**（也不再生成旧的 session/accounts.json）"""
    from models.state import session_state
    from services import credentials

    assert credentials.backend() == "不可用（登录态不落盘）"

    ok, message, _ = await acc.register("月间", PASSWORD)
    assert ok, message
    assert session_state.signed_in()                  # 内存态正常

    assert list(store.glob("*.json")) == []           # 本机什么都没写
    assert await credentials.write("session", {"token": "x"}) is False
