import math

from ..types import Side
from .avellaneda_stoikov import ASAgent
from .toxicity import ToxicityMonitor


# Tuned on TRAIN seeds 100-123 (see BENCH.md); evaluated on held-out seeds 0-29.
TUNED = dict(gamma=1.0, min_half=5.0, max_skew=2.0)


class ToxicAS(ASAgent):
    """
    A-S + adverse-selection defense. Given toxicity score s in [0,1] and flow sign f:
      widen : the side being picked off (f>0 = aggressive buying hits our ASKS) widens by widen*s ticks;
              the other side widens by 30% of that.
      shrink: size scaled by (1 - 0.5 s)
      pull  : s >= pull_thr cancels both quotes for cooldown_us
    """

    def __init__(self, mon=None, widen=4.0, pull_thr=0.85, cooldown_us=300_000, **kw):
        super().__init__(**kw)
        self.mon = mon or ToxicityMonitor()
        self.widen, self.pull_thr, self.cooldown = widen, pull_thr, cooldown_us
        self._pull_until = 0
        self.stats = {"pulls": 0, "ticks": 0, "tox_sum": 0.0}

    def on_trade(self, t):
        self.mon.on_trade(t)

    def on_fill(self, f):
        super().on_fill(f)
        self.mon.on_fill(f)

    def on_timer(self):
        b = self.ex.book(1)
        m = b.mid
        if m is None:
            return
        t = self.ex.now()
        self._update_var(m, t)
        self.mon.update(t, m)
        sc, fs = self.mon.score(), self.mon.flow_sign()
        self.stats["ticks"] += 1
        self.stats["tox_sum"] += sc
        if sc >= self.pull_thr and t >= self._pull_until:
            self._pull_until = t + self.cooldown
            self.stats["pulls"] += 1
        if t < self._pull_until:
            self.set_quote(Side.BUY, None, self.size)
            self.set_quote(Side.SELL, None, self.size)
            return
        r, half = self._rh(m)
        wb = self.widen * sc * (1.0 if fs < 0 else 0.3)
        wa = self.widen * sc * (1.0 if fs > 0 else 0.3)
        size = max(1, round(self.size * (1 - 0.5 * sc)))
        self.quote_pair(math.floor(r - half - wb), math.ceil(r + half + wa), size, self.max_pos, b)
