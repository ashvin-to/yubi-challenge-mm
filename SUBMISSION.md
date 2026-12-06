# Problem 3 – Adversarial Market-Making Agent

**Candidate Name:** Ashvin Singh

**Institution & Roll Identifier:** VIT Bhopal University | 23BAI10442

**GitHub Repository Link:** https://github.com/ashvin-to/yubi-challenge-mm

**Target Commit Hash:** fa1c1b7b1794e3e8379e7bdbe014704c1f51fcd4 (last code commit). The submitted tip is the commit named in the submission message; it differs from this one only by this file.

## 1. Problem Definition

Quote a two-sided market profitably while resisting adverse selection: informed flow, latency snipes, momentum cascades, spoofed depth. The tournament protocol was unavailable, so the agent sits behind an ExchangeAdapter, validated in a seeded simulator, multi-agent arena, and offline mock live server.

## 2. Solution Approach

1. Every 10 ms the agent reads the book and quotes from an Avellaneda–Stoikov (A-S) model.
2. A toxicity score widens the exposed side, shrinks size, or pulls quotes.
3. A RiskGuard vets every order; the strategy cannot bypass it.

Trade-offs: a 5-tick half-spread floor and a 2-tick cap on inventory skew give up fills for protection. Toxicity uses trades and markouts, not book depth, so spoofed depth cannot move it.

## 3. User Interface

None; CLI benchmark tables (make run).

## 4. System Architecture

Reservation price r = mid − clip(q·γσ²τ, ±2 ticks); spread δ = γσ²τ + (2/γ)·ln(1+γ/k); half-spread ≥ 5 ticks; σ² is an EWMA of squared mid changes sampled every 0.5 s. Prices are integer ticks; the book is price-time priority; the event loop is a seeded heap, so a seed reproduces a byte-identical trade log.

Toxicity = max(VPIN-style volume-bucket imbalance, adverse-markout EWMA on our fills); aggressor side is exact from the tape; running aggregates make it O(1) per tick. An optional Rust extension (book, monitor, A-S math) is bit-identical to Python and is not in the default image.

## 5. Invariants & Edge Cases

- `|position|` ≤ max_inventory always; open orders count until cancel-acked, closing the in-flight race. Checked every 10 ms against exchange-side position under a hostile random-quote strategy plus all adversaries.
- Size cap, fat-finger band, placement-rate cap, stale-book rejection (live), drawdown kill → reduce-only quoting.
- Exchange: 100,000-op differential test of the book against a naive reference (zero mismatches), never-crossed fuzz, cash/inventory conservation, per-seed determinism, 45 golden behavior hashes.
- Edge cases: empty/one-sided books, invalid orders, foreign/unknown cancels, duplicate/unknown fills, disconnects, position mismatch.

## 6. Benchmarks

Simulator, 500 µs latency, zero fees, size 2, 200 s × 20 held-out seeds (tuning used other seeds). Mean PnL (ticks×units):

|agent|benign|informed|adversarial|
|---|---|---|---|
|fixed k=2|204|257|−819|
|fixed k=6 (best tuned)|2|3949|4150|
|A-S tight|0|4734|5885|
|A-S tight + toxicity|12|4819|6525|
|A-S tuned|−5|4599|6351|
|A-S tuned + toxicity (ours)|0|4529|5867|

Paired tests: A-S tuned beats fixed k=6 in informed (+650±303) and adversarial (+2202±308, t=7.2); ours beats it in adversarial (+1717±375) but not significantly in informed. Toxicity adds no significant PnL; it lowers max drawdown for tight quotes (informed −285±111). Ours beats fixed k=6 in 7 of 8 stress cells on fresh seeds (tie at jump_sd×2) and 8 of 8 on a second seed set.

Arena (fairness-audited: identical clones earned 2114/917/310 before the fix, equal after): ours ≫ fixed k=6; against plain tuned A-S the difference is not significant with a penny-jumper present and −685 (t=−3.1, post-hoc) without. Four pre-registered arena defenses: none adopted.

Latency (on_timer) p50/p99: 7.6/11.8 µs Python, 4.3/6.3 µs Rust. Throughput ≈ 690 sim-s per wall-s (Python). Simulator PnL is not predictive of live results; real-tape replay was mixed.

## 7. Trade-offs & Scalability

Single instrument, polled timer, zero market-data latency. At 10× load the per-tick Python work (trader fan-out, timer, guard) dominates at ~218 sim-s/wall-s, and the Rust book's advantage disappears (213); remedy: a compiled per-tick core with push-based updates. Cancel-ack accounting makes the guard conservative. The live adapter is tested offline against a mock only; the real protocol is a one-file swap. The Rust build is excluded from the default image after a cold build exceeded the time budget under network variance.

## 8. AI Assistance Audit Log

Tools: Claude (design/prompts) and a coding agent (implementation); every claim was run.

1. A-S variance from 10 ms mid changes was bounce-inflated; fixed by 0.5 s sampling.
2. A 6-seed grid "found" γ=1.0 at +1962; 24 seeds showed noise. The real driver was unbounded inventory skew (~30 ticks/unit); capped at 2.
3. The first momentum ignitor unwound, i.e. mean-reverting flow enriching the maker; rebuilt persistent.
4. The arena favored first-registered agents; a null test caught it, randomized order/phase/latency fixed it, and earlier arena conclusions were redone.
5. Rust diverged from Python on invalid inputs (NaN, γ=0) and used unwrap/unchecked indexing; replaced with checked errors and overflow checks.
6. Early "toxicity beats both baselines" claims failed held-out testing; this document reports what survived.
