"""Paired per-seed statistics for the BENCH.md cells (same seeds/settings as bench).

Writes BENCH_STATS.md. Paired = same seed episode under both agents, diff taken
per seed, then a one-sample t over the 20 diffs (df=19, |t| > 2.09 ~= p < 0.05).
"""

import math
import statistics as st
from pathlib import Path

from .bench import AGENTS, episode

ROOT = Path(__file__).resolve().parents[2]
SCENARIOS = ("benign", "informed", "adversarial")
SEEDS = range(20)
SECS = 200
OURS = "A-S tuned + toxicity (ours)"
FIXED6 = "fixed(k=6, best tuned)"
TUNED = "A-S tuned"
TIGHT = "A-S tight spread"
TIGHT_TOX = "A-S tight + toxicity"
NEEDED = (FIXED6, TUNED, OURS, TIGHT, TIGHT_TOX)
T_CRIT = 2.093  # two-sided 5%, df=19


def paired(diffs):
    n = len(diffs)
    mean = st.mean(diffs)
    sd = st.stdev(diffs) if n > 1 else 0.0
    se = sd / math.sqrt(n)
    if se > 0:
        t = mean / se
    else:
        t = math.inf if mean > 0 else (-math.inf if mean < 0 else 0.0)
    return mean, se, t


def parse_bench(path):
    """{(scenario, agent): (mean_pnl_str, max_dd_str)} from BENCH.md tables."""
    out, scen = {}, None
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if line.startswith("### "):
            scen = line[4:].strip()
        elif scen and line.startswith("|") and "mean PnL" not in line and "---" not in line:
            cols = [c.strip() for c in line.strip("|").split("|")]
            if len(cols) >= 6 and cols[0] in AGENTS:
                out[(scen, cols[0])] = (cols[1], cols[5])
    return out


def collect():
    results = {}
    for scen in SCENARIOS:
        for name in NEEDED:
            mk = AGENTS[name]
            results[(scen, name)] = [episode(s, mk, scen, SECS) for s in SEEDS]
    return results


def sanity_check(results, bench):
    problems = []
    for (scen, name), eps in sorted(results.items()):
        if (scen, name) not in bench:
            problems.append(f"{scen}/{name}: missing from BENCH.md")
            continue
        want_pnl, want_dd = bench[(scen, name)]
        got_pnl = f"{st.mean(e['pnl'] for e in eps):.0f}"
        got_dd = f"{st.mean(e['mdd'] for e in eps):.0f}"
        if got_pnl != want_pnl:
            problems.append(f"{scen}/{name}: mean PnL computed {got_pnl} != BENCH.md {want_pnl}")
        if got_dd != want_dd:
            problems.append(f"{scen}/{name}: max DD computed {got_dd} != BENCH.md {want_dd}")
    return problems


def fmt_t(t):
    return "inf" if math.isinf(t) else f"{t:.2f}"


def main():
    results = collect()
    bench = parse_bench(ROOT / "BENCH.md")
    problems = sanity_check(results, bench)

    lines = []
    lines.append("# Paired statistics (per-seed differences)\n")
    lines.append(f"Same setup as BENCH.md ({SECS}s sim x {SEEDS.start}-{SEEDS.stop - 1} seeds per cell, "
                 "latency 500us, timer 10ms, size 2, zero fees), reusing `bench.episode`. "
                 "For each comparison the per-seed difference is taken first, then "
                 f"mean +/- SE and a one-sample t over the {len(list(SEEDS))} paired diffs "
                 f"(df={len(list(SEEDS)) - 1}; |t| > {T_CRIT} is significant at 5%).\n")
    if problems:
        lines.append("## Sanity check vs BENCH.md: FAILED\n")
        lines.append("Computed per-cell means disagree with BENCH.md:\n")
        lines.extend(f"- {p}" for p in problems)
        lines.append("")
    else:
        n_cells = len(NEEDED) * len(SCENARIOS)
        lines.append(f"## Sanity check vs BENCH.md: PASS\n")
        lines.append(f"All {n_cells} recomputed per-cell mean PnL and mean max DD values "
                     "match BENCH.md exactly (to its printed rounding).\n")

    comparisons = [
        ("(a) ours - fixed(k=6)", OURS, FIXED6, "pnl"),
        ("(b) A-S tuned - fixed(k=6)", TUNED, FIXED6, "pnl"),
        ("(c) A-S tight + toxicity - A-S tight", TIGHT_TOX, TIGHT, "pnl"),
        ("(c) A-S tight + toxicity - A-S tight (max DD)", TIGHT_TOX, TIGHT, "mdd"),
        ("(d) ours - A-S tuned", OURS, TUNED, "pnl"),
    ]
    for scen in SCENARIOS:
        lines.append(f"## {scen}\n")
        lines.append("| comparison | metric | mean diff | SE | t | significant (5%)? |")
        lines.append("|---|---|---|---|---|---|")
        for label, hi, lo, metric in comparisons:
            diffs = [a[metric] - b[metric]
                     for a, b in zip(results[(scen, hi)], results[(scen, lo)])]
            mean, se, t = paired(diffs)
            sig = "yes" if abs(t) > T_CRIT else "no"
            lines.append(f"| {label} | {metric} | {mean:.1f} | {se:.1f} | {fmt_t(t)} | {sig} |")
        lines.append("")
    lines.append("Notes: positive PnL diff = first agent better. For (c) max DD, "
                 "positive diff = toxicity *increased* drawdown (worse). "
                 "Significance is per-comparison and unadjusted for multiple testing.\n")

    text = "\n".join(lines)
    (ROOT / "BENCH_STATS.md").write_text(text)
    print(text)
    if problems:
        raise SystemExit("BENCH.md sanity check FAILED")


if __name__ == "__main__":
    main()
