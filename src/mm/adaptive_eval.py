"""Train/held-out evaluation of the adaptive spread floor. Writes ADAPTIVE.md.

Grid (floor_hi x adv_scale) is selected on TRAIN seeds 100-123 in the
adversarial scenario only (predeclared rule: argmax train mean PnL), then
judged untouched on held-out seeds 0-19 (all scenarios, paired vs ours and
vs fixed(k=6)) and fresh seeds 200-209 at 120s adversarial.
"""

import math
import statistics as st
from pathlib import Path

from .agents.adaptive import AdaptiveToxicAS
from .agents.toxic_as import TUNED
from .bench import AGENTS, episode
from .bench_stats import FIXED6, OURS, parse_bench, paired, sanity_check

ROOT = Path(__file__).resolve().parents[2]
TRAIN_SEEDS = range(100, 124)
HELDOUT_SEEDS = range(20)
FRESH_SEEDS = range(200, 210)
GRID_HI = (5.0, 8.0, 12.0, 20.0)
GRID_SCALE = (1.5, 3.0, 6.0)


def adaptive_mk(hi, scale):
    return lambda: AdaptiveToxicAS(size=2, floor_lo=1.0, floor_hi=hi, adv_scale=scale, **TUNED)


def mean_se(xs):
    return st.mean(xs), (st.stdev(xs) / math.sqrt(len(xs)) if len(xs) > 1 else 0.0)


def paired_line(label, hi_eps, lo_eps, metric="pnl"):
    diffs = [a[metric] - b[metric] for a, b in zip(hi_eps, lo_eps)]
    mean, se, t = paired(diffs)
    sig = "yes" if abs(t) > 2.093 else "no"
    return f"| {label} | {mean:.1f} | {se:.1f} | {t:.2f} | {sig} |", (mean, se, t)


def main():
    # ---- train grid (adversarial, seeds 100-123, 200s) ----
    candidates = [("ours (TUNED)", AGENTS[OURS])]
    for hi in GRID_HI:
        for scale in GRID_SCALE:
            candidates.append((f"adaptive hi={hi:g} scale={scale:g}", adaptive_mk(hi, scale)))
    train_rows, best = [], None
    for label, mk in candidates:
        pnls = [episode(s, mk, "adversarial", 200)["pnl"] for s in TRAIN_SEEDS]
        m, se = mean_se(pnls)
        train_rows.append((label, m, se))
        if label.startswith("adaptive") and (best is None or m > best[1]):
            best = (label, m, mk)
    # recover chosen params from the label
    chosen_label = best[0]
    chosen_mk = best[2]
    ours_train = train_rows[0][1]

    # ---- held-out (seeds 0-19, 200s, all scenarios) ----
    held_agents = {FIXED6: AGENTS[FIXED6], OURS: AGENTS[OURS], chosen_label: chosen_mk}
    held = {}
    for scen in ("benign", "informed", "adversarial"):
        for name, mk in held_agents.items():
            held[(scen, name)] = [episode(s, mk, scen, 200) for s in HELDOUT_SEEDS]
    bench = parse_bench(ROOT / "BENCH.md")
    subset = {k: v for k, v in held.items() if k[1] in (FIXED6, OURS)}
    problems = sanity_check(subset, bench)

    # ---- fresh seeds (200-209, 120s adversarial) ----
    fresh = {}
    for name, mk in ((OURS, AGENTS[OURS]), (chosen_label, chosen_mk), (FIXED6, AGENTS[FIXED6])):
        fresh[name] = [episode(s, mk, "adversarial", 120) for s in FRESH_SEEDS]

    # ---- write ADAPTIVE.md ----
    L = ["# Adaptive spread floor — train/held-out evaluation\n"]
    L.append("Online-adaptive `min_half`: `floor = lo + (hi-lo)*clip(-markout/adv_scale, 0, 1)` "
             "(markout = toxicity monitor's trailing EWMA; lo=1.0 fixed). Default TUNED agent "
             "unchanged. Selection rule (predeclared): argmax mean PnL on TRAIN seeds "
             "100-123, adversarial, 200s — chosen before any held-out look.\n")
    L.append("## Train grid (adversarial, seeds 100-123, 200s)\n")
    L.append("| candidate | mean PnL | SE |")
    L.append("|---|---|---|")
    for label, m, se in train_rows:
        mark = " **(selected)**" if label == chosen_label else ""
        L.append(f"| {label}{mark} | {m:.0f} | {se:.0f} |")
    L.append("")
    L.append(f"Selected: **{chosen_label}** (train mean {best[1]:.0f} vs ours {ours_train:.0f}).\n")
    if problems:
        L.append("## Held-out sanity vs BENCH.md: FAILED\n")
        L.extend(f"- {p}" for p in problems)
        L.append("")
    else:
        L.append("## Held-out sanity vs BENCH.md: PASS\n")
        L.append("fixed(k=6) and ours held-out cell means reproduce BENCH.md exactly "
                 "(same sanity check as BENCH_STATS.md), so comparisons share the same episodes.\n")
    L.append("## Held-out paired tests (seeds 0-19, 200s; diff mean ± SE, t, df=19)\n")
    for scen in ("benign", "informed", "adversarial"):
        L.append(f"### {scen}\n")
        L.append("| comparison | mean diff | SE | t | significant (5%)? |")
        L.append("|---|---|---|---|---|")
        for label, hi_name, lo_name in (
            (f"adaptive - ours", chosen_label, OURS),
            (f"adaptive - fixed(k=6)", chosen_label, FIXED6),
            ("ours - fixed(k=6)", OURS, FIXED6),
        ):
            line, _ = paired_line(label, held[(scen, hi_name)], held[(scen, lo_name)])
            L.append(line)
        L.append("")
    L.append("## Fresh seeds (200-209, 120s adversarial, paired)\n")
    L.append("| comparison | mean diff | SE | t | significant (5%)? |")
    L.append("|---|---|---|---|---|")
    for label, hi_name, lo_name in (
        ("adaptive - ours", chosen_label, OURS),
        ("adaptive - fixed(k=6)", chosen_label, FIXED6),
    ):
        line, _ = paired_line(label, fresh[hi_name], fresh[lo_name])
        L.append(line)
    L.append("")
    L.append("Notes: simulator only; held-out/fresh seeds were not used in selection. "
             "See README for the additional real-tape replay check and its caveats.\n")
    text = "\n".join(L)
    (ROOT / "ADAPTIVE.md").write_text(text)
    print(text)
    if problems:
        raise SystemExit("BENCH.md sanity FAILED")


if __name__ == "__main__":
    main()
