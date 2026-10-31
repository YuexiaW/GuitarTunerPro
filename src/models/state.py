"""models.state —— 可观察状态（模块级单例）

写法（Flet 的 Observable 实现 + 项目约定）：
  - 类级字段 + 默认值，**不写 `__init__`**、**不用 `@dataclass`**、**不用 `@property`**；
  - 变化靠**赋值**触发通知（`self.note = ...`）；list/dict/bytearray 的原地改动不通知；
  - 派生值写成方法（`has_pitch()` / `active_string()`），只在渲染时调用；
  - 组件要收到变化 = 把实例**作为参数**传进去（订阅按参数建立），模块级 import 读不算；
  - 本层不认识 flet 界面：这里只存裸状态，配色查表在 app.theme.palette_of(name)，
    主题**切换**逻辑在 components/app_bar.py。
"""

import flet as ft

from core.constants import DEFAULT_THEME, MODE_AUTO, MODE_PRECISE


@ft.observable
class ThemeState:
    """当前主题名（纯数据：取色 app.theme.palette_of，切换在 components/app_bar.py）"""

    name: str = DEFAULT_THEME           # "dark" / "light"


@ft.observable
class TunerState:
    """调音过程状态（锁定弦 / 识别弦 / 是否采集 / 采集缓冲）"""

    mode: str = MODE_AUTO               # 识别模式："auto"（自动找弦）/ "precise"（指定弦）
    locked: str | None = None           # 精准模式下指定的目标弦（自动模式恒为 None）
    detected: str | None = None         # 当前自动识别到的弦
    running: bool = False               # 是否正在采集
    stream_bytes: int = 0               # 流式收到的字节数（判断 on_stream 是否真在推数据）
    last_update: float = 0.0            # 上次推给 UI 的时间（渲染节流用）
    buffer: bytearray = bytearray()     # 未凑满一帧的剩余 PCM16（原地改，不参与渲染）

    def precise(self) -> bool:
        """是否精准识别模式（偏差只相对指定弦算）"""
        return self.mode == MODE_PRECISE

    def active_string(self):
        """当前高亮的弦：精准模式看指定的弦，自动模式看识别结果"""
        return self.locked or self.detected

    def reset_capture(self):
        self.buffer.clear()
        self.stream_bytes = 0
        self.last_update = 0.0


@ft.observable
class PitchState:
    """一次检测结果（调音页读它：音符 / 频率 / 音分 / 是否准了）"""

    note: str = "?"
    freq: float = 0.0
    cents: float = 0.0
    in_tune: bool = False

    def has_pitch(self) -> bool:
        return self.note != "?"

    def show(self, note: str, freq: float, cents: float, in_tune: bool):
        self.note = note
        self.freq = freq
        self.cents = cents
        self.in_tune = in_tune

    def reset(self):
        self.note = "?"
        self.freq = 0.0
        self.cents = 0.0
        self.in_tune = False


@ft.observable
class SessionState:
    """登录态（只管「谁在用这个 app」，密码/账号表在 services/accounts.py）

    单独一个 observable 是为了**订阅粒度**：根组件（app.py 的登录门）只订阅它，
    换参考音、昵称这些偏好（SettingsState）就不会把整棵路由树重建。

    它**不落盘**：session.json 的读写都在 services/accounts.py（本层只存裸状态）。
    """

    user: str = ""              # 已登录用户名（"" = 未登录）
    guest: bool = False         # 游客身份：不登录也能用调音

    def signed_in(self) -> bool:
        return bool(self.user)

    def open_app(self) -> bool:
        """能不能直接进应用：登录过，或者选了「先逛逛」"""
        return bool(self.user) or self.guest

    def set(self, user: str = "", guest: bool = False):
        self.user = user
        self.guest = guest


@ft.observable
class LibraryState:
    """曲库（后台服务的歌谱列表，落盘缓存见 services/library.py）

    单独一个 observable：曲库拉回来后只有歌谱页需要重渲染，不该带着调音页一起重建。
    ``songs`` 用 tuple —— list 的原地改动不触发通知（models.state 的约定）。
    """

    songs: tuple = ()           # tuple[library.Song, ...]（本层只存裸数据）
    loading: bool = False       # 正在拉接口
    error: str = ""             # 上次失败的原因（"" = 没事）
    loaded: bool = False        # 已经有过数据（缓存或网络），用来区分「空曲库」和「还没加载」

    def set_songs(self, songs: tuple, *, loaded: bool = True):
        self.songs = songs
        self.loaded = loaded
        self.error = ""


theme_state = ThemeState()
tuner_state = TunerState()
pitch_state = PitchState()
session_state = SessionState()
library_state = LibraryState()
