"""Measured simulator throughput (analysis script; not used by bench/tests).

Usage: python -m mm.throughput [--agent ours] [--secs 120] [--runs 5] [--seed 0]
       [--noise-rate-scale X] [--informed-rate-scale X]
"""

import argparse
import heapq
import statistics as st
import time

from .agents.avellaneda_stoikov import ASAgent
from .agents.fixed_spread import FixedSpread
from .agents.toxic_as import TUNED, ToxicAS
from .rust_adapters import make_rust_toxic_as
from .scenarios import build_scenario

AGENTS = {
    "ours": lambda: ToxicAS(size=2, **TUNED),
    "ours_rust": lambda: make_rust_toxic_as(size=2, **TUNED),
    "tuned": lambda: ASAgent(size=2, **TUNED),
    "fixed6": lambda: FixedSpread(k=6, size=2),
}


def run_counted(e, until_us):
    """Engine.run replica that also counts processed events."""
    n = 0
    while e._q and e._q[0][0] <= until_us:
        t, _, fn, args = heapq.heappop(e._q)
        e.now = t
        fn(*args)
        n += 1
    e.now = until_us
    return n


def measure_one(agent="ours", seed=0, secs=120, scenario="adversarial", **scenario_kw):
    e = build_scenario(seed, AGENTS[agent](), scenario, **scenario_kw)
    t0 = time.perf_counter()
    events = run_counted(e, secs * 10**6)
    wall = time.perf_counter() - t0
    return wall, events


def measure(agent="ours", seed=0, secs=120, runs=5, scenario="adversarial", **scenario_kw):
    sim_rates, event_rates, walls, all_events = [], [], [], []
    for _ in range(runs):
        wall, events = measure_one(agent, seed, secs, scenario, **scenario_kw)
        walls.append(wall)
        all_events.append(events)
        sim_rates.append(secs / wall)
        event_rates.append(events / wall)
    return {
        "median_sim_s_per_wall_s": st.median(sim_rates),
        "median_events_per_s": st.median(event_rates),
        "median_wall_s": st.median(walls),
        "median_events": st.median(all_events),
        "sim_rates": sim_rates,
        "event_rates": event_rates,
    }


def main(argv=None):
    p = argparse.ArgumentParser(description="Measure simulator throughput")
    p.add_argument("--agent", default="ours", choices=sorted(AGENTS))
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--secs", type=int, default=120)
    p.add_argument("--runs", type=int, default=5)
    p.add_argument("--scenario", default="adversarial")
    p.add_argument("--noise-rate-scale", type=float, default=1.0)
    p.add_argument("--informed-rate-scale", type=float, default=1.0)
    a = p.parse_args(argv)
    r = measure(a.agent, a.seed, a.secs, a.runs, a.scenario,
                noise_rate_scale=a.noise_rate_scale,
                informed_rate_scale=a.informed_rate_scale)
    print(f"agent={a.agent} scenario={a.scenario} secs={a.secs} runs={a.runs} seed={a.seed} "
          f"noise_x={a.noise_rate_scale} informed_x={a.informed_rate_scale}")
    print(f"median wall s/run: {r['median_wall_s']:.3f}")
    print(f"median sim-seconds per wall-second: {r['median_sim_s_per_wall_s']:.1f}")
    print(f"median engine events per second: {r['median_events_per_s']:.0f} "
          f"(median events/run: {r['median_events']:.0f})")
    print("per-run sim-s/wall-s:", " ".join(f"{x:.1f}" for x in r["sim_rates"]))
    print("per-run events/s:", " ".join(f"{x:.0f}" for x in r["event_rates"]))


if __name__ == "__main__":
    main()
