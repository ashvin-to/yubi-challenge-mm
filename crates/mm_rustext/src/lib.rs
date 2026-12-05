//! Rust hot-path cores for the market-making simulator (PyO3 extension).
//!
//! Drop-in accelerators with semantics mirroring the Python originals:
//! `ToxicityMonitor` (agents/toxicity.py), `OrderBook` (orderbook.py), and
//! `as_rh` (ASAgent._rh in agents/avellaneda_stoikov.py). Python adapters
//! live in src/mm/rust_adapters.py; differential tests in tests/test_rust_*.py
//! verify parity against the Python implementations.

use pyo3::prelude::*;
use std::collections::{BTreeMap, HashMap, VecDeque};

// ---------------------------------------------------------------- toxicity

#[pyclass]
struct ToxicityMonitor {
    bucket_vol: i64,
    n_buckets: usize,
    v0: f64,
    v1: f64,
    horizon_us: i64,
    mo_alpha: f64,
    mo_scale: f64,
    mo_decay_s: f64,
    flow_window_us: i64,
    buckets: VecDeque<f64>,
    bv: i64,
    bb: i64,
    bs: i64,
    markout: f64,
    pending: VecDeque<(i64, i64, i64)>, // (due_ts, side, price)
    trades: VecDeque<(i64, i64)>,       // (ts, signed_size)
    signed_vol: i64,
    last_t: Option<i64>,
}

fn clip(x: f64, lo: f64, hi: f64) -> f64 {
    x.max(lo).min(hi)
}

#[pymethods]
impl ToxicityMonitor {
    #[new]
    #[pyo3(signature = (
        bucket_vol=20, n_buckets=8, v0=0.45, v1=0.9, horizon_us=300_000,
        mo_alpha=0.3, mo_scale=1.5, mo_decay_s=2.0, flow_window_us=500_000
    ))]
    fn new(
        bucket_vol: i64,
        n_buckets: usize,
        v0: f64,
        v1: f64,
        horizon_us: i64,
        mo_alpha: f64,
        mo_scale: f64,
        mo_decay_s: f64,
        flow_window_us: i64,
    ) -> Self {
        ToxicityMonitor {
            bucket_vol,
            n_buckets,
            v0,
            v1,
            horizon_us,
            mo_alpha,
            mo_scale,
            mo_decay_s,
            flow_window_us,
            buckets: VecDeque::new(),
            bv: 0,
            bb: 0,
            bs: 0,
            markout: 0.0,
            pending: VecDeque::new(),
            trades: VecDeque::new(),
            signed_vol: 0,
            last_t: None,
        }
    }

    fn on_trade(&mut self, ts: i64, size: i64, taker_side: i64) {
        let mut rem = size;
        while rem > 0 {
            let take = rem.min(self.bucket_vol - self.bv);
            if taker_side == 1 {
                self.bb += take;
            } else {
                self.bs += take;
            }
            self.bv += take;
            rem -= take;
            if self.bv >= self.bucket_vol {
                self.buckets.push_back((self.bb - self.bs).abs() as f64 / self.bucket_vol as f64);
                while self.buckets.len() > self.n_buckets {
                    self.buckets.pop_front();
                }
                self.bv = 0;
                self.bb = 0;
                self.bs = 0;
            }
        }
        let signed = size * taker_side;
        self.trades.push_back((ts, signed));
        self.signed_vol += signed;
    }

    fn on_fill(&mut self, ts: i64, side: i64, price: i64) {
        self.pending.push_back((ts + self.horizon_us, side, price));
    }

    fn update(&mut self, now: i64, mid: f64) {
        if let Some(last) = self.last_t {
            self.markout *= (-((now - last) as f64) * 1e-6 / self.mo_decay_s).exp();
        }
        self.last_t = Some(now);
        while let Some(&(due, side, px)) = self.pending.front() {
            if due > now {
                break;
            }
            self.pending.pop_front();
            self.markout = (1.0 - self.mo_alpha) * self.markout
                + self.mo_alpha * (side as f64) * (mid - px as f64);
        }
        while let Some(&(ts, signed)) = self.trades.front() {
            if ts >= now - self.flow_window_us {
                break;
            }
            self.trades.pop_front();
            self.signed_vol -= signed;
        }
    }

    fn vpin(&self) -> f64 {
        // mirrors Python: VPIN is 0 until at least 3 buckets have formed
        if self.buckets.len() < 3 {
            0.0
        } else {
            // Neumaier compensated summation mirroring CPython 3.12 builtins.sum
            // (plain sequential or Iterator::sum can differ by 1 ulp)
            let mut s = 0.0f64;
            let mut c = 0.0f64;
            for b in self.buckets.iter() {
                let t = s + b;
                if s.abs() >= b.abs() {
                    c += (s - t) + b;
                } else {
                    c += (b - t) + s;
                }
                s = t;
            }
            (s + c) / self.buckets.len() as f64
        }
    }

    fn flow_sign(&self) -> i64 {
        (self.signed_vol > 0) as i64 - (self.signed_vol < 0) as i64
    }

    fn score(&self) -> f64 {
        let v = clip((self.vpin() - self.v0) / (self.v1 - self.v0), 0.0, 1.0);
        let m = clip(-self.markout / self.mo_scale, 0.0, 1.0);
        v.max(m)
    }

    #[getter]
    fn markout(&self) -> f64 {
        self.markout
    }

    #[getter]
    fn signed_vol(&self) -> i64 {
        self.signed_vol
    }
}

// ---------------------------------------------------------------- AS math

/// Mirrors ASAgent._rh exactly (same op order); returns (reservation, half_spread).
#[pyfunction]
fn as_rh(
    mid: f64,
    q: i64,
    var: f64,
    gamma: f64,
    k: f64,
    tau: f64,
    min_half: f64,
    max_skew: Option<f64>,
) -> (f64, f64) {
    let v = var.max(0.01);
    let mut skew = q as f64 * gamma * v * tau;
    if let Some(ms) = max_skew {
        skew = (-ms).max(ms.min(skew));
    }
    let r = mid - skew;
    let delta = gamma * v * tau + (2.0 / gamma) * (1.0 + gamma / k).ln();
    (r, (delta / 2.0).max(min_half))
}

// ---------------------------------------------------------------- order book

struct OrderRec {
    id: i64,
    owner_id: i64,
    size: i64,
}

/// (ts, price, size, taker_side, taker_owner_id, maker_owner_id, taker_oid, maker_oid)
type FillIds = (i64, i64, i64, i64, i64, i64, i64, i64);

#[pyclass]
struct OrderBook {
    buy_levels: BTreeMap<i64, VecDeque<OrderRec>>,
    sell_levels: BTreeMap<i64, VecDeque<OrderRec>>,
    buy_totals: BTreeMap<i64, i64>,
    sell_totals: BTreeMap<i64, i64>,
    index: HashMap<i64, (i64, i64)>, // order id -> (side, price)
    owner_ids: Vec<String>,          // interned owner strings, indexed by id
    owner_map: HashMap<String, i64>,
}

impl OrderBook {
    fn levels(&mut self, side: i64) -> &mut BTreeMap<i64, VecDeque<OrderRec>> {
        if side == 1 { &mut self.buy_levels } else { &mut self.sell_levels }
    }
    fn totals(&mut self, side: i64) -> &mut BTreeMap<i64, i64> {
        if side == 1 { &mut self.buy_totals } else { &mut self.sell_totals }
    }

    fn trim_side(levels: &mut BTreeMap<i64, VecDeque<OrderRec>>, totals: &mut BTreeMap<i64, i64>, price: i64) {
        if let Some(q) = levels.get(&price) {
            if q.is_empty() {
                levels.remove(&price);
                totals.remove(&price);
            }
        }
    }

    fn intern(&mut self, owner: String) -> i64 {
        if let Some(&id) = self.owner_map.get(&owner) {
            return id;
        }
        let id = self.owner_ids.len() as i64;
        self.owner_map.insert(owner.clone(), id);
        self.owner_ids.push(owner);
        id
    }

    fn note_owner_id(&mut self, owner_id: i64) {
        while (self.owner_ids.len() as i64) <= owner_id {
            self.owner_ids.push(String::new());
        }
    }

    fn submit_core(
        &mut self,
        order_id: i64,
        owner_id: i64,
        side: i64,
        price: i64,
        size_in: i64,
        tif_gtc: bool,
        ts: i64,
    ) -> (Vec<FillIds>, Vec<i64>) {
        let mut size = size_in;
        let mut fills = Vec::new();
        let mut stp = Vec::new();
        let opp = -side;
        while size > 0 {
            let bp_opt = if opp == 1 {
                self.buy_levels.keys().next_back().copied()
            } else {
                self.sell_levels.keys().next().copied()
            };
            let bp = match bp_opt {
                None => break,
                Some(bp) => {
                    if (side == 1 && price < bp) || (side == -1 && price > bp) {
                        break;
                    }
                    bp
                }
            };
            let (maker_id, maker_owner, maker_size) = {
                let levels = self.levels(opp);
                let q = levels.get_mut(&bp).expect("best level exists");
                let m = q.front().expect("level non-empty");
                (m.id, m.owner_id, m.size)
            };
            if maker_owner == owner_id {
                *self.totals(opp).get_mut(&bp).unwrap() -= maker_size;
                self.levels(opp).get_mut(&bp).unwrap().pop_front();
                self.index.remove(&maker_id);
                if opp == 1 {
                    Self::trim_side(&mut self.buy_levels, &mut self.buy_totals, bp);
                } else {
                    Self::trim_side(&mut self.sell_levels, &mut self.sell_totals, bp);
                }
                stp.push(maker_id);
                continue;
            }
            let n = size.min(maker_size);
            fills.push((ts, bp, n, side, owner_id, maker_owner, order_id, maker_id));
            size -= n;
            *self.totals(opp).get_mut(&bp).unwrap() -= n;
            {
                let levels = self.levels(opp);
                let q = levels.get_mut(&bp).unwrap();
                q.front_mut().unwrap().size -= n;
                if q.front().unwrap().size == 0 {
                    q.pop_front();
                }
            }
            if maker_size - n == 0 {
                self.index.remove(&maker_id);
                if opp == 1 {
                    Self::trim_side(&mut self.buy_levels, &mut self.buy_totals, bp);
                } else {
                    Self::trim_side(&mut self.sell_levels, &mut self.sell_totals, bp);
                }
            }
        }
        if size > 0 && tif_gtc {
            self.levels(side).entry(price).or_default().push_back(OrderRec {
                id: order_id,
                owner_id,
                size,
            });
            *self.totals(side).entry(price).or_insert(0) += size;
            self.index.insert(order_id, (side, price));
        }
        (fills, stp)
    }
}

#[pymethods]
impl OrderBook {
    #[new]
    fn new() -> Self {
        OrderBook {
            buy_levels: BTreeMap::new(),
            sell_levels: BTreeMap::new(),
            buy_totals: BTreeMap::new(),
            sell_totals: BTreeMap::new(),
            index: HashMap::new(),
            owner_ids: Vec::new(),
            owner_map: HashMap::new(),
        }
    }

    /// String-owner API (kept for direct use); fills carry owner strings.
    fn submit(
        &mut self,
        order_id: i64,
        owner: String,
        side: i64,
        price: i64,
        size: i64,
        tif_gtc: bool,
        ts: i64,
    ) -> PyResult<(Vec<(i64, i64, i64, i64, String, String, i64, i64)>, Vec<i64>)> {
        if size <= 0 || price <= 0 {
            return Err(pyo3::exceptions::PyValueError::new_err("bad order"));
        }
        let owner_id = self.intern(owner);
        let (fills, stp) = self.submit_core(order_id, owner_id, side, price, size, tif_gtc, ts);
        let fills = fills
            .into_iter()
            .map(|(t, p, s, tside, towner, mowner, toid, moid)| {
                (
                    t,
                    p,
                    s,
                    tside,
                    self.owner_ids[towner as usize].clone(),
                    self.owner_ids[mowner as usize].clone(),
                    toid,
                    moid,
                )
            })
            .collect();
        Ok((fills, stp))
    }

    /// Owner-id API: fills as one flat Vec<i64> (8 per fill), no string copies.
    fn submit2(
        &mut self,
        order_id: i64,
        owner_id: i64,
        side: i64,
        price: i64,
        size: i64,
        tif_gtc: bool,
        ts: i64,
    ) -> PyResult<(Vec<i64>, Vec<i64>)> {
        if size <= 0 || price <= 0 {
            return Err(pyo3::exceptions::PyValueError::new_err("bad order"));
        }
        self.note_owner_id(owner_id);
        let (fills, stp) = self.submit_core(order_id, owner_id, side, price, size, tif_gtc, ts);
        let mut flat = Vec::with_capacity(fills.len() * 8);
        for f in fills {
            flat.extend_from_slice(&[f.0, f.1, f.2, f.3, f.4, f.5, f.6, f.7]);
        }
        Ok((flat, stp))
    }

    /// Batched submit2: ops are (order_id, owner_id, side, price, size, tif_gtc, ts).
    /// Returns (flat_fills, fill_counts, flat_stp, stp_counts) with per-op counts.
    fn submit_batch(
        &mut self,
        ops: Vec<(i64, i64, i64, i64, i64, bool, i64)>,
    ) -> PyResult<(Vec<i64>, Vec<i64>, Vec<i64>, Vec<i64>)> {
        let mut flat_fills = Vec::new();
        let mut fill_counts = Vec::with_capacity(ops.len());
        let mut flat_stp = Vec::new();
        let mut stp_counts = Vec::with_capacity(ops.len());
        for (order_id, owner_id, side, price, size, tif_gtc, ts) in ops {
            if size <= 0 || price <= 0 {
                return Err(pyo3::exceptions::PyValueError::new_err("bad order"));
            }
            self.note_owner_id(owner_id);
            let (fills, stp) = self.submit_core(order_id, owner_id, side, price, size, tif_gtc, ts);
            fill_counts.push(fills.len() as i64);
            for f in fills {
                flat_fills.extend_from_slice(&[f.0, f.1, f.2, f.3, f.4, f.5, f.6, f.7]);
            }
            stp_counts.push(stp.len() as i64);
            flat_stp.extend(stp);
        }
        Ok((flat_fills, fill_counts, flat_stp, stp_counts))
    }

    fn cancel(&mut self, oid: i64) -> bool {
        let (side, price) = match self.index.remove(&oid) {
            Some(v) => v,
            None => return false,
        };
        let mut removed_size = 0;
        {
            let levels = self.levels(side);
            if let Some(q) = levels.get_mut(&price) {
                if let Some(pos) = q.iter().position(|o| o.id == oid) {
                    removed_size = q.remove(pos).unwrap().size;
                }
            }
        }
        if removed_size > 0 {
            *self.totals(side).get_mut(&price).unwrap() -= removed_size;
        }
        if side == 1 {
            Self::trim_side(&mut self.buy_levels, &mut self.buy_totals, price);
        } else {
            Self::trim_side(&mut self.sell_levels, &mut self.sell_totals, price);
        }
        true
    }

    #[pyo3(signature = (depth=5))]
    fn snapshot(&self, depth: usize) -> (Vec<(i64, i64)>, Vec<(i64, i64)>) {
        let bids = self.buy_totals.iter().rev().take(depth).map(|(&p, &s)| (p, s)).collect();
        let asks = self.sell_totals.iter().take(depth).map(|(&p, &s)| (p, s)).collect();
        (bids, asks)
    }

    fn best_bid(&self) -> Option<i64> {
        self.buy_levels.keys().next_back().copied()
    }

    fn best_ask(&self) -> Option<i64> {
        self.sell_levels.keys().next().copied()
    }

    fn totals_match(&self) -> bool {
        for (levels, totals) in [
            (&self.buy_levels, &self.buy_totals),
            (&self.sell_levels, &self.sell_totals),
        ] {
            if levels.len() != totals.len() {
                return false;
            }
            for (p, q) in levels.iter() {
                if q.is_empty() {
                    return false;
                }
                let sum: i64 = q.iter().map(|o| o.size).sum();
                if totals.get(p) != Some(&sum) {
                    return false;
                }
            }
        }
        true
    }

    /// Single resting-order lookup: (owner_id, side, price, size) if present.
    fn index_get(&self, oid: i64) -> Option<(i64, i64, i64, i64)> {
        let &(side, price) = self.index.get(&oid)?;
        let levels = if side == 1 { &self.buy_levels } else { &self.sell_levels };
        let q = levels.get(&price)?;
        let o = q.iter().find(|o| o.id == oid)?;
        Some((o.owner_id, side, price, o.size))
    }

    /// (order_id, owner_id, side, price, size) per resting order.
    fn index_snapshot(&self) -> Vec<(i64, i64, i64, i64, i64)> {
        let mut out = Vec::new();
        for (&id, &(side, price)) in self.index.iter() {
            let levels = if side == 1 { &self.buy_levels } else { &self.sell_levels };
            if let Some(q) = levels.get(&price) {
                if let Some(o) = q.iter().find(|o| o.id == id) {
                    out.push((o.id, o.owner_id, side, price, o.size));
                }
            }
        }
        out
    }
}

#[pymodule]
fn mm_rustext(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<ToxicityMonitor>()?;
    m.add_class::<OrderBook>()?;
    m.add_function(wrap_pyfunction!(as_rh, m)?)?;
    Ok(())
}
