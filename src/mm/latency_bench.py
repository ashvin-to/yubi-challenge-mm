"""Decision-latency + throughput evidence (Step 6): interleaved A/B/C modes.

Modes: python (ToxicAS + Python book), rust_agent (+ Rust monitor/A-S math),
rust_agent_book (+ Rust order book). Loads: adversarial scenario at x1/x10
noise+informed rates. on_timer is timed through RiskGuard with
perf_counter_ns, >=200k ticks per rep after a 5s warm-up, reps interleaved
A,B,C,... to cancel drift. Throughput measured in the same interleaving.
"""

import gc
import statistics as st
import subprocess
import sys
import time

from .agents.toxic_as import TUNED, ToxicAS
from .rust_adapters import RustOrderBook, make_rust_toxic_as
from .scenarios import build_scenario
from .throughput import run_counted

MODES = ("python", "rust_agent", "rust_agent_book")
TICKS = 200_000
REPS = 5


def build(mode, load):
    if mode == "python":
        agent = ToxicAS(size=2, **TUNED)
    else:
        agent = make_rust_toxic_as(size=2, **TUNED)
    e = build_scenario(0, agent, "adversarial",
                       noise_rate_scale=float(load), informed_rate_scale=float(load))
    if mode == "rust_agent_book":
        e.book = RustOrderBook()
    return e


def guard_of(e):
    return e.agents["mm"][0]


def warmup(e, seconds=5.0):
    g = guard_of(e)
    deadline = time.perf_counter() + seconds
    while time.perf_counter() < deadline:
        g.on_timer()


def measure_ticks(e, n=TICKS):
    g = guard_of(e)
    durations = []
    append = durations.append
    pc = time.perf_counter_ns
    for _ in range(n):
        t0 = pc()
        g.on_timer()
        append(pc() - t0)
    return durations


def pct(sorted_vals, p):
    k = max(0, min(len(sorted_vals) - 1, int(p / 100 * len(sorted_vals))))
    return sorted_vals[k] / 1000.0  # us


def summarize(series):
    """series: list of duration lists (per rep) -> {pct: (median, lo, hi)} in us."""
    out = {}
    for p in (50, 90, 99, 99.9, 100):
        vals = [pct(sorted(s), p) for s in series]
        out[p] = (st.median(vals), min(vals), max(vals))
    return out


def machine_info():
    cpu = "unknown CPU"
    try:
        for line in open("/proc/cpuinfo"):
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    try:
        rustc = subprocess.run(["rustc", "--version"], capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        rustc = "rustc unavailable"
    return cpu, sys.version.split()[0], rustc


def main():
    cpu, pyv, rustv = machine_info()
    print(f"machine: {cpu}; python {pyv}; {rustv}")
    for load in (1, 10):
        engines, tick_series, thr = {}, {m: [] for m in MODES}, {m: [] for m in MODES}
        for mode in MODES:
            e = build(mode, load)
            e.run(2 * 10**6)  # populate book/trades
            warmup(e, 5.0)
            engines[mode] = e
        for _rep in range(REPS):
            for mode in MODES:
                tick_series[mode].append(measure_ticks(engines[mode]))
                # throughput on a fresh engine, same interleaving
                te = build(mode, load)
                t0 = time.perf_counter()
                ev = run_counted(te, 120 * 10**6)
                wall = time.perf_counter() - t0
                thr[mode].append((120 / wall, ev / wall))
        print(f"\nload x{load}: on_timer latency through RiskGuard (us, median of {REPS} reps [range])")
        print(f"{'mode':<20}{'p50':>16}{'p90':>16}{'p99':>16}{'p99.9':>16}{'max':>16}  p99 gc-off")
        for mode in MODES:
            s = summarize(tick_series[mode])
            gc.disable()
            try:
                gc_s = summarize([measure_ticks(engines[mode])])
            finally:
                gc.enable()
            cells = " ".join(f"{s[p][0]:.1f}[{s[p][1]:.1f},{s[p][2]:.1f}]".rjust(16) for p in (50, 90, 99, 99.9, 100))
            print(f"{mode:<20}{cells}  {gc_s[99][0]:.1f}")
        print(f"throughput (120s sim, median of {REPS}):")
        for mode in MODES:
            sims = [x[0] for x in thr[mode]]
            evs = [x[1] for x in thr[mode]]
            print(f"  {mode:<20} sim-s/wall-s {st.median(sims):.0f} [{min(sims):.0f},{max(sims):.0f}]  "
                  f"events/s {st.median(evs):.0f} [{min(evs):.0f},{max(evs):.0f}]")


if __name__ == "__main__":
    main()
