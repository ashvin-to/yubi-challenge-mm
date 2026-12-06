"""Head-to-head arena: competing market makers in one shared book, plus adversaries.

Usage: python -m mm.arena [--secs 120] [--seeds 5] [--seed-start 0] [--penny | --no-penny]
"""

import argparse
import random
import statistics as st

from .bench import AGENTS
from .engine import Engine
from .risk.guard import Limits, RiskGuard
from .scenarios import INFORMED, NOISE
from .traders import InformedTrader, NoiseTrader, PennyJumper

DEFAULT_SPECS = ("fixed(k=6, best tuned)", "A-S tuned", "A-S tuned + toxicity (ours)")


def build_arena(seed, specs=None, penny=True, penny_rate_hz=50, penny_size=1,
                latency_us=500, timer_us=10_000, jump_rate=0.2, informed=True,
                shuffle_registration=True, timer_phase_span_us=None, agent_jitter=None):
    """One Engine, one book, every agent behind its own RiskGuard/SimExchange.

    Fairness (Step-1 audit): registration order is shuffled per seed and each
    agent gets a seeded timer phase, both deterministic from `seed`, so no
    slot systematically quotes first. `agent_jitter` maps owner -> timer_jitter.
    """
    if specs is None:
        specs = [(name, AGENTS[name]) for name in DEFAULT_SPECS]
    specs = list(specs)
    rng = random.Random(seed * 1_000_003 + 17)
    if shuffle_registration:
        rng.shuffle(specs)
    span = timer_us if timer_phase_span_us is None else timer_phase_span_us
    # stratified phases: evenly spaced offsets shuffled per seed (independent stream),
    # plus per-agent latency jitter +-20% around latency_us, also per seed.
    rng_phase = random.Random(seed * 999_983 + 101)
    n = len(specs)
    base_phases = [int(span * i / n) for i in range(n)] if span > 0 else [0] * n
    rng_phase.shuffle(base_phases)
    phases = {name: base_phases[i] for i, (name, _mk) in enumerate(specs)}
    latencies = {name: max(1, int(latency_us * rng_phase.uniform(0.8, 1.2)))
                 for name, _mk in specs}
    jitter = agent_jitter or {}
    e = Engine(seed, jump_rate=jump_rate)
    NoiseTrader(e, **NOISE).start()
    if informed:
        InformedTrader(e, **INFORMED).start()
    if penny:
        PennyJumper(e, owners=[name for name, _ in specs],
                    rate_hz=penny_rate_hz, size=penny_size).start()
    for name, mk in specs:
        e.add_agent(name, RiskGuard(mk(), Limits()), latency_us=latencies[name], timer_us=timer_us,
                    timer_phase_us=phases[name], timer_jitter=jitter.get(name, 0.0))
    return e


def episode(seed, specs=None, secs=120, **kw):
    """Run one arena episode; returns ({agent: {pnl, mdd, fills}}, engine)."""
    if specs is None:
        specs = [(name, AGENTS[name]) for name in DEFAULT_SPECS]
    names = [name for name, _ in specs]
    e = build_arena(seed, specs, **kw)
    eq = {n: [0.0] for n in names}
    inv = {n: [] for n in names}
    for t in range(1, secs + 1):
        e.run(t * 10**6)
        ref = e.reference()
        for n in names:
            eq[n].append(e.cash[n] + e.pos[n] * ref)
            inv[n].append(abs(e.pos[n]))
    out = {}
    for n in names:
        peak = mdd = 0.0
        for x in eq[n]:
            peak = max(peak, x)
            mdd = max(mdd, peak - x)
        out[n] = {
            "pnl": eq[n][-1],
            "mdd": mdd,
            "inv": st.mean(inv[n]) if inv[n] else 0.0,
            "fills": sum(1 for f in e.fills if n in (f.taker_owner, f.maker_owner)),
        }
    return out, e


def run_arena(seeds=range(5), secs=120, specs=None, **kw):
    """Aggregate arena results over seeds: {agent: {mean_pnl, mean_mdd, mean_fills}}."""
    if specs is None:
        specs = [(name, AGENTS[name]) for name in DEFAULT_SPECS]
    acc = {name: {"pnl": [], "mdd": [], "fills": []} for name, _ in specs}
    for s in seeds:
        res, _e = episode(s, specs, secs, **kw)
        for name, r in res.items():
            for k in ("pnl", "mdd", "fills"):
                acc[name][k].append(r[k])
    return {name: {f"mean_{k}": st.mean(v) for k, v in d.items()} for name, d in acc.items()}


def main(argv=None):
    p = argparse.ArgumentParser(description="Head-to-head market-maker arena")
    p.add_argument("--secs", type=int, default=120)
    p.add_argument("--seeds", type=int, default=5, help="number of seeds from --seed-start")
    p.add_argument("--seed-start", type=int, default=0)
    p.add_argument("--penny", action=argparse.BooleanOptionalAction, default=True,
                   help="enable the penny-jumping adversary (default on)")
    a = p.parse_args(argv)
    agg = run_arena(range(a.seed_start, a.seed_start + a.seeds), a.secs, penny=a.penny)
    print(f"arena secs={a.secs} seeds={a.seed_start}..{a.seed_start + a.seeds - 1} penny={a.penny}")
    print(f"{'agent':<32}{'mean_pnl':>10}{'mean_maxDD':>12}{'mean_fills':>12}")
    for name, r in agg.items():
        print(f"{name:<32}{r['mean_pnl']:>10.0f}{r['mean_mdd']:>12.0f}{r['mean_fills']:>12.0f}")


if __name__ == "__main__":
    main()
