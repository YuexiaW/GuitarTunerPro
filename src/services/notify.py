"""services/notify.py —— 调准提示音

调准那一刻「叮」一声，两条路（各用各平台最顺的方式）：
  - 桌面（Windows）：stdlib 的 winsound 异步放自带的 assets/tuned.wav，零依赖
  - 安卓/iOS：没有 winsound，用 flet-audio 扩展的 Audio 服务，在 bind(page) 时挂到页面上

两条路都不阻塞逐帧检测这条热路径，也都整段静默失败 —— 放不出声绝不影响调音。
"""

import time
from pathlib import Path

from core.constants import DEBUG

try:
    import winsound
except ImportError:                 # 安卓/iOS：没有这个模块
    winsound = None

try:
    import flet_audio
except ImportError:                 # 没装扩展时也不影响桌面路径
    flet_audio = None

# 提示音文件：services/ 的上一级就是应用目录（src/），assets 与 main.py 同级
CHIME = Path(__file__).resolve().parent.parent / "assets" / "tuned.wav"
COOLDOWN = 1.5                      # 两次提示音最短间隔（秒）

_last = 0.0                         # 上次响声时间
_page = None                        # 挂播放器用的页面（只有移动端会用到）
_player = None                      # flet_audio.Audio 实例


def bind(page):
    """把移动端播放器挂到页面上。桌面有 winsound 就什么都不用做。

    flet 1.0 的 Service 在「构造时若处于 page 上下文」会自动注册（Service.__post_init__），
    attach() 正好在 main(page) 里调用，所以正常这一句构造就够了；万一不在上下文里构造
    （自注册没发生），再用公开的 page.services 兜底补一次。
    """
    global _page, _player
    if winsound is not None or flet_audio is None or _player is not None:
        return
    try:
        _player = flet_audio.Audio(src=CHIME.name)   # 相对 assets 目录，随包发到设备
        if not any(s is _player for s in page.services):
            page.services.append(_player)
        _page = page
        if DEBUG:
            print("[snd] 已挂 flet-audio 播放器", flush=True)
    except Exception as ex:
        _page = _player = None
        if DEBUG:
            print(f"[snd] 播放器挂载失败: {type(ex).__name__}: {ex}", flush=True)


def tuned():
    """调准了：响一声。任何一步失败都静默。"""
    global _last
    now = time.time()
    if now - _last < COOLDOWN:      # 读数在绿区边缘来回时别连珠炮
        return
    _last = now
    try:
        if winsound is not None:                     # 桌面：异步，不阻塞
            winsound.PlaySound(
                str(CHIME),
                winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
            )
        elif _player is not None:                    # 移动端：play() 是协程，交给事件循环
            _page.run_task(_player.play)
        else:
            return
        if DEBUG:
            print(f"[snd] 提示音 {CHIME.name}", flush=True)
    except Exception as ex:
        if DEBUG:
            print(f"[snd] 播放失败: {type(ex).__name__}: {ex}", flush=True)
