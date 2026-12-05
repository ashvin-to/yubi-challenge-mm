from .types import Order, Side

BIG = 10**9


class _Poisson:
    def __init__(self, eng, name, rate_hz):
        self.e, self.rate, self.r = eng, rate_hz, eng.rng(name)

    def start(self):
        self.e.schedule(self.e.now + self._gap(), self._fire)

    def _gap(self):
        return int(self.r.expovariate(self.rate) * 1e6) + 1

    def _fire(self):
        self.act()
        self.e.schedule(self.e.now + self._gap(), self._fire)


class NoiseTrader(_Poisson):
    """Random sides; mostly resting limits near mid (with TTL), some marketable IOC."""

    def __init__(self, eng, rate_hz=50, mkt_prob=0.3, max_off=10, ttl_us=2_000_000, max_size=3):
        super().__init__(eng, "noise", rate_hz)
        self.mkt_prob, self.max_off, self.ttl, self.max_size = mkt_prob, max_off, ttl_us, max_size

    def act(self):
        e, r = self.e, self.r
        side = Side.BUY if r.random() < 0.5 else Side.SELL
        size = r.randint(1, self.max_size)
        oid = e.next_id()
        owner = f"n{oid}"  # unique owner per order, so no self-trade prevention among noise
        if r.random() < self.mkt_prob:
            px = BIG if side == Side.BUY else 1
            e.submit(Order(oid, owner, side, px, size, "IOC"))
        else:
            ref, off = e.reference(), r.randint(1, self.max_off)
            px = max(1, ref - off if side == Side.BUY else ref + off)
            e.submit(Order(oid, owner, side, px, size))
            e.schedule(e.now + self.ttl, e.cancel, oid, owner)


class InformedTrader(_Poisson):
    """Knows latent fair value; hits the book (IOC) when it's mispriced by > thr ticks."""

    def __init__(self, eng, rate_hz=5, thr=2, size=2):
        super().__init__(eng, "informed", rate_hz)
        self.thr, self.size = thr, size

    def act(self):
        e = self.e
        edge = e.fv - e.reference()
        if abs(edge) <= self.thr:
            return
        side = Side.BUY if edge > 0 else Side.SELL
        e.submit(Order(e.next_id(), "informed", side, BIG if side == Side.BUY else 1, self.size, "IOC"))


class QuoteSniper:
    """Zero-latency: fires at the instant of a fair-value jump, sweeping stale quotes."""

    def __init__(self, eng, min_jump=4.0, size=8):
        self.e, self.min_jump, self.size = eng, min_jump, size
        eng.jump_listeners.append(self._on_jump)

    def start(self):
        pass

    def _on_jump(self, d):
        if abs(d) < self.min_jump:
            return
        side = Side.BUY if d > 0 else Side.SELL
        self.e.submit(Order(self.e.next_id(), "sniper", side,
                            BIG if side == Side.BUY else 1, self.size, "IOC"))


class PennyJumper(_Poisson):
    """Steps one tick ahead of registered market makers' best quotes.

    When the front order at the best bid/ask belongs to a watched owner,
    rests a small order one tick better (bid+1 / ask-1) so flow that would
    have hit the maker hits the jumper instead — classic penny-jumping.
    Jumper orders expire after ttl_us. Never crosses the book.
    """

    def __init__(self, eng, owners=(), rate_hz=50, size=1, ttl_us=200_000):
        super().__init__(eng, "penny", rate_hz)
        self.owners = set(owners)
        self.size = size
        self.ttl = ttl_us

    def _front_owner(self, side, price):
        q = self.e.book.levels[side].get(price)
        return q[0].owner if q else None

    def act(self):
        e = self.e
        for side in (Side.BUY, Side.SELL):
            best = e.book.best_bid() if side == Side.BUY else e.book.best_ask()
            if best is None or self._front_owner(side, best) not in self.owners:
                continue
            px = best + 1 if side == Side.BUY else best - 1
            bb, ba = e.book.best_bid(), e.book.best_ask()
            if side == Side.BUY and ba is not None and px >= ba:
                continue
            if side == Side.SELL and bb is not None and px <= bb:
                continue
            oid = e.next_id()
            e.submit(Order(oid, "penny", side, px, self.size))
            e.schedule(e.now + self.ttl, e.cancel, oid, "penny")


class MomentumIgnitor(_Poisson):
    """
    Momentum cascade: a burst of one-sided aggressive orders during which the latent value
    drifts the same way (herding / self-fulfilling move, `impact` ticks per order, NO unwind).
    Persistent one-sided flow, so a market maker accumulating the other side is adversely selected.
    """

    def __init__(self, eng, rate_hz=0.3, n=10, size=3, gap_us=30_000, impact=0.8):
        super().__init__(eng, "ignitor", rate_hz)
        self.n, self.size, self.gap, self.impact = n, size, gap_us, impact

    def act(self):
        e = self.e
        side = Side.BUY if self.r.random() < 0.5 else Side.SELL
        for i in range(self.n):
            e.schedule(e.now + i * self.gap, self._hit, side)

    def _hit(self, side):
        e = self.e
        e.fv = max(100.0, e.fv + int(side) * self.impact)
        e.submit(Order(e.next_id(), "ignitor", side, BIG if side == Side.BUY else 1, self.size, "IOC"))


class Spoofer(_Poisson):
    """Large fake depth at the touch, cancelled within 100-300 ms. Fools depth-based imbalance."""

    def __init__(self, eng, rate_hz=2.0, size=40):
        super().__init__(eng, "spoof", rate_hz)
        self.size = size

    def act(self):
        e = self.e
        side = Side.BUY if self.r.random() < 0.5 else Side.SELL
        bb, ba = e.book.best_bid(), e.book.best_ask()
        px = bb if side == Side.BUY else ba
        if px is None:
            return
        oid = e.next_id()
        owner = f"s{oid}"
        e.submit(Order(oid, owner, side, px, self.size))
        e.schedule(e.now + self.r.randint(100_000, 300_000), e.cancel, oid, owner)
