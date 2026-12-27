"""节拍器服务回归测试：计时精度、重音、拍号与启停状态。"""

import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from models.state import MetronomeState, metronome_state as st  # noqa: E402
from services import metronome as m  # noqa: E402


def _reset(**kwargs):
    st.bpm = kwargs.get("bpm", 240)
    st.beats = kwargs.get("beats", 4)
    st.beat_unit = kwargs.get("unit", 4)
    st.accent_enabled = kwargs.get("accent", True)
    st.running = False
    st.current_beat = -1


def test_default_state_and_accent_patterns():
    fresh = MetronomeState()
    assert fresh.bpm == 100 and fresh.signature() == "4/4"
    assert fresh.is_accent(0) and not fresh.is_accent(1)

    st.beats, st.beat_unit, st.accent_enabled = 6, 8, True
    assert st.signature() == "6/8"
    assert st.is_accent(0) and st.is_accent(3)
    assert not st.is_accent(1) and not st.is_accent(4)

    st.accent_enabled = False
    assert not any(st.is_accent(i) for i in range(6))


def test_bpm_bounds_and_signature_lookup():
    _reset(bpm=100)
    assert m.set_bpm(999) == m.BPM_MAX == 240
    assert m.set_bpm(1) == m.BPM_MIN == 30
    assert m.adjust_bpm(5) == 35
    assert m.set_bpm(100) == 100

    assert m.set_signature("3/4") and st.signature() == "3/4"
    assert m.set_signature("6/8") and st.signature() == "6/8"
    assert not m.set_signature("7/8") and st.signature() == "6/8"


async def test_ticks_are_timed_accented_and_stoppable(monkeypatch):
    class FakePage:
        def run_task(self, handler, *args):
            return asyncio.create_task(handler(*args))

    clicks = []
    _reset(bpm=240, beats=4, unit=4, accent=True)
    monkeypatch.setattr(m, "_page", FakePage())
    monkeypatch.setattr(m, "_play_click",
                        lambda accented: clicks.append((time.perf_counter(), accented)))
    try:
        assert m.start() is True
        await asyncio.sleep(0.57)
        # 连续 240 BPM 的间隔应接近 250ms；运行后点停止要立刻复位。
        m.stop()
        await asyncio.sleep(0.04)
    finally:
        m.stop()

    gaps = [round((b[0] - a[0]) * 1000) for a, b in zip(clicks, clicks[1:])]
    assert len(clicks) == 3
    assert all(215 <= gap <= 300 for gap in gaps), gaps
    assert [a[1] for a in clicks] == [True, False, False]
    assert st.running is False and st.current_beat == -1
    assert m._timer_period is False


async def test_live_tempo_change_uses_new_interval(monkeypatch):
    class FakePage:
        def run_task(self, handler, *args):
            return asyncio.create_task(handler(*args))

    clicks = []
    _reset(bpm=240, beats=6, unit=8, accent=True)
    monkeypatch.setattr(m, "_page", FakePage())
    monkeypatch.setattr(m, "_play_click",
                        lambda accented: clicks.append((time.perf_counter(), accented)))
    try:
        m.start()
        await asyncio.sleep(0.27)
        m.set_bpm(120)
        await asyncio.sleep(1.02)
        m.stop()
        await asyncio.sleep(0.04)
    finally:
        m.stop()

    gaps = [round((b[0] - a[0]) * 1000) for a, b in zip(clicks, clicks[1:])]
    assert [a[1] for a in clicks] == [True, False, False, True]
    assert 215 <= gaps[0] <= 300, gaps
    assert all(470 <= gap <= 560 for gap in gaps[1:]), gaps
    assert st.running is False and m._timer_period is False
