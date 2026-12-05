"""Real-tape replay check: run agents over public historical trades (Binance aggTrades).

This is an indicative offline check, NOT live-trading proof: the book is
synthesised as last-trade +/- 1 tick, queue priority is assumed front-of-queue,
and there are no fees, latency, or partial-queue effects. It answers "does the
agent behave sanely (fills, inventory, mark-to-last PnL) on a real tape?",
not "what would this earn live?".

Usage:
    python -m mm.replay [--symbol BTCUSDT] [--target 20000]          # fetch public API tape
    python -m mm.replay --file PATH/aggTrades.csv [--target 20000] [--start N]  # local file
"""

import argparse
import csv
import json
import urllib.request
from dataclasses import dataclass
from decimal import Decimal

from .agents.adaptive import AdaptiveToxicAS
from .agents.fixed_spread import FixedSpread
from .agents.toxic_as import TUNED, ToxicAS
from .exchange.adapter import ExchangeAdapter
from .risk.guard import Limits, RiskGuard
from .types import AgentFill, Book, Side, Trade

QTY_SCALE = 1_000  # lots per coin (1 lot = 0.001 BTC for BTCUSDT examples)
TARGET_TICKS = 10_000  # first price maps to this many internal ticks (1 tick ~= 1bp)


@dataclass(frozen=True)
class ReplayTrade:
    ts_us: int  # relative to first trade
    price: int  # internal ticks
    qty: int  # lots
    taker_side: Side


def fetch_agg_trades(symbol="BTCUSDT", target=20_000, base_url="https://api.binance.com"):
    """Backward-paginated public aggTrades (no API key): [{T, p, q, m}, ...] ascending."""
    out, end_time = [], None
    while len(out) < target:
        qs = f"symbol={symbol}&limit=1000" + (f"&endTime={end_time}" if end_time else "")
        req = urllib.request.Request(f"{base_url}/api/v3/aggTrades?{qs}",
                                       headers={"User-Agent": "mm-replay/0.1"})
        with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 (fixed public host)
            batch = json.loads(resp.read())
        if not batch:
            break
        out = batch + out
        end_time = batch[0]["T"] - 1
    return out[-target:]


def read_agg_csv(path, start=0, limit=None):
    """Binance Vision aggTrades CSV -> raw dicts in fetch_agg_trades() shape.

    Streams and slices [start, start+limit) without loading a whole day-file.
    Columns (with or without header): id,price,qty,first,last,time,is_buyer_maker.
    """
    rows = []
    with open(path, newline="") as f:
        reader = csv.reader(f)
        first = next(reader, None)
        it = reader if (not first or first[0] == "agg_trade_id") else iter([first, *reader])
        for idx, r in enumerate(it):
            if idx < start:
                continue
            if limit is not None and len(rows) >= limit:
                break
            if r:
                rows.append({"T": r[5], "p": r[1], "q": r[2],
                             "m": r[6] in ("true", "True", "TRUE", "1")})
    return rows


def convert_trades(raw):
    """Raw Binance aggTrades dicts -> [ReplayTrade] in basis-point-normalized ticks.

    Replay-only normalization: the first price maps to TARGET_TICKS internal
    ticks (1 tick ~= 1bp of price) so volatility is comparable to the sim;
    conversion rounds to the nearest tick (the live protocol, by contrast,
    demands exact multiples and raises). Quantities are milli-coins, min 1 lot.
    """
    if not raw:
        return []
    factor = Decimal(TARGET_TICKS) / Decimal(raw[0]["p"])
    trades, t0 = [], None
    for row in raw:
        price = (Decimal(row["p"]) * factor).to_integral_value(rounding="ROUND_HALF_EVEN")
        qty = max(1, int(Decimal(row["q"]) * QTY_SCALE))
        raw_ts = int(row["T"])
        ts_us = raw_ts if raw_ts > 10**14 else raw_ts * 1000  # Vision CSVs are us; API is ms
        if t0 is None:
            t0 = ts_us
        # m = buyer is maker => taker side is sell
        trades.append(ReplayTrade(ts_us - t0, int(price), qty,
                                  Side.SELL if row["m"] else Side.BUY))
    return trades


class ReplayExchange(ExchangeAdapter):
    """Synthetic-book exchange for tape replay: mid = last trade, fills on crosses."""

    def __init__(self):
        self._now = 0
        self._last = None
        self._quotes = {}  # oid -> [side, price, remaining]
        self._next_id = 1

    def now(self):
        return self._now

    def book(self, depth=5):
        if self._last is None:
            return Book((), ())
        return Book((((self._last - 1, 10**9),)[:depth]), (((self._last + 1, 10**9),)[:depth]))

    def place_quote(self, side, price, size):
        oid = self._next_id
        self._next_id += 1
        self._quotes[oid] = [Side(side), int(price), int(size)]
        return oid

    def cancel(self, order_id):
        self._quotes.pop(order_id, None)

    def apply_trade(self, tr):
        """Set last price; fill resting quotes crossed by this trade. Returns [AgentFill]."""
        self._now = tr.ts_us
        self._last = tr.price
        fills = []
        for oid, (side, price, rem) in list(self._quotes.items()):
            crossed = ((tr.taker_side == Side.BUY and price <= tr.price)
                       or (tr.taker_side == Side.SELL and price >= tr.price))
            if not crossed:
                continue
            n = min(rem, tr.qty)
            fills.append(AgentFill(tr.ts_us, oid, side, price, n))
            rem -= n
            if rem <= 0:
                del self._quotes[oid]
            else:
                self._quotes[oid][2] = rem
        return fills


def replay(agent, trades, timer_us=10_000):
    """Drive a bound-by-this-function guard/agent over trades; return performance dict.

    `agent` must be a RiskGuard (pos/cash tracked there), unbound.
    pnl_ticks is in internal (bp) tick*lots; USD approx = pnl_ticks * (ref_price/10000) / QTY_SCALE.
    """
    ex = ReplayExchange()
    agent.bind(ex)
    next_timer = 0
    fills = 0
    for tr in trades:
        for f in ex.apply_trade(tr):
            agent.on_fill(f)
            fills += 1
        agent.on_trade(Trade(tr.ts_us, tr.price, tr.qty, tr.taker_side))
        if tr.ts_us >= next_timer:
            agent.on_timer()
            next_timer = tr.ts_us + timer_us
    last = trades[-1].price if trades else 0
    cash, pos = getattr(agent, "cash", 0), getattr(agent, "pos", 0)
    return {"pnl_ticks": cash + pos * last, "cash": cash, "pos": pos,
            "fills": fills, "open_quotes": len(ex._quotes), "last_price": last}


AGENTS = {
    "fixed(k=2)": lambda: FixedSpread(k=2, size=2),
    "fixed(k=6)": lambda: FixedSpread(k=6, size=2),
    "ours (TUNED)": lambda: ToxicAS(size=2, **TUNED),
    "adaptive hi=20 scale=1.5": lambda: AdaptiveToxicAS(
        size=2, floor_lo=1.0, floor_hi=20.0, adv_scale=1.5, **TUNED),
}


def guarded(mk):
    return RiskGuard(mk(), Limits(max_inventory=50, max_order_size=25,
                                  max_msgs_per_s=200, max_price_dev=10**9,
                                  max_drawdown=10**12))


def main(argv=None):
    p = argparse.ArgumentParser(description="Replay public Binance aggTrades through the agents")
    p.add_argument("--symbol", default="BTCUSDT")
    p.add_argument("--target", type=int, default=20_000)
    p.add_argument("--base-url", default="https://api.binance.com")
    p.add_argument("--file", default=None, help="local Binance aggTrades CSV (skips fetching)")
    p.add_argument("--start", type=int, default=0, help="first trade index (--file mode)")
    a = p.parse_args(argv)
    if a.file:
        raw = read_agg_csv(a.file, start=a.start, limit=a.target)
    else:
        raw = fetch_agg_trades(a.symbol, a.target, a.base_url)
    trades = convert_trades(raw)
    span_s = (trades[-1].ts_us - trades[0].ts_us) * 1e-6 if trades else 0.0
    vol = sum(t.qty for t in trades) / QTY_SCALE
    ref_usd = float(raw[0]["p"]) if raw else 0.0
    usd_factor = (ref_usd / TARGET_TICKS) / QTY_SCALE  # per internal tick*lot
    print(f"{a.symbol} aggTrades: {len(trades)} trades, span {span_s:.0f}s, volume {vol:.3f} {a.symbol[:-4]}")
    print(f"{'agent':<28}{'pnl_ticks':>14}{'approx_usd':>12}{'pos_lots':>10}{'fills':>8}")
    for name, mk in AGENTS.items():
        r = replay(guarded(mk), trades)
        print(f"{name:<28}{r['pnl_ticks']:>14}{r['pnl_ticks'] * usd_factor:>12.2f}"
              f"{r['pos']:>10}{r['fills']:>8}")
    print("caveat: synthetic book (last +/-1 tick), front-of-queue fills, no fees/latency — indicative only.")


if __name__ == "__main__":
    main()
