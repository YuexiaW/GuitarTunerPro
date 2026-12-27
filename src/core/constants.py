""""core 层：纯 Python（不认识 flet）—— 运行时参数、检测算法、自相关引擎

运行时参数（采集与检测共用，改参数只改这里）
"""

import os
import tempfile

# --- 应用信息 ---
APP_TITLE = "🎸 吉他调音器"
APP_NAME = "吉他调音器"
APP_VERSION = "0.1.7"                     # 跟 tag/pyproject 对齐
APP_REPO = "https://github.com/YuexiaW/GuitarTunerPro"
HELP_TEXT = ("拨动单根弦、靠近麦克风；指针停在中间绿区（±5 音分）就是准了。"
             "自动识别模式不用选弦；点内容区那排弦钮可认准一根弦（切到精准识别）。")

# --- 调音判定 ---
IN_TUNE_CENTS = 5.0      # 「准了」绿区 ±5 音分（检测与偏差条共用）
MODE_AUTO = "auto"       # 自动识别模式：按测到的频率自己找最近的弦
MODE_PRECISE = "precise"  # 精准识别模式：先指定一根弦，偏差只相对它算
DEFAULT_THEME = "dark"   # 启动主题："dark" / "light"

# --- 参考音（A4）：影响所有弦的目标频率 ---
A4_STANDARD = 440.0
A4_OPTIONS = (440.0, 442.0, 435.0, 432.0, 415.0)

# --- 个人资料（「我的」页头部）---
DEFAULT_NICKNAME = "吉他手"
NICKNAME_MAX = 12
DEFAULT_AVATAR = "🎸"
AVATAR_CHOICES = ("🎸", "🎵", "🎤", "🎧", "🥁", "🎹")

# --- 路由 ---
ROUTE_TUNER = "/"        # 调音页路由（离开它要停采集，「我的」页快捷入口也用它）
ROUTE_METRONOME = "/metronome"   # 节拍器页路由（离开它要停节拍器）

# --- 账号规则（与服务端 backend/app/auth/utils.py 保持同一套，登录页文案也读这里）---
# 登录态与偏好的落盘位置由 services/credentials.py 决定：只走官方 flet_secure_storage
# （钥匙串 / 凭据管理器 / Android Keystore），插件不可用时登录态不持久化（不落明文）
AUTH_USERNAME_MIN = 2
AUTH_USERNAME_MAX = 20
# 密码策略与后端一致（backend/app/auth/utils.py 的 PasswordStr）：8~128 位，且同时含字母与数字
AUTH_PASSWORD_MIN = 8
AUTH_PASSWORD_MAX = 128

# --- 后端接口（Stratum-Single / Meridian）---
# meridian serve 默认 9000；手机跑就改成电脑的局域网地址（「我的 → 服务器」里也能改）
API_BASE_URL = "http://127.0.0.1:9000"
#: 旧版本的默认地址（8000 上通常是别的网关，只回 502）。存进本机设置的旧值按
#: 「用户没改过」处理，跟着新默认走；其它自定义地址一律尊重。
LEGACY_API_BASE_URLS = ("http://127.0.0.1:8000",)
API_AUTH_PREFIX = "/v1/app/auth"     # 客户端账号路由（与服务端 app.modules.app_user 对应）
API_SCORE_PREFIX = "/v1/score"       # 曲库路由（公开只读：游客也能看谱）
API_TUNER_PREFIX = "/v1/tuner"       # 调音分析路由（公开：上传一帧 PCM，返回基频）
API_TIMEOUT = 10.0                   # 秒：登录/注册都很快，超过这个数就是连不上
API_TUNER_TIMEOUT = 2.5              # 秒：逐帧调音要低延迟，超时就回退本地识别

# --- 采集参数 ---
SAMPLE_RATE = 16000      # 16kHz 足以覆盖吉他最高弦 E4 (329Hz) 及其泛音，且计算延迟更低
CHANNELS = 1
BYTES_PER_SAMPLE = 2
FRAME_SIZE = 4096        # audioflux PitchYIN 至少需要 4096 个采样才出结果(2048 返回空数组)
FRAME_BYTES = FRAME_SIZE * BYTES_PER_SAMPLE
POLL_INTERVAL = 0.05     # 桌面端轮询间隔（从 WAV 文件增量读取）
UPDATE_INTERVAL = 0.1    # UI 刷新节流：每 100ms 更新一次界面，防止卡顿
SIG_GATE = 0.005         # 噪声门限(原始信号 rms)：低于此值不做检测，避免底噪误报音符

# 调试开关：TUNER_DEBUG=1 时逐帧打印识别日志（[raw] 检测器原始输出 / [out] 最终读数）
DEBUG = bool(os.environ.get("TUNER_DEBUG"))

# 录音临时文件：flet_audio_recorder 写 WAV，我们从文件尾增量读取 PCM16
CAPTURE_FILE = os.path.join(tempfile.gettempdir(), "guitar_tuner_capture.wav")
