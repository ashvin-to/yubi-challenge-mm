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
    """Duck-type-compatible with mm.orderbook.OrderBook (submit/cancel/snapshot/best_*/index).

    Uses the owner-id FFI (submit2/submit_batch): owners are interned to small
    ints on the Python side, so no strings cross the boundary per fill.
    """

    def __init__(self):
        self._b = _require_rustext().OrderBook()
        self._owners = []  # owner_id -> owner string
        self._owner_ids = {}

    def _oid(self, owner):
        oid = self._owner_ids.get(owner)
        if oid is None:
            oid = len(self._owners)
            self._owner_ids[owner] = oid
            self._owners.append(owner)
        return oid

    def _flat_to_fills(self, flat):
        from .types import Fill, Side

        out = []
        for i in range(0, len(flat), 8):
            t, p, s, tside, towner, mowner, toid, moid = flat[i:i + 8]
            out.append(Fill(t, p, s, Side(tside), self._owners[towner], self._owners[mowner], toid, moid))
        return out

    def submit(self, o, ts):
        flat, stp = self._b.submit2(o.id, self._oid(o.owner), int(o.side), o.price, o.size, o.tif == "GTC", ts)
        return self._flat_to_fills(flat), stp

    def submit_batch(self, orders, tss=None):
        """Submit many orders in one FFI call; returns [(fills, stp), ...] per order."""
        tss = tss if tss is not None else [0] * len(orders)
        ops = [(o.id, self._oid(o.owner), int(o.side), o.price, o.size, o.tif == "GTC", ts)
               for o, ts in zip(orders, tss)]
        flat, fill_counts, flat_stp, stp_counts = self._b.submit_batch(ops)
        out, fi, si = [], 0, 0
        for fc, sc in zip(fill_counts, stp_counts):
            out.append((self._flat_to_fills(flat[fi * 8:(fi + fc) * 8]), flat_stp[si:si + sc]))
            fi += fc
            si += sc
        return out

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

        def owner_name(wid):
            return self._owners[wid] if 0 <= wid < len(self._owners) else ""

        return {oid: _IndexEntry(owner_name(wid), Side(side), price, size)
                for (oid, wid, side, price, size) in self._b.index_snapshot()}


def _rust():
    return _require_rustext()


class RustASAgentMixin:
    """_rh via the Rust as_rh function (bit-identical op order to ASAgent._rh)."""

    def _rh(self, m):
        return _rust().as_rh(float(m), int(self.q), float(self.var), self.gamma, self.k,
                             self.tau, self.min_half, self.max_skew)


def make_rust_toxic_as(size=2, **kw):
    """ToxicAS with Rust toxicity monitor + Rust A-S math (opt-in only)."""
    from .agents.toxic_as import ToxicAS

    class _RustToxicAS(RustASAgentMixin, ToxicAS):
        pass

    return _RustToxicAS(mon=RustToxicityMonitor(), size=size, **kw)
