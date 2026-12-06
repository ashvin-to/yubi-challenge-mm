"""Staged arena-defense evaluation per ARENA_PROTOCOL.md (frozen).

Stages are run as separate invocations so the test seeds cannot be touched
before the validation verdict exists:
  python -m mm.arena_eval --stage train
  python -m mm.arena_eval --stage validation [--candidates C1,C2,...]
  python -m mm.arena_eval --stage test [--winner C1]
  python -m mm.arena_eval --stage robustness [--winner C1]
"""

import argparse
import statistics as st

from .agents.arena_variants import (
    PennyMatchToxicAS,
    RandomQuoteAgent,
    SoftToxToxicAS,
    TouchImproveToxicAS,
)
from .agents.avellaneda_stoikov import ASAgent
from .agents.fixed_spread import FixedSpread
from .agents.toxic_as import TUNED, ToxicAS
from .arena import episode
from .bench import AGENTS as BENCH_AGENTS
from .bench_stats import paired
from .robustness import CELLS
from .scenarios import build_scenario

FIXED6 = "fixed(k=6, best tuned)"
TUNED_NAME = "A-S tuned"
OURS = "A-S tuned + toxicity (ours)"
T_CRIT = 2.71  # Bonferroni alpha=0.05/4 two-sided, df=39

FOCALS = {
    "ours": lambda: ToxicAS(size=2, **TUNED),
    "plain": lambda: ASAgent(size=2, **TUNED),
    "C1": lambda: SoftToxToxicAS(size=2, **TUNED),
    "C2": lambda: TouchImproveToxicAS(size=2, **TUNED),
    "C3": lambda: PennyMatchToxicAS(size=2, **TUNED),
    "C4": lambda: ToxicAS(size=2, **TUNED),  # + timer_jitter=0.2 via arena kwarg
}


def opponents(pool):
    ops = [(FIXED6, BENCH_AGENTS[FIXED6]), (TUNED_NAME, BENCH_AGENTS[TUNED_NAME])]
    if pool in ("validation", "test"):
        ops += [
            ("fixed(k=3)", lambda: FixedSpread(k=3, size=2)),
            ("A-S gamma0.3 min_half2", lambda: ASAgent(size=2, gamma=0.3, min_half=2, max_skew=2.0)),
        ]
    if pool == "test":
        ops.append(("random", lambda: RandomQuoteAgent()))
    return ops


def run_arena_labels(labels, pool, seeds, secs=120, penny=False):
    """{label: [metric dicts per seed]} for focal agent in the given pool."""
    out = {}
    for label in labels:
        rows = []
        for s in seeds:
            specs = [("focal", FOCALS[label])] + opponents(pool)
            kw = {"penny": penny}
            if label == "C4":
                kw["agent_jitter"] = {"focal": 0.2}
            res, _e = episode(s, specs, secs, **kw)
            total_fills = sum(r["fills"] for r in res.values()) or 1
            f = res["focal"]
            rows.append({"pnl": f["pnl"], "mdd": f["mdd"], "inv": f["inv"],
                         "fills": f["fills"], "share": f["fills"] / total_fills})
        out[label] = rows
    return out


def solo_rows(label, seeds, secs=200):
    rows = []
    for s in seeds:
        kw = {"timer_jitter": 0.2} if label == "C4" else {}
        e = build_scenario(s, FOCALS[label](), "adversarial", **kw)
        e.run(secs * 10**6)
        eq = e.cash["mm"] + e.pos["mm"] * e.reference()
        rows.append({"pnl": eq})
    return rows


def fmt(xs):
    return f"{st.mean(xs):.0f}±{(st.stdev(xs) / len(xs) ** 0.5 if len(xs) > 1 else 0):.0f}"


def print_means(results):
    for label, rows in results.items():
        print(f"  {label:<8} PnL {fmt([r['pnl'] for r in rows])}  maxDD {fmt([r['mdd'] for r in rows])}  "
              f"fills {fmt([r['fills'] for r in rows])}  share {st.mean(r['share'] for r in rows):.2f}  "
              f"mean|inv| {st.mean(r['inv'] for r in rows):.1f}")


def print_paired(results, base="ours"):
    for label, rows in results.items():
        if label == base:
            continue
        for metric in ("pnl", "mdd"):
            diffs = [a[metric] - b[metric] for a, b in zip(rows, results[base])]
            mean, se, t = paired(diffs)
            print(f"  {label} - {base} {metric}: {mean:.1f}±{se:.1f} t={t:.2f}")


def stage_train():
    labels = ["ours", "plain", "C1", "C2", "C3", "C4"]
    res = run_arena_labels(labels, "train", range(300, 340), penny=False)
    print("TRAIN (seeds 300-339, train pool, 120s) means:")
    print_means(res)
    print("paired vs ours:")
    print_paired(res)
    return res


def stage_validation(candidates):
    labels = ["ours", "plain"] + [c for c in candidates if c not in ("ours", "plain")]
    res = run_arena_labels(labels, "validation", range(400, 440), penny=False)
    print("VALIDATION (seeds 400-439, validation pool, 120s) means:")
    print_means(res)
    print("paired vs ours (arena):")
    print_paired(res)
    print("solo gate (adversarial solo, seeds 400-439, 200s) vs ours:")
    solo = {}
    for label in labels:
        solo[label] = solo_rows(label, range(400, 440), 200)
    verdicts = {}
    for label in labels:
        if label == "ours":
            continue
        d_pnl = [a["pnl"] - b["pnl"] for a, b in zip(res[label], res["ours"])]
        _m, _se, t_pnl = paired(d_pnl)
        d_dd = [a["mdd"] - b["mdd"] for a, b in zip(res[label], res["ours"])]
        _m2, _se2, t_dd = paired(d_dd)
        d_solo = [a["pnl"] - b["pnl"] for a, b in zip(solo[label], solo["ours"])]
        s_mean, s_se, s_t = paired(d_solo)
        sig_pnl = abs(t_pnl) > T_CRIT and st.mean(d_pnl) > 0
        dd_ok = t_dd <= T_CRIT
        solo_ok = s_mean >= -s_se
        verdicts[label] = sig_pnl and dd_ok and solo_ok
        print(f"  {label}: arenaPnl t={t_pnl:.2f} sig={sig_pnl}  maxDD t={t_dd:.2f} ok={dd_ok}  "
              f"solo diff {s_mean:.0f}±{s_se:.0f} ok={solo_ok}  -> {'ADOPTABLE' if verdicts[label] else 'no change'}")
    passing = [l for l in labels if l != "ours" and verdicts.get(l)]
    if passing:
        winner = max(passing, key=lambda l: st.mean(
            [a["pnl"] - b["pnl"] for a, b in zip(res[l], res["ours"])]))
        print(f"WINNER: {winner}")
    else:
        print("WINNER: none (no change)")


def stage_test(winner=None):
    labels = ["ours", "plain"] + ([winner] if winner and winner not in ("ours", "plain") else [])
    res = run_arena_labels(labels, "test", range(500, 540), penny=True)
    print("TEST (seeds 500-539, test pool + penny, 120s) means:")
    print_means(res)
    print("paired vs ours (descriptive only):")
    print_paired(res)


def stage_robustness(winner=None):
    labels = [l for l in (winner, "ours") if l] + ["fixed6"]
    factories = {"fixed6": BENCH_AGENTS[FIXED6], **{k: FOCALS[k] for k in labels if k != "fixed6"}}
    print("ROBUSTNESS (solo adversarial, seeds 600-609, 120s):")
    losers = []
    for cell, kw in CELLS:
        cells = {}
        for label in labels:
            rows = []
            for s in range(600, 610):
                kk = dict(kw)
                if label == "C4":
                    kk["timer_jitter"] = 0.2
                e = build_scenario(s, factories[label](), "adversarial", **kk)
                eq = [0.0]
                for t in range(1, 121):
                    e.run(t * 10**6)
                    eq.append(e.cash["mm"] + e.pos["mm"] * e.reference())
                peak = mdd = 0.0
                for x in eq:
                    peak = max(peak, x)
                    mdd = max(mdd, peak - x)
                rows.append((eq[-1], mdd))
            cells[label] = (st.mean(p for p, _ in rows), st.mean(d for _, d in rows))
        desc = "  ".join(f"{l}:{cells[l][0]:.0f}/{cells[l][1]:.0f}" for l in labels)
        print(f"  {cell:<18} {desc}")
        if winner:
            if cells[winner][0] < cells["ours"][0]:
                losers.append(f"{cell}: winner {cells[winner][0]:.0f} < ours {cells['ours'][0]:.0f}")
            if cells[winner][0] < cells["fixed6"][0]:
                losers.append(f"{cell}: winner {cells[winner][0]:.0f} < fixed6 {cells['fixed6'][0]:.0f}")
    if losers:
        print("LOSING CELLS (winner):")
        for x in losers:
            print(f"  !! {x}")


def main():
    p = argparse.ArgumentParser(description="Arena defense staged evaluation (see ARENA_PROTOCOL.md)")
    p.add_argument("--stage", required=True, choices=["train", "validation", "test", "robustness"])
    p.add_argument("--candidates", default="C1,C2,C3,C4", help="validation candidates, comma-separated")
    p.add_argument("--winner", default=None, help="validation winner label for test/robustness stages")
    a = p.parse_args()
    if a.stage == "train":
        stage_train()
    elif a.stage == "validation":
        stage_validation([c.strip() for c in a.candidates.split(",") if c.strip()])
    elif a.stage == "test":
        stage_test(a.winner)
    else:
        stage_robustness(a.winner)


if __name__ == "__main__":
    main()
