from mm.agents.avellaneda_stoikov import ASAgent
from mm.agents.fixed_spread import FixedSpread
from mm.demo import build


def test_determinism_same_seed_same_log():
    ds = []
    for _ in range(2):
        e = build(7, ASAgent())
        e.run(10 * 10**6)
        ds.append(e.digest())
    assert ds[0] == ds[1]
    e = build(8, ASAgent())
    e.run(10 * 10**6)
    assert e.digest() != ds[0]


def test_cash_and_inventory_conserved():
    for mk in (FixedSpread, ASAgent):
        e = build(3, mk())
        e.run(20 * 10**6)
        assert len(e.fills) > 0
        assert sum(e.pos.values()) == 0
        assert sum(e.cash.values()) == 0
