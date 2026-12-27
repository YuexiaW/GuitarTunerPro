"""models.settings —— 持久化配置（参考音 A4 / 昵称 / 头像 / 服务器地址 + 使用计数）

和 models.state 的分工：state 是「运行时状态」（音符 / 是否在采集 / 主题名），
这里只存「用户选过、下次还要记住」的东西。

存储分三处，各用合适的官方组件（**不自己写配置/凭据文件**）：

- **配置**（本模块）→ ``ft.SharedPreferences``（Flet 官方键值存储）：不敏感、数据小；
- **凭据**（令牌，见 ``services/accounts.py``）→ ``flet_secure_storage``（系统保管箱）；
- **曲库缓存**（85KB 整段载荷）→ 独立文件 ``songbook.json``（``core/paths.py``）——
  别塞进 SharedPreferences，那是给小块配置的键值表。

实例都由 ``main()`` 创建并注入。库里那条「旧默认地址 8000」的迁移也在这里做。

同步/异步的边界（这层最容易写错）：

- ``load()`` 是**协程**（SharedPreferences 是异步服务），``main()`` 里 await 一次；
- ``set_*()`` 保持**同步**（页面回调直接调），落盘靠 ``attach()`` 注入的 page 投到
  事件循环 —— 点一次参考音就写一次，fire-and-forget 才不会卡 UI。
"""

import json
from datetime import date

import flet as ft

from core.constants import (
    A4_STANDARD,
    API_BASE_URL,
    DEFAULT_AVATAR,
    DEFAULT_NICKNAME,
    LEGACY_API_BASE_URLS,
    NICKNAME_MAX,
)

#: SharedPreferences 里的键名。桌面端所有 Flet 应用共用同一个
#: ``shared_preferences.json``（AppData\Roaming\Appveyor Systems Inc\Flet），
#: 键名必须带应用前缀，否则会和别的 Flet 应用的 ``settings`` 撞车。
SETTINGS_KEY = "guitartuner.settings"


@ft.observable
class SettingsState:
    """用户偏好 + 使用计数（可观察：页面上改了立刻重渲染）"""

    a4: float = A4_STANDARD           # 参考音，440 为标准音高
    nickname: str = DEFAULT_NICKNAME  # 「我的」页昵称
    avatar: str = DEFAULT_AVATAR      # 头像（先是一枚 emoji，换图片是后续的事）
    server: str = API_BASE_URL        # 后端地址（手机跑就填电脑的局域网 IP）

    # 使用计数：都是真实累加，用来填「我的」页数据行（不写死假数据）
    sessions: int = 0                 # 点「开始调音」的次数
    in_tune_hits: int = 0             # 调准次数（每次从「不准」跨进绿区记一次）
    first_run: str = ""               # 首次使用日期 YYYY-MM-DD

    def attach(self, page, prefs):
        """main() 里注入 page + SharedPreferences：save() 用它调度异步落盘

        下划线字段：observable 不会因为它们触发重渲染。
        """
        self._page = page
        self._prefs = prefs

    # ---------------------------------------------------------------- 读写
    async def load(self):
        """读配置；读不到（新装 / 换设备 / 存储不可用）就用默认值"""
        prefs = getattr(self, "_prefs", None)
        if prefs is None:
            return
        try:
            raw = await prefs.get(SETTINGS_KEY)
        except Exception as ex:  # noqa: BLE001 —— 读配置失败不该拦住启动
            print(f"[settings] 读配置失败：{type(ex).__name__}: {ex}", flush=True)
            return

        data = _parse(raw)
        if not data:
            return

        a4 = data.get("a4")
        if isinstance(a4, (int, float)) and 400 <= a4 <= 480:
            self.a4 = float(a4)
        nickname = data.get("nickname")
        if isinstance(nickname, str) and nickname.strip():
            self.nickname = nickname.strip()[:NICKNAME_MAX]
        avatar = data.get("avatar")
        if isinstance(avatar, str) and avatar:
            self.avatar = avatar
        server = data.get("server")
        if isinstance(server, str) and server.strip():
            stored = server.strip()
            # 旧版本的默认地址按「用户没改过」处理：跟着新默认走（8000 上是别的网关，
            # 只会回 502）。自定义地址（局域网 IP / 域名）一律尊重。
            legacy = {url.rstrip("/") for url in LEGACY_API_BASE_URLS}
            if stored.rstrip("/") not in legacy:
                self.server = stored
        for key in ("sessions", "in_tune_hits"):
            value = data.get(key)
            if isinstance(value, (int, float)) and value >= 0:
                setattr(self, key, int(value))
        first_run = data.get("first_run")
        if isinstance(first_run, str) and first_run:
            self.first_run = first_run

    def to_payload(self) -> dict:
        return {
            "a4": self.a4,
            "nickname": self.nickname,
            "avatar": self.avatar,
            "server": self.server,
            "sessions": self.sessions,
            "in_tune_hits": self.in_tune_hits,
            "first_run": self.first_run,
        }

    def save(self):
        """整段写回（fire-and-forget：同步回调里不 await，写失败只影响下次冷启动）"""
        page = getattr(self, "_page", None)
        prefs = getattr(self, "_prefs", None)
        if page is None or prefs is None:   # main() 还没 attach（测试 / 早期调用）
            return
        page.run_task(
            prefs.set, SETTINGS_KEY, json.dumps(self.to_payload(), ensure_ascii=False)
        )

    # ---------------------------------------------------------------- 偏好
    def set_a4(self, value: float):
        """换参考音：改状态（页面自动重渲染）+ 立即落盘"""
        self.a4 = float(value)
        self.save()

    def set_nickname(self, text: str):
        """改昵称：空 / 全空白就退回默认，避免页面上出现空标题"""
        name = (text or "").strip()[:NICKNAME_MAX]
        self.nickname = name or DEFAULT_NICKNAME
        self.save()

    def set_avatar(self, emoji: str):
        self.avatar = emoji or DEFAULT_AVATAR
        self.save()

    def set_server(self, url: str):
        """改后端地址：空则回默认；补 http:// 前缀、去掉结尾斜杠（拼接时不出现 //）"""
        text = (url or "").strip().rstrip("/")
        if not text:
            text = API_BASE_URL
        elif "://" not in text:
            text = f"http://{text}"
        self.server = text
        self.save()

    def reset_profile(self):
        """退出登录：昵称/头像回到默认（资料属于账号，不属于这台设备）"""
        self.nickname = DEFAULT_NICKNAME
        self.avatar = DEFAULT_AVATAR
        self.save()

    # ---------------------------------------------------------------- 使用计数
    def add_session(self):
        """点一次「开始调音」：计数 +1，顺手记下首次使用日期"""
        self.sessions = int(self.sessions) + 1
        if not self.first_run:
            self.first_run = date.today().isoformat()
        self.save()

    def add_in_tune_hit(self):
        """调准一次（从「不准」跨进绿区）：计数 +1"""
        self.in_tune_hits = int(self.in_tune_hits) + 1
        self.save()

    def days_used(self) -> int:
        """使用天数：首次使用那天算第 1 天（没有记录时按 1 天显示）"""
        try:
            first = date.fromisoformat(self.first_run)
        except (TypeError, ValueError):
            return 1
        return max(1, (date.today() - first).days + 1)

    def is_standard_a4(self) -> bool:
        return abs(self.a4 - A4_STANDARD) < 0.01


settings_state = SettingsState()


# ============================================================
# 内部
# ============================================================
def _parse(raw) -> dict:
    """SharedPreferences 里存的是 JSON 字符串；坏数据一律当空"""
    if not isinstance(raw, str) or not raw:
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


__all__ = ["SETTINGS_KEY", "SettingsState", "settings_state"]
