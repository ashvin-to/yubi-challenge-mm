"""Head-to-head arena + penny-jumping adversary tests (offline, seeded)."""

from mm.arena import episode
from mm.engine import Engine
from mm.traders import PennyJumper
from mm.types import Order, Side

B, S = Side.BUY, Side.SELL
OURS = "A-S tuned + toxicity (ours)"


def test_penny_jumper_steps_ahead_of_mm_quotes():
    e = Engine(0)
    e.submit(Order(1, "mm", B, 9999, 2))
    PennyJumper(e, owners={"mm"}, rate_hz=1000, size=1).start()
    e.run(500_000)
    assert e.book.best_bid() == 10000
    assert e.book.levels[B][10000][0].owner == "penny"

    e2 = Engine(0)
    e2.submit(Order(1, "mm", S, 10001, 2))
    PennyJumper(e2, owners={"mm"}, rate_hz=1000, size=1).start()
    e2.run(500_000)
    assert e2.book.best_ask() == 10000
    assert e2.book.levels[S][10000][0].owner == "penny"


def test_arena_agents_compete_and_conserve():
    res, e = episode(0, secs=60, penny=True)
    assert set(res) == {"fixed(k=6, best tuned)", "A-S tuned", OURS}
    assert sum(e.pos.values()) == 0
    assert sum(e.cash.values()) == 0
    for r in res.values():
        assert r["fills"] >= 0
    # penny jumper actually traded against the makers' quotes
    penny_fills = sum(1 for f in e.fills if "penny" in (f.taker_owner, f.maker_owner))
    assert penny_fills > 0


def test_arena_positions_respect_risk_limits():
    res, _e = episode(1, secs=60, penny=True)
    for name, r in res.items():
        assert abs(r["pnl"]) < 10**9  # finite, sane magnitudes
    # final positions are returned via engine in episode; re-run short to inspect guards
    from mm.arena import build_arena

    e2 = build_arena(1, penny=True)
    e2.run(30 * 10**6)
    for owner, (guard, _lat) in e2.agents.items():
        assert abs(e2.pos[owner]) <= guard.lim.max_inventory
