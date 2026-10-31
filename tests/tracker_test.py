"""PitchTracker 回归测试：只喂合成基频序列，不依赖 audioflux / 麦克风 / flet。

跑法： uv run pytest tests/tracker_test.py
"""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from core.pitch import cents_from           # noqa: E402
from core.tracker import PitchTracker       # noqa: E402

E2, A2, E4 = 82.41, 110.0, 329.63


def cents(value, ref):
    return abs(cents_from(value, ref))


def feed(tracker, values):
    return [tracker.update(v) for v in values]


# ---------- 逐帧抖动被抹平 ----------
def test_jitter_is_smoothed():
    rng = np.random.default_rng(0)
    raw = [A2 * 2 ** (rng.normal(0, 3.0) / 1200) for _ in range(60)]
    out = feed(PitchTracker(), raw)
    raw_cents = np.std([cents_from(v, A2) for v in raw[5:]])
    out_cents = np.std([cents_from(v, A2) for v in out[5:]])
    assert out_cents < raw_cents * 0.7          # 实测约 0.55（1.8x）


def test_steady_state_has_no_bias():
    """稳定输入下，平滑后的读数应收敛到原始读数（不引入系统偏差）"""
    out = feed(PitchTracker(), [A2 * 2 ** (-30 / 1200)] * 12)
    assert cents(out[-1], A2 * 2 ** (-30 / 1200)) < 0.2


# ---------- 八度误判 ----------
def test_single_frame_octave_glitch_is_rejected():
    """单帧基频衰减到只剩二次谐波：界面读数不能跟着跳到高八度"""
    seq = [E2] * 4 + [2 * E2] + [E2] * 4
    out = feed(PitchTracker(), seq)
    for value in out[3:]:
        assert cents(value, E2) < 5


def test_sustained_octave_error_is_held_for_a_while():
    """音尾基频长时间很弱：先扛住若干帧（真实拨弦到那时早衰减完了）"""
    out = feed(PitchTracker(), [E2] * 8 + [2 * E2] * 12)
    held = sum(1 for value in out[8:] if cents(value, E2) < 50)
    assert held >= 5


# ---------- 真实换弦要跟上 ----------
def test_string_switch_is_followed_immediately():
    out = feed(PitchTracker(), [E2] * 8 + [A2] * 4)
    assert cents(out[8], A2) < 15               # 换弦当帧就跟上
    assert cents(out[-1], A2) < 2


def test_two_octave_related_switch_is_followed():
    """E2 -> E4（正好差两个八度）：不能因为八度候选而锁在高八度的一半上"""
    out = feed(PitchTracker(), [E2] * 8 + [E4] * 6)
    assert cents(out[-1], E4) < 15


# ---------- 静音 ----------
def test_short_gap_holds_reading_long_gap_resets():
    tracker = PitchTracker()
    feed(tracker, [A2] * 4)
    assert cents(tracker.update(None), A2) < 2          # 音尾间隙：维持读数
    for _ in range(tracker.silent_reset):               # 静音够久：重开
        tracker.update(None)
    assert tracker.update(None) is None
    assert cents(tracker.update(A2), A2) < 2            # 重开后照常工作


def test_reset_clears_track():
    tracker = PitchTracker()
    feed(tracker, [E2] * 6)
    tracker.reset()
    assert tracker.update(None) is None


def test_out_of_range_frequency_keeps_last_reading():
    tracker = PitchTracker()
    feed(tracker, [A2] * 4)
    assert cents(tracker.update(2000.0), A2) < 2        # 超出 60~500Hz：维持上一读数
