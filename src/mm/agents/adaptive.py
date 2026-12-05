"""Online-adaptive spread floor variant of ToxicAS (opt-in; TUNED default unchanged).

The fixed min_half=5 (TUNED) is replaced online by a floor driven by the
toxicity monitor's markout EWMA: when recent fills lose money in markout
terms (adverse selection), the floor rises toward floor_hi; when markouts
are benign it decays back toward floor_lo. No look-ahead: the markout used
is the monitor's trailing EWMA at decision time.
"""

from .toxic_as import ToxicAS


def _clip(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


class AdaptiveToxicAS(ToxicAS):
    def __init__(self, floor_lo=1.0, floor_hi=10.0, adv_scale=3.0, **kw):
        super().__init__(**kw)
        self.floor_lo = float(floor_lo)
        self.floor_hi = float(floor_hi)
        self.adv_scale = float(adv_scale)
        self.min_half = self.floor_lo

    @property
    def current_floor(self):
        return self.min_half

    def _rh(self, m):
        adv = _clip(-self.mon.markout / self.adv_scale)
        self.min_half = self.floor_lo + (self.floor_hi - self.floor_lo) * adv
        return super()._rh(m)
