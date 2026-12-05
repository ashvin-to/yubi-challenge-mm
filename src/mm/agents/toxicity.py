from collections import deque
from math import exp

from ..types import Side


def _clip(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


class ToxicityMonitor:
    """
    Trade-based (NOT depth-based, so spoofed depth cannot move it) toxicity score in [0, 1].
      VPIN-lite : volume-bucketed |buy_vol - sell_vol| / bucket_vol, averaged over recent buckets.
                  Aggressor side is exact (tape carries taker_side), no tick rule needed.
      Markout   : EWMA of side * (mid_after_h - fill_price) on OUR fills, in ticks. Negative = adverse.
    score = max(vpin_component, markout_component). flow_sign() says which side is being hit.
    """

    def __init__(self, bucket_vol=20, n_buckets=8, v0=0.45, v1=0.9, horizon_us=300_000,
                 mo_alpha=0.3, mo_scale=1.5, mo_decay_s=2.0, flow_window_us=500_000):
        self.V, self.v0, self.v1 = bucket_vol, v0, v1
        self.buckets = deque(maxlen=n_buckets)
        self._bv = self._bb = self._bs = 0
        self.h, self.a, self.scale, self.decay_s = horizon_us, mo_alpha, mo_scale, mo_decay_s
        self.markout = 0.0
        self.pending = deque()  # (due_ts, side, price)
        self.trades = deque()  # (ts, signed_size)
        self._signed_vol = 0  # running sum of signed_size over the window (O(1) flow_sign)
        self.W = flow_window_us
        self._last_t = None

    def on_trade(self, t):
        rem = t.size
        while rem > 0:
            take = min(rem, self.V - self._bv)
            if t.taker_side == Side.BUY:
                self._bb += take
            else:
                self._bs += take
            self._bv += take
            rem -= take
            if self._bv >= self.V:
                self.buckets.append(abs(self._bb - self._bs) / self.V)
                self._bv = self._bb = self._bs = 0
        signed = t.size * int(t.taker_side)
        self.trades.append((t.ts, signed))
        self._signed_vol += signed

    def on_fill(self, f):
        self.pending.append((f.ts + self.h, int(f.side), f.price))

    def update(self, now, mid):
        if self._last_t is not None:
            self.markout *= exp(-(now - self._last_t) * 1e-6 / self.decay_s)
        self._last_t = now
        while self.pending and self.pending[0][0] <= now:
            _, side, px = self.pending.popleft()
            self.markout = (1 - self.a) * self.markout + self.a * side * (mid - px)
        while self.trades and self.trades[0][0] < now - self.W:
            self._signed_vol -= self.trades.popleft()[1]

    def vpin(self):
        return sum(self.buckets) / len(self.buckets) if len(self.buckets) >= 3 else 0.0

    def flow_sign(self):
        s = self._signed_vol
        return (s > 0) - (s < 0)

    def score(self):
        v = _clip((self.vpin() - self.v0) / (self.v1 - self.v0))
        m = _clip(-self.markout / self.scale)
        return max(v, m)
