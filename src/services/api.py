"""services/api.py —— 后端接口客户端（Stratum-Single / Meridian）

账号在服务器上，客户端只负责发请求。这一层只做三件事：拼 URL、拆信封、把失败翻译成
一句能直接显示的中文 —— 登录态与令牌落盘在 services/accounts.py。

服务端约定（app.modules.app_user.routes）：
    POST /v1/app/auth/register   {username, password, nickname?, email?} → {token, refreshToken, userId}
    POST /v1/app/auth/login      {username, password}                   → {token, refreshToken}
    POST /v1/app/auth/refresh    {refreshToken}                         → {token, refreshToken}
    GET  /v1/app/auth/me         Bearer                                 → {id, username, nickname, avatarUrl, ...}
    POST /v1/app/auth/logout     Bearer                                 → {count}

所有响应都是 ``{code, msg, data}`` 信封，**出错时也带信封**（所以文案直接用 msg，
不用自己编「服务器开小差」那类假话）。

基址取 settings_state.server（默认 http://127.0.0.1:8000，「我的 → 服务器」可改）。

测试注入：``configure(transport=..., base_url=...)`` 换掉底层 httpx 传输（MockTransport），
生产路径永远是真实网络。
"""

from __future__ import annotations

import asyncio
import math

import httpx

from core.constants import (
    API_AUTH_PREFIX,
    API_BASE_URL,
    API_SCORE_PREFIX,
    API_TIMEOUT,
    API_TUNER_PREFIX,
    API_TUNER_TIMEOUT,
)
from models.settings import settings_state

#: 令牌失效的业务码（服务端 auth exceptions）：40111 过期 / 40112 无效
TOKEN_INVALID_CODES = frozenset({40111, 40112})

_transport: httpx.AsyncBaseTransport | None = None   # 测试替身，生产恒为 None
_base_url: str | None = None                         # 测试用固定基址

# 复用一个 AsyncClient：
#   1) httpx 默认 trust_env=True 会读取 Windows 系统代理，把本机 127.0.0.1:9000
#      的接口也绕进 Clash 等代理（实测单次多 ~2 秒，首次打开乐谱甚至十几秒）；
#   2) 每次新建 AsyncClient 还要重新初始化 SSL 上下文，约 1 秒；
# 所以这里关闭环境/系统代理并复用连接池。测试的 MockTransport 变动时重建即可。
_client: httpx.AsyncClient | None = None
_client_loop: asyncio.AbstractEventLoop | None = None
_client_transport: httpx.AsyncBaseTransport | None = None


class ApiError(Exception):
    """接口失败：``message`` 已经是可以直接显示给用户的中文"""

    def __init__(self, message: str, *, code: int = 0, status: int = 0):
        super().__init__(message)
        self.message = message
        self.code = code        # 信封里的业务码（如 40112），网络层失败时为 0
        self.status = status    # HTTP 状态码，网络层失败时为 0

    def token_invalid(self) -> bool:
        """是不是「令牌失效」（过期 / 无效），而不是密码错、服务器挂了"""
        return self.code in TOKEN_INVALID_CODES or (self.code == 0 and self.status == 401)


def configure(*, transport: httpx.AsyncBaseTransport | None = None, base_url: str | None = None):
    """换传输层 / 固定基址（只给测试用；传 None 复位）"""
    global _transport, _base_url, _client, _client_loop, _client_transport
    _transport, _base_url = transport, base_url
    # 测试可能换 MockTransport 或换事件循环，旧连接池不能继续用
    _client, _client_loop, _client_transport = None, None, None


def _get_client() -> httpx.AsyncClient:
    """当前事件循环上的共享客户端（懒创建；换循环/换测试 transport 时重建）。"""
    global _client, _client_loop, _client_transport
    loop = asyncio.get_running_loop()
    if (_client is None or _client.is_closed or _client_loop is not loop
            or _client_transport is not _transport):
        _client = httpx.AsyncClient(
            timeout=API_TIMEOUT,
            transport=_transport,
            trust_env=False,          # 本机/局域网的调音器后端直连，不走系统代理
        )
        _client_loop = loop
        _client_transport = _transport
    return _client


def base_url() -> str:
    """当前后端地址（界面上的「服务器」行显示它，登录页也会提示）"""
    url = (_base_url or settings_state.server or API_BASE_URL).strip().rstrip("/")
    return url if "://" in url else f"http://{url}"


# ============================================================
# 对外：五个接口
# ============================================================
async def register(username: str, password: str) -> dict:
    """注册并直接拿到令牌（服务端注册即登录）"""
    return await _request("POST", "/register", json={"username": username, "password": password})


async def login(username: str, password: str) -> dict:
    return await _request("POST", "/login", json={"username": username, "password": password})


async def refresh(refresh_token: str) -> dict:
    return await _request("POST", "/refresh", json={"refreshToken": refresh_token})


async def me(token: str) -> dict:
    return await _request("GET", "/me", token=token)


async def logout(token: str) -> None:
    """通知服务端（JWT 无状态，服务端并不作废令牌；调不通也无所谓）"""
    await _request("POST", "/logout", token=token)


async def songs(current: int = 1, size: int = 20, keyword: str | None = None) -> dict:
    """分页曲库（``GET /v1/score/songs``，**公开接口、不带令牌**：游客也能看谱）

    返回分页体 ``{records, total, current, size}``；列表项不含 pages，
    点开某首用 :func:`song` 拉完整页。图片 URL 是服务端拼好的相对路径
    （``/media/...``），拼绝对地址在 ``services/library.py`` 做 —— 那里知道当前基址。
    """
    params: dict = {"current": current, "size": size}
    if keyword:
        params["keyword"] = keyword
    return await _request("GET", "/songs", prefix=API_SCORE_PREFIX, params=params)


async def song(score_id: str) -> dict:
    """单首详情（含全部页 URL）：``GET /v1/score/songs/{id}``"""
    return await _request("GET", f"/songs/{score_id}", prefix=API_SCORE_PREFIX)


async def analyze_pitch(frame: bytes, sample_rate: int = 16000) -> dict:
    """上传一帧 PCM16 给服务端测基频（``POST /v1/tuner/analyze``，公开接口）。

    服务端只返回平滑前的原始基频 ``frequency``（静音为 ``None``），
    轨迹平滑、最近琴弦与音分换算仍在客户端完成。
    """
    data = await _request(
        "POST",
        "/analyze",
        prefix=API_TUNER_PREFIX,
        params={"sample_rate": sample_rate},
        content=frame,
        timeout=API_TUNER_TIMEOUT,
    )
    if "frequency" not in data:
        raise ApiError("调音接口返回格式不正确")
    raw = data.get("frequency")
    try:
        frequency = None if raw is None else float(raw)
    except (TypeError, ValueError):
        raise ApiError("调音接口返回了无效的频率") from None
    if frequency is not None and (not math.isfinite(frequency) or frequency <= 0):
        raise ApiError("调音接口返回了无效的频率")
    return {"frequency": frequency, "algorithm": str(data.get("algorithm") or "")}


# ============================================================
# 内部：一次请求 = 拼地址 + 拆信封
# ============================================================
async def _request(method: str, path: str, *, json: dict | None = None,
                   token: str | None = None, prefix: str = API_AUTH_PREFIX,
                   params: dict | None = None, content: bytes | None = None,
                   timeout: float | None = None) -> dict:
    url = f"{base_url()}{prefix}{path}"
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    if content is not None:
        headers["Content-Type"] = "application/octet-stream"
    request_kwargs: dict = {"headers": headers or None, "params": params}
    if json is not None:
        request_kwargs["json"] = json
    if content is not None:
        request_kwargs["content"] = content
    if timeout is not None:
        request_kwargs["timeout"] = timeout
    try:
        response = await _get_client().request(method, url, **request_kwargs)
    except httpx.TimeoutException:
        raise ApiError("服务器没有响应，检查网络或「我的 → 服务器」地址") from None
    except httpx.HTTPError:
        # 连接被拒 / DNS 解析失败 / 证书问题，对用户来说都是「连不上」
        raise ApiError(f"连不上服务器（{base_url()}）") from None

    try:
        envelope = response.json()
    except ValueError:
        raise ApiError(f"服务器返回了看不懂的内容（HTTP {response.status_code}）",
                       status=response.status_code) from None

    code = int(envelope.get("code") or 0)
    message = str(envelope.get("msg") or "")
    if response.status_code >= 400 or code != 200:
        raise ApiError(message or f"请求失败（HTTP {response.status_code}）",
                       code=code, status=response.status_code)

    data = envelope.get("data")
    return data if isinstance(data, dict) else {}


__all__ = [
    "ApiError",
    "TOKEN_INVALID_CODES",
    "analyze_pitch",
    "base_url",
    "configure",
    "login",
    "logout",
    "me",
    "refresh",
    "register",
    "song",
    "songs",
]
