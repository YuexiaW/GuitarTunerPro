"""services/metronome.py —— 节拍器的计时循环 + 点击声

- 计时：asyncio 协程按 ``time.perf_counter()`` 排程，不累计 sleep 漂移；
  每拍重新读取 BPM / 拍号，所以运行时拖动滑杆也会在下一拍跟上。
- 桌面（Windows）：stdlib ``winsound`` 异步播放 assets 里的短促点击声，零依赖。
- 移动端：flet-audio 的 Audio 播放器在 bind(page) 时挂到页面。
- 停止：翻页/离开页面会停（services.tuner.go 负责调用），不把声音留在后台。
"""

import asyncio
import sys
import time
from pathlib import Path

from core.constants import DEBUG
from models.state import metronome_state

try:
    import ctypes
except ImportError:                     # 非 Windows 平台
    ctypes = None

try:
    import winsound
except ImportError:                     # 安卓/iOS/Web：没有 winsound
    winsound = None

try:
    import flet_audio
except ImportError:                     # 没装扩展也不影响桌面
    flet_audio = None

BPM_MIN = 30
BPM_MAX = 240
BPM_PRESETS = (60, 80, 100, 120, 160)
SIGNATURES = (("2/4", 2, 4), ("3/4", 3, 4), ("4/4", 4, 4), ("6/8", 6, 8))

ASSET_DIR = Path(__file__).resolve().parent.parent / "assets"
CLICK_ACCENT = ASSET_DIR / "metronome_accent.wav"
CLICK_SOFT = ASSET_DIR / "metronome_click.wav"

_page = None
_task = None
_generation = 0
_wake: asyncio.Event | None = None       # 改 BPM 时立刻唤醒等待中的节拍循环
_timer_period = False                    # Windows timeBeginPeriod(1) 是否已开启
_players: dict[str, object] = {}


def _begin_precise_timer():
    """Windows 默认定时器粒度约 15.6ms；临时提到 1ms，让每拍更贴目标时刻。"""
    global _timer_period
    if sys.platform != "win32" or ctypes is None or _timer_period:
        return
    try:
        ctypes.windll.winmm.timeBeginPeriod(1)
        _timer_period = True
    except Exception:                   # noqa: BLE001
        pass


def _end_precise_timer():
    global _timer_period
    if not _timer_period or ctypes is None:
        return
    try:
        ctypes.windll.winmm.timeEndPeriod(1)
    except Exception:                   # noqa: BLE001
        pass
    _timer_period = False


def bind(page):
    """main(page) 里调一次：记住页面，移动端挂两个 flet-audio 播放器。"""
    global _page
    _page = page
    if winsound is not None or flet_audio is None or _players:
        return
    try:
        # 与 services/notify.py 相同：assets 里的文件用相对 assets 目录的文件名
        for key, path in (("accent", CLICK_ACCENT), ("click", CLICK_SOFT)):
            player = flet_audio.Audio(src=path.name, autoplay=False)
            if not any(service is player for service in page.services):
                page.services.append(player)
            _players[key] = player
        if DEBUG:
            print("[metronome] 已挂移动端点击声播放器", flush=True)
    except Exception as ex:               # noqa: BLE001 —— 没声音也不该把节拍器弄崩
        _players.clear()
        if DEBUG:
            print(f"[metronome] 播放器挂载失败: {type(ex).__name__}: {ex}", flush=True)


def _play_click(accented: bool):
    """敲一下。任何异常静默（DEBUG 时打一行日志）。"""
    try:
        if winsound is not None:
            path = CLICK_ACCENT if accented else CLICK_SOFT
            winsound.PlaySound(
                str(path),
                winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
            )
        elif _page is not None and _players:
            player = _players.get("accent" if accented else "click")
            if player is not None:
                _page.run_task(player.play)
    except Exception as ex:               # noqa: BLE001
        if DEBUG:
            print(f"[metronome] 点击声播放失败: {type(ex).__name__}: {ex}", flush=True)


async def _run(generation: int):
    state = metronome_state
    wake = _wake
    last_tick: float | None = None
    next_beat = 0
    try:
        while state.running and generation == _generation:
            # 每拍都按「上一拍实际时刻 + 当前 60/BPM」重新算目标：
            # 不累积漂移；BPM 改变时 _wake 会立刻叫醒这里，按新间隔重排下一拍。
            if last_tick is not None and wake is not None:
                while state.running and generation == _generation:
                    target = last_tick + 60.0 / max(1, state.bpm)
                    delay = target - time.perf_counter()
                    if delay <= 0:
                        break
                    wake.clear()
                    try:
                        await asyncio.wait_for(wake.wait(), timeout=delay)
                    except asyncio.TimeoutError:
                        pass
                if not state.running or generation != _generation:
                    return

            now = time.perf_counter()
            beats = max(1, int(state.beats))
            next_beat %= beats
            beat = next_beat
            accented = state.is_accent(beat)
            state.current_beat = beat
            _play_click(accented)
            if DEBUG:
                print(f"[metronome] beat {beat + 1}/{beats} @ {state.bpm} BPM"
                      f" accent={accented}", flush=True)
            next_beat = (beat + 1) % beats
            last_tick = now
    except asyncio.CancelledError:
        pass
    except Exception as ex:               # noqa: BLE001 —— 后台任务异常别静默卡在 running
        if DEBUG:
            print(f"[metronome] loop error: {type(ex).__name__}: {ex}", flush=True)
    finally:
        if generation == _generation and state.running:
            state.running = False
            state.current_beat = -1
            _end_precise_timer()


def start(page=None) -> bool:
    """开始打拍。已在运行则什么都不做，返回是否成功启动。"""
    global _page, _task, _generation, _wake
    if page is not None:
        _page = page
    state = metronome_state
    if state.running:
        return True
    if _page is None:
        return False
    _begin_precise_timer()
    _generation += 1
    gen = _generation
    _wake = asyncio.Event()
    state.running = True
    state.current_beat = -1
    _task = _page.run_task(_run, gen)
    if DEBUG:
        print(f"[metronome] start {state.bpm} BPM {state.signature()}"
              f" accent={state.accent_enabled}", flush=True)
    return True


def stop():
    """停止并取消计时任务；可重复调用。"""
    global _task, _generation, _wake
    state = metronome_state
    was_running = state.running
    _generation += 1
    if _wake is not None:
        _wake.set()
    _wake = None
    task, _task = _task, None
    if was_running:
        state.running = False
        state.current_beat = -1
    if task is not None:
        try:
            if not task.done():
                task.cancel()
        except Exception:                 # noqa: BLE001
            pass
    _end_precise_timer()
    if DEBUG and was_running:
        print("[metronome] stop", flush=True)


def toggle(page=None):
    if metronome_state.running:
        stop()
    else:
        start(page)


def set_bpm(value) -> int:
    """设置速度（钳到 30–240，整数 BPM）。"""
    try:
        bpm = int(round(float(value)))
    except (TypeError, ValueError):
        bpm = metronome_state.bpm
    bpm = max(BPM_MIN, min(BPM_MAX, bpm))
    if metronome_state.bpm != bpm:
        metronome_state.bpm = bpm
        if _wake is not None:
            _wake.set()
    return bpm


def adjust_bpm(delta: int) -> int:
    return set_bpm(metronome_state.bpm + delta)


def set_signature(label: str) -> bool:
    """切换拍号，如 "4/4" / "3/4" / "2/4" / "6/8"。"""
    for name, beats, unit in SIGNATURES:
        if name == label:
            state = metronome_state
            if (state.beats, state.beat_unit) != (beats, unit):
                state.beats = beats
                state.beat_unit = unit
                if state.running:
                    state.current_beat = -1   # 等下一拍按新拍号重新亮
            return True
    return False


def toggle_accent() -> bool:
    """切换首拍重音（6/8 同时重第 4 拍），返回切换后的状态。"""
    metronome_state.accent_enabled = not metronome_state.accent_enabled
    return metronome_state.accent_enabled


__all__ = [
    "BPM_MAX",
    "BPM_MIN",
    "BPM_PRESETS",
    "CLICK_ACCENT",
    "CLICK_SOFT",
    "SIGNATURES",
    "adjust_bpm",
    "bind",
    "set_bpm",
    "set_signature",
    "start",
    "stop",
    "toggle",
    "toggle_accent",
]
