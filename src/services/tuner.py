"""services/tuner.py —— 调音编排：采集 → 检测 → 平滑 → 状态（UI 只读状态，不认识采集/检测细节）

main() 里 attach(page) 一次；之后组件把 start_capture / stop_capture / set_mode / pick_string
当回调传。检测算法在 pitch.py（纯 Python、不认识 flet），轨迹平滑在 tracker.py，
采集在 services/recorder.py。
"""

import asyncio
import time
from contextlib import suppress

import flet as ft

from core.constants import (DEBUG, IN_TUNE_CENTS, MODE_AUTO, MODE_PRECISE, ROUTE_METRONOME,
                            ROUTE_TUNER, SAMPLE_RATE, UPDATE_INTERVAL)
from core.pitch import GUITAR_STRINGS, PitchAnalyzer, nearest_string
from core.tracker import PitchTracker
from models.settings import settings_state
from models.state import metronome_state, pitch_state, tuner_state
from services import api, metronome, notify
from services.recorder import PERMISSION_DENIED, RecorderService

_analyzer: PitchAnalyzer | None = None
_tracker: PitchTracker | None = None
_recorder: RecorderService | None = None
_message = None                      # 由 attach 注入的提示回调（顶部 Toast：text, kind, **kw）
_frame_queue: asyncio.Queue[bytes] | None = None
_analysis_task: asyncio.Task | None = None


def attach(page: ft.Page, on_message):
    """在 main() 里调用一次：建立检测器、轨迹跟踪器与采集服务"""
    global _analyzer, _tracker, _recorder, _message
    _analyzer = None                 # 本地识别只在服务端不可用时懒加载
    _tracker = PitchTracker()
    _message = on_message
    notify.bind(page)                # 移动端挂 flet-audio 播放器（桌面用 winsound，不需要）
    _recorder = RecorderService(page, tuner_state, on_frame=_on_frame,
                                on_message=_message,
                                is_mobile=page.platform.is_mobile())


# ---------- 对外动作（组件直接当回调传） ----------
def set_mode(mode: str):
    """切换识别模式：自动识别（自己找弦）/ 精准识别（只算指定的弦）

    精准识别必须有目标弦 —— 没目标就算不出「相对它偏多少」，
    所以切过去时给一个：优先用上一次识别到的弦，还没识别过就先拿 6 弦 E2。
    """
    if mode == MODE_PRECISE:
        # GUITAR_STRINGS 是「弦名 → 频率」的表，第一个键就是 6 弦 E2
        tuner_state.locked = (tuner_state.locked or tuner_state.detected
                              or next(iter(GUITAR_STRINGS)))
    else:
        tuner_state.locked = None       # 回自动模式：清掉指定弦，识别结果重新接管
    tuner_state.mode = mode


def pick_string(note: str):
    """点弦钮 = 认准这根弦（顺手切到精准识别，免得还要再点一下模式）"""
    tuner_state.mode = MODE_PRECISE
    tuner_state.locked = note


async def start_capture():
    """开始采集：失败原因用顶部提示上屏（安卓看不到 stdout，必须让用户看见）"""
    if tuner_state.running:
        return
    result = await _recorder.start()
    if result == PERMISSION_DENIED:
        _message("需要麦克风权限才能调音。", "warn")
        return
    if result:
        _message(f"无法打开麦克风！{result}", "error")
        return
    _message("正在监听音频…", "success", title="麦克风已开启")
    _start_analysis()
    settings_state.add_session()     # 计数：这次开始调音记一笔（「我的」页数据行）


async def stop_capture():
    global _analysis_task, _frame_queue
    await _recorder.stop()
    task, _analysis_task = _analysis_task, None
    if task is not None:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
    _frame_queue = None              # 丢掉还没送出的旧帧，下次开始重新来
    _tracker.reset()                 # 丢掉轨迹，下次开始调音从头跟踪
    tuner_state.detected = None
    pitch_state.reset()


def go(page, route: str, current: str | None = None):
    """统一切页：离开调音页先停采集，离开节拍器页先停节拍器。

    导航条与「我的」页快捷入口共用这一处。

    直接 page.navigate 会绕过这里，麦克风/节拍器就留在后台跑了。
    """
    if route != ROUTE_TUNER and tuner_state.running:
        page.run_task(stop_capture)
    if route != ROUTE_METRONOME and metronome_state.running:
        metronome.stop()
    if route != current:
        page.navigate(route)


# ---------- 内部：一帧 PCM16 → 状态 ----------
def _on_frame(frame: bytes):
    """采集回调：只把帧交给异步分析队列，不在录音热路径上等网络返回。"""
    queue = _frame_queue
    if queue is None or not tuner_state.running:
        return
    if queue.full():                # 网络慢时不积压旧声音，永远分析最新的一帧
        try:
            queue.get_nowait()
        except asyncio.QueueEmpty:
            pass
    try:
        queue.put_nowait(frame)
    except asyncio.QueueFull:
        pass


def _start_analysis():
    """开始采集后启动唯一的分析 worker；它负责调服务器并在失败时回退本地。"""
    global _frame_queue, _analysis_task
    _frame_queue = asyncio.Queue(maxsize=1)
    _analysis_task = asyncio.create_task(_analysis_loop())


async def _analysis_loop():
    """逐帧请求服务端识别；服务端不可用时本次采集切换到本地识别并提示一次。"""
    queue = _frame_queue
    remote = True
    while tuner_state.running and queue is not None:
        frame = await queue.get()
        try:
            if remote:
                try:
                    result = await api.analyze_pitch(frame, sample_rate=SAMPLE_RATE)
                except api.ApiError as ex:
                    remote = False
                    if DEBUG:
                        print(f"[net] 服务端调音不可用，回退本地：{ex.message}", flush=True)
                    if _message is not None:
                        _message(f"服务器调音不可用，已切换为本地识别（{ex.message}）", "warn")
                    raw = _analyze_locally(frame)
                else:
                    raw = result["frequency"]
                    if DEBUG:
                        print(f"[net] {result.get('algorithm', '')} → {raw}", flush=True)
            else:
                raw = _analyze_locally(frame)
        except asyncio.CancelledError:
            raise
        except Exception as ex:      # noqa: BLE001 —— 分析任务不能静默死掉，至少让用户看见
            if DEBUG:
                print(f"[net] 分析失败：{type(ex).__name__}: {ex}", flush=True)
            if _message is not None:
                _message(f"调音分析失败：{type(ex).__name__}: {ex}", "error")
            return
        if not tuner_state.running:
            return
        _apply_raw(raw)


def _analyze_locally(frame: bytes) -> float | None:
    """服务端不可用时的兜底：桌面用 PitchYIN，安卓/iOS 用 numpy 自相关。"""
    global _analyzer
    if _analyzer is None:
        _analyzer = PitchAnalyzer(SAMPLE_RATE)
    _rms, raw = _analyzer.analyze(frame)
    return raw


def _apply_raw(raw):
    """原始基频 → 平滑 → 弦/音分 → 调音状态（本地/服务端共用同一条后处理）。"""
    freq = _tracker.update(raw)      # HMM 平滑：抹掉抖动与单帧八度毛刺（None 表示还没读数）
    if freq is None:                 # 静音/无效帧：界面保持上一屏不动
        return

    note, _target, cents = nearest_string(freq, tuner_state.locked, settings_state.a4)
    in_tune = abs(cents) <= IN_TUNE_CENTS

    if DEBUG:                        # TUNER_DEBUG=1：逐帧打印识别链路（原始 → 平滑 → 读数）
        raw_txt = f"{raw:.2f}" if raw else "--"
        state = "准" if in_tune else ("偏高" if cents > 0 else "偏低")
        print(f"[out] 原始={raw_txt}Hz 平滑={freq:.2f}Hz → {note} {cents:+.1f}音分 {state}",
              flush=True)

    # 渲染节流：状态赋值 = 重渲染，所以按 UPDATE_INTERVAL 推，别每帧都推
    now = time.time()
    if now - tuner_state.last_update < UPDATE_INTERVAL:
        return
    tuner_state.last_update = now

    if tuner_state.mode == MODE_AUTO:  # 只有自动模式刷新识别结果（界面对准的是自动找的弦）
        tuner_state.detected = note
    was_in_tune = pitch_state.in_tune
    pitch_state.show(note, freq, cents, in_tune)
    if in_tune and not was_in_tune:  # 跨进绿区那一下：记一次「调准」+ 响一声
        settings_state.add_in_tune_hit()
        notify.tuned()


__all__ = ["attach", "go", "pick_string", "set_mode", "start_capture", "stop_capture"]
