"""One-factor-at-a-time robustness sweep (fresh seeds, no retuning). Writes BENCH_ROBUSTNESS.md."""

import math
import statistics as st
from pathlib import Path

from .agents.avellaneda_stoikov import ASAgent
from .agents.fixed_spread import FixedSpread
from .agents.toxic_as import TUNED, ToxicAS
from .scenarios import build_scenario

ROOT = Path(__file__).resolve().parents[2]
SEEDS = range(200, 210)  # fresh seeds, never used for tuning
SECS = 120
SCENARIO = "adversarial"
AGENTS = {
    "fixed(k=6, best tuned)": lambda: FixedSpread(k=6, size=2),
    "A-S tuned": lambda: ASAgent(size=2, **TUNED),
    "A-S tuned + toxicity (ours)": lambda: ToxicAS(size=2, **TUNED),
}
CELLS = [
    ("baseline", {}),
    ("latency 5 ms", dict(latency_us=5_000)),
    ("noise x0.5", dict(noise_rate_scale=0.5)),
    ("noise x2", dict(noise_rate_scale=2.0)),
    ("informed x2", dict(informed_rate_scale=2.0)),
    ("jump_sd x2", dict(jump_sd=30.0)),
    ("sniper size x2", dict(sniper_size_scale=2.0)),
    ("timer 50 ms", dict(timer_us=50_000)),
]
OURS = "A-S tuned + toxicity (ours)"
FIXED6 = "fixed(k=6, best tuned)"


def episode(seed, mk, scen_kw):
    e = build_scenario(seed, mk(), SCENARIO, **scen_kw)
    eq = [0.0]
    for t in range(1, SECS + 1):
        e.run(t * 10**6)
        eq.append(e.cash["mm"] + e.pos["mm"] * e.reference())
    peak = mdd = 0.0
    for x in eq:
        peak = max(peak, x)
        mdd = max(mdd, peak - x)
    return eq[-1], mdd


def mean_se(xs):
    return st.mean(xs), (st.stdev(xs) / math.sqrt(len(xs)) if len(xs) > 1 else 0.0)


def main():
    # results[(cell_label, agent)] = (mean_pnl, se_pnl, mean_mdd)
    results = {}
    for label, kw in CELLS:
        for name, mk in AGENTS.items():
            eps = [episode(s, mk, kw) for s in SEEDS]
            pnl_mean, pnl_se = mean_se([p for p, _ in eps])
            results[(label, name)] = (pnl_mean, pnl_se, st.mean(d for _, d in eps))

    losing = [(label, results[(label, OURS)][0], results[(label, FIXED6)][0])
              for label, _ in CELLS
              if results[(label, OURS)][0] < results[(label, FIXED6)][0]]

    lines = ["# Robustness sweep\n"]
    lines.append(f"Scenario `{SCENARIO}`, {SECS}s sim, fresh seeds {SEEDS.start}-{SEEDS.stop - 1} "
                 "(never used for tuning), size 2, zero fees. One factor varied at a time "
                 "against the baseline (latency 500us, timer 10ms, jump_sd 15, sniper size 8). "
                 "No retuning. Max DD = mean over seeds of per-episode max drawdown (as in BENCH.md).\n")
    if losing:
        lines.append("## ⚠ FLAG: ours loses to fixed(k=6) in the following cells\n")
        for label, ours_pnl, fixed_pnl in losing:
            lines.append(f"- **{label}**: ours mean PnL {ours_pnl:.0f} < fixed(k=6) {fixed_pnl:.0f}")
        lines.append("")
    else:
        lines.append("## No cell where ours loses to fixed(k=6) on mean PnL\n")

    lines.append("| cell | agent | mean PnL | SE | mean max DD |")
    lines.append("|---|---|---|---|---|")
    for label, _ in CELLS:
        for name in AGENTS:
            pnl, se, mdd = results[(label, name)]
            lines.append(f"| {label} | {name} | {pnl:.0f} | {se:.0f} | {mdd:.0f} |")
        lines.append("")
    text = "\n".join(lines)
    (ROOT / "BENCH_ROBUSTNESS.md").write_text(text)
    print(text)


if __name__ == "__main__":
    main()
