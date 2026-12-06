# Rust evidence (Phase 10)

Scope: Rust hot-path cores on this branch — ToxicityMonitor, A-S `_rh` math,
OrderBook — exercised through Python adapters (`src/mm/rust_adapters.py`),
plus the Docker gate decision for the default image. Default (pure-Python)
paths are untouched: bench/stats/robustness reports are byte-identical.

## Parity (golden hashes, 45 runs each)

`tests/golden_parity.txt` (3 scenarios x 3 agents x seeds 0-4, 60s) recomputed
in four modes — (a) Python, (b) Rust monitor, (c) + Rust A-S math,
(d) full Rust agent + Rust book: **45/45 hashes identical to the Python
golden in every mode.** No mismatch in any mode.

## Differential / fuzz

- Rust book vs `tests/reference_book.py`: **100,000 ops (5 seeds x 20,000)**,
  fills/STP/cancel/snapshot(5) identical after every op, invariants every
  100 ops. Zero mismatches.
- Rust monitor vs Python monitor: **100,000 ops** (5 streams x 20,000;
  bucket-boundary sizes, window expiry, empty windows, one huge-dt jump per
  stream): `score()`, `flow_sign()`, `vpin()`, `markout` **bitwise identical**
  after every op. (Two parity traps found and fixed en route: Python's
  `len(buckets) >= 3` VPIN gate, and CPython's Neumaier-compensated `sum()`.)
- A-S math: 840-combination finite grid (var x q x gamma x k x max_skew)
  **bitwise identical**. Invalid inputs diverge by design (see safety).

## Panic / overflow audit

Remaining `unwrap/expect/panic!` in `crates/mm_rustext/src/lib.rs`: **none**
(verified by grep). All former sites (level/total lookups in submit/cancel)
now return explicit `PyErr`; unchecked `owner_ids[...] as usize` indexing
replaced with checked lookup. Input validation at the FFI boundary:
order side must be ±1, owner_id in [0, 1_000_000], price/size > 0 (batch
pre-validates all ops before applying any), monitor constructor params
validated, `as_rh` requires finite inputs with gamma>0, k>0. NaN/inf and
gamma=0/k=0 raise `ValueError` (Python `_rh` propagates NaN / raises
ZeroDivisionError there — a deliberate stricter boundary; finite valid
inputs are bitwise identical). Level totals and monitor accumulators use
checked arithmetic; `[profile.release]` sets `overflow-checks = true`,
`panic = "unwind"`. Tests (`tests/test_rust_safety.py`): zero/negative
size, price 0, i64-extreme price/size (single maximal order rests; second
overflows the level total -> raises, book stays consistent), non-finite
float args — all raise Python exceptions, process never aborts. A forced
callback crash (simulated panic) reaches `live_runner`'s kill path:
killed=True, cancel-all attempted, exit code 1.

## Latency (on_timer through RiskGuard, perf_counter_ns)

Machine: AMD Ryzen 7 4800H; Python 3.12.11; rustc 1.96.0. ≥200k ticks per
rep after 5s warm-up, 5 interleaved reps (median [range] across reps).

x1 load, p50/p90/p99/p99.9/max (us):

| mode | p50 | p90 | p99 | p99.9 | max | p99 gc-off |
|---|---|---|---|---|---|---|
| python | 7.6 | 8.1 | 11.8 | 21.4 | 150.8 | 12.2 |
| rust_agent | 6.7 | 7.1 | 9.8 | 21.4 | 159.9 | 10.9 |
| rust_agent_book | 4.3 | 4.7 | 6.3 | 16.6 | 113.9 | 6.6 |

x10 load is nearly identical (p99: 13.4 / 10.5 / 6.2 us; gc-off p99:
11.6 / 9.6 / 6.1). GC on/off makes no material p99 difference here.

## Throughput (120s sim, median of 5 interleaved)

| load | mode | sim-s/wall-s | events/s |
|---|---|---|---|
| x1 | python | 692 [640,696] | 211,347 |
| x1 | rust_agent | 748 [730,761] | 228,571 |
| x1 | rust_agent_book | 985 [943,994] | 301,052 |
| x10 | python | 218 [171,221] | 225,749 |
| x10 | rust_agent | 235 [176,238] | 242,661 |
| x10 | rust_agent_book | 213 [204,223] | 220,569 |

At x10 load the Rust book advantage disappears (trader/event processing
dominates); the Rust agent advantage is small (~+8%).

## Docker gate (mechanical, all conditions required)

Candidate multi-stage Dockerfile (digest-pinned `rust:1.96-slim@sha256:31ee7fc6…`
builder with pinned maturin==1.16.0, `cargo --locked`, soft-fail to pure
Python; final `python:3.12-slim@sha256:5b5fe805…` installs the abi3 wheel).

- Cold build #1: 85.9s build + 30.6s run = **116.5s total**; banner `engine: rust`.
- Cold build #2: 191.6s build (~221s total) — apt/pip stage variance
  (130s vs 49s apt; compile itself 22-27s both times). **Fails ≤150s reliably.**
- Two cold builds: benchmark stdout (banner line excluded) md5 identical
  (`2316d70e…`) both times.
- In-image parity: `pytest tests/test_parity_rust.py` = **3 passed, 0 skipped**.
- Soft-fail sabotage (bad maturin flag): image still builds, banner
  `engine: python`, benchmark stdout md5 identical to the Rust image.
- Cargo.lock sha256: `89bb71147b6f47e779a77b513f5101a25e9a56ba8b11df19bc63e9b1746a10da`.
  `cargo vendor` size: 17MB (>10MB) — not vendored.
- Image size: 133MB (Rust) / 132MB (pure).

**Outcome: gate FAILS on the cold-total condition.** Per the predeclared
rule, the default `Dockerfile` stays pure Python; the Rust build lives in
`Dockerfile.rust` (`make run-rust`, verified: banner `engine: rust`,
benchmark md5 identical).

## What Rust does NOT improve

The trades are bit-identical in every parity mode, so **PnL, fills,
drawdown and every BENCH number are unchanged** — Rust changes wall-clock
only. Decision latency is already ~4-13us at p99 against a 10ms timer and
venue latency orders of magnitude larger; at x10 load the integrated
throughput advantage mostly evaporates (Python-side per-fill fan-out in
`Engine._on_fill`/guard callbacks remains).

## Known limits

- Rust path is exercised against the mock/loopback only; no real exchange
  protocol or live websocket Rust transport exists yet.
- Per-fill fan-out (`Engine._on_fill`, guard/agent callbacks) is still
  Python; there is no Rust engine loop (heap scheduling stays Python).
- The Rust order book is used one submit per FFI call in the sim path
  (the batched API exists but converting fills back to Python objects
  dominates); a tick-batched step API would be needed for more.
- Docker Rust build fetches apt/pip/crates.io at build time (the variance
  that failed the gate); vendoring was rejected at 17MB.
