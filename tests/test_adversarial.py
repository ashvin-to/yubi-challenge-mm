from mm.agents.base import Agent
from mm.agents.toxic_as import TUNED, ToxicAS
from mm.risk.guard import Limits
from mm.scenarios import build_scenario
from mm.traders import QuoteSniper
from mm.engine import Engine
from mm.types import Order, Side
from tests.test_risk import Spam


def test_determinism_with_all_adversaries():
    ds = []
    for _ in range(2):
        e = build_scenario(11, ToxicAS(size=2, **TUNED), "adversarial")
        e.run(20 * 10**6)
        ds.append(e.digest())
    assert ds[0] == ds[1]


def test_conservation_under_adversarial_flow():
    e = build_scenario(4, ToxicAS(size=2, **TUNED), "adversarial")
    e.run(30 * 10**6)
    assert len(e.fills) > 100
    assert sum(e.pos.values()) == 0 and sum(e.cash.values()) == 0


def test_inventory_bound_holds_against_adversaries_and_hostile_strategy():
    lim = Limits(max_inventory=10, max_order_size=3, max_drawdown=10**9)
    for agent in (Spam(), ToxicAS(size=2, **TUNED)):
        e = build_scenario(5, agent, "adversarial", lim)
        for t in range(1, 2001):
            e.run(t * 10_000)
            assert abs(e.pos["mm"]) <= 10


def test_sniper_fires_only_on_big_jumps():
    e = Engine(0)
    QuoteSniper(e, min_jump=4.0)
    e.book.submit(Order(e.next_id(), "x", Side.SELL, 10_000, 100), 0)
    e._rng.seed(0)
    e.jump_listeners[0](1.0)  # small jump: nothing
    assert not e.fills
    e.jump_listeners[0](9.0)  # big: lifts the offer
    assert len(e.fills) == 1 and e.fills[0].taker_owner == "sniper"


def test_spoofer_leaves_no_standing_fake_depth():
    e = build_scenario(6, ToxicAS(size=2, **TUNED), "spoof_only")
    for t in range(1, 301):
        e.run(t * 200_000)
        standing = [o for o in e.book.index.values() if o.owner.startswith("s") and o.size >= 40]
        assert len(standing) <= 4  # 2/s * <=0.3s lifetime, with margin
