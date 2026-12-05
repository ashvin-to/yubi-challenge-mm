import math

from .base import Agent


class ASAgent(Agent):
    """
    r     = mid - q * gamma * var * tau           (reservation price, inventory skew)
    delta = gamma * var * tau + (2/gamma) * ln(1 + gamma/k)   (total optimal spread)
    Units: ticks; var in ticks^2/s (EWMA of squared mid changes / dt); tau in seconds.
    gamma=1.0 was chosen by grid search on the informed-flow scenario (see BENCH.md).
    """

    def __init__(self, gamma=1.0, k=1.5, tau_s=1.0, size=1, max_pos=10,
                 min_half=1.0, alpha=0.1, var0=4.0, var_dt_us=500_000, max_skew=None):
        super().__init__()
        self.gamma, self.k, self.tau, self.size = gamma, k, tau_s, size
        self.max_pos, self.min_half, self.alpha, self.var = max_pos, min_half, alpha, var0
        self.var_dt_us, self.max_skew = var_dt_us, max_skew
        self._last = None  # (t, mid) of last variance sample

    def _update_var(self, m, t):
        if self._last is None:
            self._last = (t, m)
        elif t - self._last[0] >= self.var_dt_us:  # sample slowly: avoids bid-ask-bounce inflation
            dt = (t - self._last[0]) * 1e-6
            self.var = (1 - self.alpha) * self.var + self.alpha * (m - self._last[1]) ** 2 / dt
            self._last = (t, m)

    def _rh(self, m):
        v = max(self.var, 0.01)
        skew = self.q * self.gamma * v * self.tau
        if self.max_skew is not None:  # bound the reservation shift so inventory can't drag quotes through the book
            skew = max(-self.max_skew, min(self.max_skew, skew))
        r = m - skew
        delta = self.gamma * v * self.tau + (2 / self.gamma) * math.log(1 + self.gamma / self.k)
        return r, max(delta / 2, self.min_half)

    def on_timer(self):
        b = self.ex.book(1)
        m = b.mid
        if m is None:
            return
        self._update_var(m, self.ex.now())
        r, half = self._rh(m)
        self.quote_pair(math.floor(r - half), math.ceil(r + half), self.size, self.max_pos, b)
