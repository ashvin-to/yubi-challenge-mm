import statistics as st
import sys
import time

from .agents.avellaneda_stoikov import ASAgent
from .agents.fixed_spread import FixedSpread
from .agents.toxic_as import TUNED, ToxicAS
from .scenarios import build_scenario

TIGHT = dict(gamma=1.0, min_half=1.0, max_skew=2.0)
AGENTS = {
    "fixed(k=2, naive)": lambda: FixedSpread(k=2, size=2),
    "fixed(k=6, best tuned)": lambda: FixedSpread(k=6, size=2),
    "A-S tight spread": lambda: ASAgent(size=2, **TIGHT),
    "A-S tight + toxicity": lambda: ToxicAS(size=2, **TIGHT),
    "A-S tuned": lambda: ASAgent(size=2, **TUNED),
    "A-S tuned + toxicity (ours)": lambda: ToxicAS(size=2, **TUNED),
}


def episode(seed, mk, scen, secs):
    e = build_scenario(seed, mk(), scen)
    eq = [0.0]
    for t in range(1, secs + 1):
        e.run(t * 10**6)
        eq.append(e.cash["mm"] + e.pos["mm"] * e.reference())
    d = [b - a for a, b in zip(eq, eq[1:])]
    sd = st.pstdev(d)
    peak = mdd = 0.0
    for x in eq:
        peak = max(peak, x)
        mdd = max(mdd, peak - x)
    fills = sum(1 for f in e.fills if "mm" in (f.taker_owner, f.maker_owner))
    return dict(pnl=eq[-1], sharpe=(st.mean(d) / sd if sd else 0.0), mdd=mdd,
                inv=abs(e.pos["mm"]), fills=fills)


def main(secs=200, seeds=20, scens=("benign", "informed", "adversarial")):
    t0 = time.time()
    print(f"Params: {secs}s sim x {seeds} seeds per cell, latency 500us, timer 10ms, size 2, "
          "zero fees. Sharpe = mean/std of 1s equity increments (per sqrt-second).\n")
    seed_ids = range(seeds)  # held-out: tuning used seeds 100-123
    for scen in scens:
        print(f"### {scen}\n")
        print("| agent | mean PnL | PnL std | win% | Sharpe | max DD | mean abs inv | fills |")
        print("|---|---|---|---|---|---|---|---|")
        for name, mk in AGENTS.items():
            r = [episode(s, mk, scen, secs) for s in seed_ids]
            m = lambda k: st.mean(x[k] for x in r)
            win = 100 * sum(x["pnl"] > 0 for x in r) / len(r)
            print(f"| {name} | {m('pnl'):.0f} | {st.pstdev([x['pnl'] for x in r]):.0f} | {win:.0f} | "
                  f"{m('sharpe'):.2f} | {m('mdd'):.0f} | {m('inv'):.1f} | {m('fills'):.0f} |")
        print()
    print(f"(wall time {time.time()-t0:.0f}s)", file=sys.stderr)


if __name__ == "__main__":
    a = sys.argv[1:]
    main(*(int(x) for x in a)) if a else main()
