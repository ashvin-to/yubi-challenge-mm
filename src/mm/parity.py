"""Parity harness: one sha256 per (scenario, agent, seed) run, over everything observable.

Hash covers, in execution order: every Engine.submit and Engine.cancel as
(now, owner, side, price, size) -- captured by wrapping Engine.submit/cancel
on the instance inside this script only (no engine edits; for cancels of
orders no longer resting, side/price/size are recorded as 0) -- then the full
fill log, final cash/pos per owner, and snapshot(5) every 100 ms interleaved
in time order (order/cancel lines are hashed as they happen; snapshot, fill
log and final state are hashed in run order around them).

Usage: python -m mm.parity > tests/golden_parity.txt
"""

import hashlib
from dataclasses import astuple

from .agents.avellaneda_stoikov import ASAgent
from .agents.fixed_spread import FixedSpread
from .agents.toxic_as import TUNED, ToxicAS
from .scenarios import build_scenario

AGENTS = {
    "fixed(k=6, best tuned)": lambda: FixedSpread(k=6, size=2),
    "A-S tuned": lambda: ASAgent(size=2, **TUNED),
    "A-S tuned + toxicity (ours)": lambda: ToxicAS(size=2, **TUNED),
}
SCENARIOS = ("benign", "informed", "adversarial")
SNAPSHOT_EVERY_US = 100_000


def run_one(scenario, agent_name, seed, secs=60):
    h = hashlib.sha256()

    def put(line):
        h.update(line.encode())

    e = build_scenario(seed, AGENTS[agent_name](), scenario)
    orig_submit, orig_cancel = e.submit, e.cancel

    def submit_rec(o):
        put(f"submit|{e.now}|{o.owner}|{int(o.side)}|{o.price}|{o.size}\n")
        return orig_submit(o)

    def cancel_rec(oid, owner):
        ro = e.book.index.get(oid)
        if ro is None:
            put(f"cancel|{e.now}|{owner}|0|0|0\n")
        else:
            put(f"cancel|{e.now}|{owner}|{int(ro.side)}|{ro.price}|{ro.size}\n")
        return orig_cancel(oid, owner)

    e.submit = submit_rec
    e.cancel = cancel_rec

    def snap(t):
        s = e.book.snapshot(5)
        put(f"snap|{t}|{s.bids}|{s.asks}\n")

    snap(0)
    for t in range(SNAPSHOT_EVERY_US, secs * 10**6 + 1, SNAPSHOT_EVERY_US):
        e.run(t)
        snap(t)

    for f in e.fills:
        put(f"fill|{astuple(f)}\n")
    for owner in sorted(set(e.cash) | set(e.pos)):
        put(f"final|{owner}|{e.cash.get(owner, 0)}|{e.pos.get(owner, 0)}\n")
    return h.hexdigest()


def compute_hashes(seeds=range(5), secs=60):
    """{(scenario, agent, seed): sha256 hex} for scenarios x agents x seeds."""
    out = {}
    for scen in SCENARIOS:
        for name in AGENTS:
            for seed in seeds:
                out[(scen, name, seed)] = run_one(scen, name, seed, secs)
    return out


def golden_lines(hashes=None):
    hashes = hashes if hashes is not None else compute_hashes()
    return [f"{scen}\t{name}\t{seed}\t{digest}"
            for (scen, name, seed), digest in sorted(hashes.items())]


def main():
    for line in golden_lines():
        print(line)


if __name__ == "__main__":
    main()
