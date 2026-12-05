"""Python adapters over the optional Rust extension (crates/mm_rustext).

If mm_rustext is not built/installed, importing this module still works but
constructing either adapter raises ImportError with build instructions.
The default simulation path never imports this module.
"""

try:
    import mm_rustext
except ImportError:  # pragma: no cover - exercised when extension absent
    mm_rustext = None


def _require_rustext():
    if mm_rustext is None:
        raise ImportError(
            "mm_rustext is not installed; build it with: "
            "cd crates/mm_rustext && maturin develop --release"
        )
    return mm_rustext


class RustToxicityMonitor:
    """Drop-in for agents.toxicity.ToxicityMonitor (e.g. ToxicAS(mon=...))."""

    def __init__(self, **kw):
        self._m = _require_rustext().ToxicityMonitor(**kw)

    def on_trade(self, t):
        self._m.on_trade(t.ts, t.size, int(t.taker_side))

    def on_fill(self, f):
        self._m.on_fill(f.ts, int(f.side), f.price)

    def update(self, now, mid):
        self._m.update(now, float(mid))

    def score(self):
        return self._m.score()

    def flow_sign(self):
        return self._m.flow_sign()

    @property
    def markout(self):
        return self._m.markout

    @property
    def signed_vol(self):
        return self._m.signed_vol


class _IndexEntry:
    __slots__ = ("owner", "side", "price", "size")

    def __init__(self, owner, side, price, size):
        self.owner, self.side, self.price, self.size = owner, side, price, size


class RustOrderBook:
    """Duck-type-compatible with mm.orderbook.OrderBook (submit/cancel/snapshot/best_*/index)."""

    def __init__(self):
        self._b = _require_rustext().OrderBook()

    def submit(self, o, ts):
        from .types import Fill, Side

        fills, stp = self._b.submit(o.id, o.owner, int(o.side), o.price, o.size, o.tif == "GTC", ts)
        return ([Fill(t, p, s, Side(tside), towner, mowner, toid, moid)
                 for (t, p, s, tside, towner, mowner, toid, moid) in fills], stp)

    def cancel(self, oid) -> bool:
        return self._b.cancel(oid)

    def snapshot(self, depth=5):
        from .types import Book

        bids, asks = self._b.snapshot(depth)
        return Book(tuple(bids), tuple(asks))

    def best_bid(self):
        return self._b.best_bid()

    def best_ask(self):
        return self._b.best_ask()

    def check_invariants(self):
        assert self._b.totals_match(), "RustOrderBook cached totals disagree with queues"

    @property
    def index(self):
        from .types import Side

        return {oid: _IndexEntry(owner, Side(side), price, size)
                for (oid, owner, side, price, size) in self._b.index_snapshot()}
