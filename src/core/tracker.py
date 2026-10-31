"""core/tracker.py —— 音高轨迹跟踪（pYIN 式 HMM 前向滤波）

逐帧的基频估计有两个毛病：
  - 抖动：干净的弦上针也在 ±1~2 音分来回跳
  - 偶发八度误判：拨弦后基频先衰减、二次谐波更响时，220Hz 会被报成 110Hz
    （PitchAnalyzer 里的前置低通压不掉还在吉他频段内的二次谐波）

做法与 pYIN 同构，两层：
  1. 候选（pYIN Stage 1）：本帧基频的谐波歧义候选 {f/2, f, 2f}，
     各按先验权重在音分网格上展成一个观测分布；
  2. 跟踪（pYIN Stage 2）：HMM 前向滤波，转移代价 ∝ 音分距离
     —— 小抖动便宜、八度跳变很贵，单帧毛刺被抹平、八度跳变被压住。
  输出取后验主峰、再在峰内取加权均值：既抗八度跳变，精度又不受网格步长限制。

实时性：帧长 4096@16k = 256ms，一帧一次前向滤波、无回溯，不额外增加延迟。
重开有两处：连续静音若干帧（一段弦弹完了），以及本帧候选完全不支撑当前状态
（换弦/大跳）——都让"拨一次弦 = 一段独立的跟踪"，避免上一根弦的先验拖住下一根弦。
"""

import numpy as np

from core.pitch import FREQ_MAX, FREQ_MIN, cents_from

# --- 参数（改这里） ---
STEP_CENTS = 10.0               # 跟踪网格步长（pYIN 同款 10 音分）
OBS_SIGMA_CENTS = 30.0          # 观测高斯宽度：一帧基频"可信范围"
TRANS_COST_PER_SEMITONE = 5.0   # 转移代价：每走 100 音分扣多少对数概率
                                # 实测：5.0 时逐帧抖动压掉约 1.8x、推弦跟随滞后 ≈4 音分
                                # （仍落在 ±5 音分的绿区内）；调大更稳但跟随更迟
OCTAVE_DECAY = 0.3              # 谐波候选权重：每差一个八度乘这个系数
SILENT_RESET_FRAMES = 4         # 连续静音多少帧后重开（≈1s @256ms 帧）
LOST_LOGPROB = -10.0            # 本帧候选对当前状态的支撑低于此值 → 判定换弦/大跳

# 谐波候选比率：检测值 ±1 个八度。常见误判是"报了二次谐波"（真值有一半），
# 所以留 0.5 做修正；反向（周期倍化）留 2.0。不带 ±2 个八度：那会让 E2 的先验
# 认下 E4(4f)，换弦时反而被上一根弦拖住。
_OCTAVE_RATIOS = (1.0, 0.5, 2.0)


class PitchTracker:
    """喂入逐帧基频，吐出平滑后的基频（无有效读数时返回 None）"""

    def __init__(self, *, low_freq: float = FREQ_MIN, high_freq: float = FREQ_MAX,
                 step_cents: float = STEP_CENTS, sigma_cents: float = OBS_SIGMA_CENTS,
                 move_cost: float = TRANS_COST_PER_SEMITONE,
                 octave_decay: float = OCTAVE_DECAY,
                 silent_reset: int = SILENT_RESET_FRAMES):
        self.low_freq = low_freq
        self.high_freq = high_freq
        self.step_cents = step_cents
        self.sigma_cents = sigma_cents
        self.silent_reset = silent_reset

        # 音分网格：第 i 格频率 = low_freq * 2**(i*step/1200)
        n = int(cents_from(high_freq, low_freq) / step_cents) + 1
        self._bin_cents = np.arange(n, dtype=np.float64) * step_cents

        # 观测候选（比率, 权重）
        self._cand = tuple(
            (r, octave_decay ** abs(float(np.log2(r)))) for r in _OCTAVE_RATIOS
        )

        # 转移对数概率：log p(j|i) = -move_cost * |cents_i - cents_j| / 100
        d = np.abs(self._bin_cents[:, None] - self._bin_cents[None, :]) / 100.0
        self._logT = (-move_cost * d).astype(np.float32)

        self._log_alpha: np.ndarray | None = None   # 前向对数概率
        self._silent = 0

    # ---------- 对外 ----------
    def reset(self):
        """清掉轨迹（离开调音页 / 连续静音后调用）"""
        self._log_alpha = None
        self._silent = 0

    def update(self, freq: float | None) -> float | None:
        """喂一帧基频：freq 为 None 表示本帧静音/无效，返回平滑后的基频"""
        if freq is None or freq <= 0:
            return self._on_silent()
        self._silent = 0
        obs = self._observe(freq)
        if obs is None:                  # 频率超出可跟踪范围
            return self._current()
        prev = self._log_alpha
        if prev is None or obs[int(prev.argmax())] < LOST_LOGPROB:
            # 本帧候选完全不支撑当前状态 → 不是抖动也不是八度毛刺，而是换了根弦/大跳，
            # 直接以本帧观测重新开始（否则转移代价会把界面拖在上一根弦上）
            self._log_alpha = obs
        else:
            acc = prev[:, None] + self._logT                # (上一帧状态, 本帧状态)
            m = acc.max(axis=0)
            self._log_alpha = obs + m + np.log(np.exp(acc - m).sum(axis=0))
        self._log_alpha -= self._log_alpha.max()            # 防漂移
        return self._current()

    # ---------- 内部 ----------
    def _on_silent(self) -> float | None:
        if self._log_alpha is None:
            return None
        self._silent += 1
        if self._silent >= self.silent_reset:    # 这段弦弹完了，下段重新开始
            self.reset()
            return None
        return self._current()                   # 音尾间隙：维持上一读数

    def _observe(self, freq: float) -> np.ndarray | None:
        """一帧基频 → 音分网格上的观测对数概率（谐波候选的混合高斯）"""
        cents, weights = [], []
        for ratio, weight in self._cand:
            f = freq * ratio
            if self.low_freq <= f <= self.high_freq:
                cents.append(cents_from(f, self.low_freq))
                weights.append(weight)
        if not cents:
            return None
        c = np.asarray(cents)[:, None]
        w = np.log(np.asarray(weights))[:, None]
        d = (self._bin_cents[None, :] - c) / self.sigma_cents
        lp = w - 0.5 * d * d                         # (候选, 网格)
        m = lp.max(axis=0)
        obs = m + np.log(np.exp(lp - m).sum(axis=0))
        return (obs - obs.max()).astype(np.float32)

    def _current(self) -> float | None:
        """先取后验主峰（抗八度跳变），再在主峰附近取加权均值（精度不受网格步长限制）

        直接对多峰分布求期望会把八度相关的两个峰平均成中间某个不存在的音，
        所以必须先定峰、再在峰内细化。
        """
        if self._log_alpha is None:
            return None
        k = int(self._log_alpha.argmax())
        half = max(1, int(round(3.0 * self.sigma_cents / self.step_cents)))
        lo = max(0, k - half)
        hi = min(self._log_alpha.size, k + half + 1)
        seg = self._log_alpha[lo:hi]
        p = np.exp(seg - seg.max())
        cents = float(p @ self._bin_cents[lo:hi] / p.sum())
        return float(self.low_freq * 2.0 ** (cents / 1200.0))


__all__ = ["PitchTracker"]
