"""Rust ToxicityMonitor must match the Python one exactly on identical streams."""

import random

import pytest

pytest.importorskip("mm_rustext")

from mm.agents.toxic_as import TUNED, ToxicAS  # noqa: E402
from mm.agents.toxicity import ToxicityMonitor  # noqa: E402
from mm.rust_adapters import RustToxicityMonitor, make_rust_toxic_as  # noqa: E402
from mm.scenarios import build_scenario  # noqa: E402
from mm.types import AgentFill, Side, Trade  # noqa: E402

B, S = Side.BUY, Side.SELL


def test_rust_toxicity_matches_python_on_random_stream():
    rng = random.Random(11)
    ops = []
    now = 0
    for _ in range(3000):
        now += rng.randint(0, 20_000)
        r = rng.random()
        if r < 0.55:
            ops.append(("trade", Trade(now, 10_000, rng.randint(1, 9), rng.choice((B, S)))))
        elif r < 0.7:
            ops.append(("fill", AgentFill(now, 1, rng.choice((B, S)), 10_000 + rng.randint(-3, 3), rng.randint(1, 3))))
        else:
            ops.append(("update", now, 10_000 + rng.uniform(-2, 2)))
    py, ru = ToxicityMonitor(), RustToxicityMonitor()
    for op in ops:
        if op[0] == "trade":
            py.on_trade(op[1]); ru.on_trade(op[1])
        elif op[0] == "fill":
            py.on_fill(op[1]); ru.on_fill(op[1])
        else:
            py.update(op[1], op[2]); ru.update(op[1], op[2])
        assert ru.flow_sign() == py.flow_sign()
        assert ru.signed_vol == py._signed_vol
        assert ru.markout == py.markout
        assert ru.score() == py.score()


def test_rust_as_rh_matches_python():
    py = ToxicAS(size=2, **TUNED)
    ru = make_rust_toxic_as(size=2, **TUNED)
    for q in range(-12, 13):
        for var in (0.0, 0.01, 4.0, 33.3, 400.0):
            py.q = ru.q = q
            py.var = ru.var = var
            for m in (9999.0, 10000.5):
                assert ru._rh(m) == py._rh(m)


def test_toxic_as_with_rust_monitor_matches_python_episode():
    def episode(mon):
        e = build_scenario(0, ToxicAS(mon=mon, size=2, **TUNED), "adversarial")
        e.run(60 * 10**6)
        return e.cash["mm"], e.pos["mm"], len(e.fills), e.digest()

    assert episode(RustToxicityMonitor()) == episode(ToxicityMonitor())


def test_full_rust_toxic_as_matches_python_episode():
    def run(agent):
        e = build_scenario(1, agent, "adversarial")
        e.run(60 * 10**6)
        return e.cash["mm"], e.pos["mm"], len(e.fills), e.digest()

    assert run(make_rust_toxic_as(size=2, **TUNED)) == run(ToxicAS(size=2, **TUNED))
