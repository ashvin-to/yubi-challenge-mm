import random

from mm.agents.avellaneda_stoikov import ASAgent
from mm.agents.toxic_as import TUNED, ToxicAS
from mm.agents.toxicity import ToxicityMonitor
from mm.scenarios import build_scenario
from mm.types import AgentFill, Side, Trade

B, S = Side.BUY, Side.SELL


def feed(mon, sides, size=1, t0=0):
    for i, s in enumerate(sides):
        mon.on_trade(Trade(t0 + i * 1000, 100, size, s))


def test_balanced_flow_low_vpin_one_sided_high():
    rng = random.Random(0)
    m = ToxicityMonitor(bucket_vol=10)
    feed(m, [rng.choice((B, S)) for _ in range(2000)])
    low = m.vpin()
    m2 = ToxicityMonitor(bucket_vol=10)
    feed(m2, [B] * 200)
    assert m2.vpin() > 0.95 and low < 0.5 and m2.score() == 1.0 and m.score() < 0.5


def test_flow_sign_and_window():
    m = ToxicityMonitor(flow_window_us=1000)
    feed(m, [B, B, S], t0=0)  # trades at t=0, 1000, 2000
    assert m.flow_sign() == 1
    m.update(2500, 100)  # window keeps only t >= 1500: just the SELL
    assert m.flow_sign() == -1


def test_adverse_markout_raises_score_and_decays():
    m = ToxicityMonitor(horizon_us=100)
    for i in range(10):  # we BUY at 100, mid then drops to 97: adverse
        m.on_fill(AgentFill(i, i, B, 100, 1))
    m.update(1000, 97)
    assert m.markout < -1 and m.score() > 0.8
    m.update(1000 + 20_000_000, 97)  # 20 s later, no new info
    assert m.score() < 0.05


def test_spoofed_depth_does_not_move_toxicity():
    e = build_scenario(1, ToxicAS(size=2, **TUNED), "spoof_only")
    g = e.agents["mm"][0].s
    e.run(60 * 10**6)
    assert g.stats["ticks"] > 1000
    assert g.stats["tox_sum"] / g.stats["ticks"] < 0.3


def test_pulls_under_ignitor_flow():
    e = build_scenario(2, ToxicAS(size=2, **TUNED), "adversarial")
    g = e.agents["mm"][0].s
    e.run(60 * 10**6)
    assert g.stats["pulls"] > 0
