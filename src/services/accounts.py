"""services/accounts.py —— 账号与登录态（后端在 Stratum-Single / Meridian）

账号**不在本机**：注册 / 登录都打 ``/v1/app/auth/*``（见 services/api.py），本机只留
令牌与展示资料 —— 存在系统安全存储里（services/credentials.py），插件不可用时退回
``data_dir()/session.json``。**不落密码，也不落摘要**：校验在服务器上做。

离线优先：启动只读本机缓存，不联网。连不上服务器的后果只体现在「登录 / 注册」那一下，
已经登录的人照样调音看谱；令牌过期时续期失败只静默返回 False，不把人踢出应用。

只剩一个命名空间：
    session   谁登录着 + access/refresh 令牌 + 昵称头像 + 是否游客

分层：本模块是「账号业务」，不认识界面。页面调 register / login 拿结果，成功后调
sign_in / enter_guest / sign_out —— 那几个顺手把登录态与昵称头像一起定下来。
写操作都是协程（保管箱接口天生异步）。
"""

from dataclasses import dataclass

from core.constants import (
    AUTH_PASSWORD_MAX,
    AUTH_PASSWORD_MIN,
    AUTH_USERNAME_MAX,
    AUTH_USERNAME_MIN,
    DEFAULT_AVATAR,
)
from models.settings import settings_state
from models.state import session_state
from services import api, credentials

SESSION_NS = "session"
_BAD_CHARS = set(' \t\r\n/\\:*?"<>|')

#: 当前会话（内存副本：load() 灌进来，写操作顺手更新；渲染里同步读）
_state: dict[str, str] = {"token": "", "refresh": "", "user": "", "nickname": "", "avatar": ""}


@dataclass(frozen=True)
class Account:
    """登录成功后交给界面的账号资料（不含任何令牌）"""

    username: str
    nickname: str
    avatar: str


# ============================================================
# 对外：启动读入 / 续期
# ============================================================
async def load():
    """main() 里调一次（早于首帧渲染）：读本机缓存决定第一屏，**不联网**

    记着用户名但没令牌（旧版本残留、被手工清过）一律当未登录 —— 别把人困在
    「看起来登录了但什么都调不了」的状态里。
    """
    data = await credentials.read(SESSION_NS)
    token = _text(data.get("token"))
    user = _text(data.get("user"))
    guest = bool(data.get("guest")) and not user

    if not token or not user:
        _forget_state()
        session_state.set("", guest=guest)
        return

    _remember_state(
        token=token,
        refresh=_text(data.get("refresh_token")),
        user=user,
        nickname=_text(data.get("nickname")) or user,
        avatar=_text(data.get("avatar")) or DEFAULT_AVATAR,
    )
    _apply_profile(_state["nickname"], _state["avatar"])
    session_state.set(user)


async def keep_alive() -> bool:
    """用 refresh token 静默续一对新令牌（app.main 里起后台任务调）

    失败就当没这回事：可能是断网，也可能会话真过期了 —— 两种情况都不该在调音
    中途把人踢回登录页，等下次登录重来即可。
    """
    if not _state["refresh"]:
        return False
    try:
        data = await api.refresh(_state["refresh"])
    except api.ApiError:
        return False
    token = _text(data.get("token"))
    refresh = _text(data.get("refreshToken") or data.get("refresh_token"))
    if not token:
        return False
    _remember_state(token=token, refresh=refresh or _state["refresh"], user=_state["user"],
                    nickname=_state["nickname"], avatar=_state["avatar"])
    await _persist(token=token, refresh=refresh or _state["refresh"], guest=False)
    return True


# ============================================================
# 对外：注册 / 登录
# ============================================================
async def register(username: str, password: str) -> tuple[bool, str, Account | None]:
    """注册账号（服务端注册即登录）。返回 (是否成功, 提示文案, 账号)

    本地先按与服务端同一套规则校验一遍：连不上服务器时也能立刻指出输入问题。
    """
    name = (username or "").strip()
    error = check_username(name) or check_password(password or "")
    if error:
        return False, error, None
    try:
        tokens = await api.register(name, password)
    except api.ApiError as ex:
        return False, ex.message, None
    return await _enter(tokens, name, success="注册成功")


async def login(username: str, password: str) -> tuple[bool, str, Account | None]:
    """账号密码登录。返回 (是否成功, 提示文案, 账号)"""
    name = (username or "").strip()
    if not name or not password:
        return False, "请输入用户名和密码", None
    try:
        tokens = await api.login(name, password)
    except api.ApiError as ex:
        return False, ex.message, None
    return await _enter(tokens, name, success="登录成功")


# ============================================================
# 对外：登录态（都是协程：要写存储）
# ============================================================
async def sign_in(account: Account):
    """把登录结果推到界面上（register / login 内部已经调过，这里是幂等的兜底入口）

    页面通常不用自己调：登录成功那一刻 session_state 已经变了，根组件的门就开了。
    """
    _apply_profile(account.nickname, account.avatar)
    session_state.set(account.username)


async def enter_guest():
    """先逛逛：不登录也能用，下次启动直接进应用（不建账号、不连服务器）"""
    _forget_state()
    await credentials.write(SESSION_NS, {"user": "", "guest": True})
    session_state.set("", guest=True)


async def sign_out():
    """退出登录：通知服务端（连不上无所谓）+ 清本机令牌 + 资料回默认"""
    token = _state["token"]
    _forget_state()
    await credentials.write(SESSION_NS, {"user": "", "guest": False})
    settings_state.reset_profile()
    session_state.set()
    if token:
        try:
            await api.logout(token)
        except api.ApiError:
            pass        # JWT 无状态：服务端没收到也不影响本次登出


async def back_to_login():
    """游客 → 去登录：只清「游客」身份，不碰本机偏好

    （还没登录过，昵称/头像还是本机自己填的，不该顺手清掉；
      真退出登录才走 sign_out()，那时资料本来属于账号。）
    """
    _forget_state()
    await credentials.write(SESSION_NS, {"user": "", "guest": False})
    session_state.set()


# ============================================================
# 对外：校验（页面拿它做输入提示，规则与服务端同一份）
# ============================================================
def check_username(name: str) -> str:
    """返回错误文案；空串 = 通过"""
    if not name:
        return "用户名不能为空"
    if not AUTH_USERNAME_MIN <= len(name) <= AUTH_USERNAME_MAX:
        return f"用户名要 {AUTH_USERNAME_MIN}~{AUTH_USERNAME_MAX} 个字符"
    if any(ch in _BAD_CHARS for ch in name):
        return "用户名不能带空格，也不能有 / \\ : * ? \" < > |"
    if not all(ch.isalnum() or ch == "_" for ch in name):
        return "用户名只能用中文、字母、数字和下划线"
    return ""


def check_password(password: str) -> str:
    """返回错误文案；空串 = 通过（服务端策略：8~128 位，字母和数字都要有）"""
    if len(password) < AUTH_PASSWORD_MIN:
        return f"密码至少 {AUTH_PASSWORD_MIN} 位"
    if len(password) > AUTH_PASSWORD_MAX:
        return f"密码最多 {AUTH_PASSWORD_MAX} 位"
    if not (any(ch.isalpha() for ch in password) and any(ch.isdigit() for ch in password)):
        return "密码要同时包含字母和数字"
    return ""


def server() -> str:
    """当前连的后端地址（登录页 /「我的」页显示用）"""
    return api.base_url()


def signed_in() -> bool:
    """内存里有没有令牌（界面判断用，不碰存储）"""
    return bool(_state["token"])


# ============================================================
# 内部：令牌落盘 + 展示资料
# ============================================================
async def _enter(tokens: dict, fallback_name: str, *, success: str) -> tuple[bool, str, Account | None]:
    """拿到令牌后统一收尾：取资料 → 落盘 → 推给界面"""
    token = _text(tokens.get("token"))
    refresh = _text(tokens.get("refreshToken") or tokens.get("refresh_token"))
    if not token:
        return False, "服务器没有返回令牌，稍后再试", None

    try:
        profile = await api.me(token)        # 昵称以服务端为准
    except api.ApiError:
        profile = {}                         # 取不到就用用户名顶上，不影响登录

    account = Account(
        username=_text(profile.get("username")) or fallback_name,
        nickname=_text(profile.get("nickname")) or _text(profile.get("username")) or fallback_name,
        avatar=DEFAULT_AVATAR,               # 头像仍是本机偏好（服务端只有 avatarUrl）
    )
    _remember_state(token=token, refresh=refresh, user=account.username,
                    nickname=account.nickname, avatar=account.avatar)
    await _persist(token=token, refresh=refresh, guest=False)
    _apply_profile(account.nickname, account.avatar)
    session_state.set(account.username)      # 根组件的门打开，登录页随即卸载
    return True, f"{success}，{account.nickname}", account


async def _persist(*, token: str, refresh: str, guest: bool):
    """唯一落盘点：令牌 + 资料 + 身份一起写（表很小，整段覆盖）"""
    await credentials.write(
        SESSION_NS,
        {
            "token": token,
            "refresh_token": refresh,
            "user": _state["user"],
            "nickname": _state["nickname"],
            "avatar": _state["avatar"],
            "guest": bool(guest) and not _state["user"],
        },
    )


def _remember_state(*, token: str, refresh: str, user: str, nickname: str, avatar: str):
    _state.update(token=token, refresh=refresh, user=user, nickname=nickname, avatar=avatar)


def _forget_state():
    _state.update(token="", refresh="", user="", nickname="", avatar="")


def _apply_profile(nickname: str, avatar: str):
    """把资料推给「我的」页（settings 可观察，赋值即重渲染）"""
    settings_state.set_nickname(nickname)
    settings_state.set_avatar(avatar)


def _text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


__all__ = [
    "Account",
    "back_to_login",
    "check_password",
    "check_username",
    "enter_guest",
    "keep_alive",
    "load",
    "login",
    "register",
    "server",
    "sign_in",
    "sign_out",
    "signed_in",
]
