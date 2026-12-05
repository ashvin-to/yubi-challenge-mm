import hashlib
import heapq
import math
import random
from collections import defaultdict

from .orderbook import OrderBook
from .sim_adapter import SimExchange
from .types import AgentFill, Side, Trade


class Engine:
    """Seeded discrete-event simulator. Time in integer microseconds."""

    def __init__(self, seed=0, fv0=10_000.0, fv_sigma=2.0, jump_rate=0.05,
                 jump_sd=15.0, fv_dt_us=10_000):
        self.seed = seed
        self.book = OrderBook()
        self.now = 0
        self._q, self._seq, self._oid = [], 0, 0
        self.fv, self.fv_sigma = fv0, fv_sigma  # sigma: ticks/sqrt(s)
        self.jump_rate, self.jump_sd, self.fv_dt_us = jump_rate, jump_sd, fv_dt_us
        self._rng = self.rng("fv")
        self._jitter_rng = self.rng("timer_jitter")  # only consumed when timer_jitter > 0
        self.agents = {}  # owner -> (agent, latency_us)
        self.pos = defaultdict(int)
        self.cash = defaultdict(int)
        self.fills = []
        self.jump_listeners = []  # callables(delta_ticks), fired at the instant of a jump
        self._h = hashlib.sha256()
        self.schedule(fv_dt_us, self._fv_step)

    # ---- infra
    def rng(self, name):
        return random.Random(f"{self.seed}:{name}")  # str seeds are deterministic

    def next_id(self):
        self._oid += 1
        return self._oid

    def schedule(self, t, fn, *args):
        assert t >= self.now
        heapq.heappush(self._q, (t, self._seq, fn, args))
        self._seq += 1

    def run(self, until_us):
        while self._q and self._q[0][0] <= until_us:
            t, _, fn, args = heapq.heappop(self._q)
            self.now = t
            fn(*args)
        self.now = until_us

    def digest(self):
        return self._h.hexdigest()

    def reference(self):
        bb, ba = self.book.best_bid(), self.book.best_ask()
        return (bb + ba) // 2 if bb is not None and ba is not None else round(self.fv)

    # ---- latent fair value (jump-diffusion)
    def _fv_step(self):
        dt = self.fv_dt_us * 1e-6
        self.fv += self.fv_sigma * math.sqrt(dt) * self._rng.gauss(0, 1)
        jump = 0.0
        if self._rng.random() < self.jump_rate * dt:
            jump = self._rng.gauss(0, self.jump_sd)
            self.fv += jump
        self.fv = max(self.fv, 100.0)
        if jump:
            for fn in self.jump_listeners:
                fn(jump)
        self.schedule(self.now + self.fv_dt_us, self._fv_step)

    # ---- agents
    def add_agent(self, owner, agent, latency_us=500, timer_us=10_000,
                  timer_phase_us=0, timer_jitter=0.0):
        agent.bind(SimExchange(self, owner, latency_us))
        self.agents[owner] = (agent, latency_us)
        self.schedule(timer_us + timer_phase_us, self._timer, owner, timer_us, timer_jitter)

    def _timer(self, owner, period, jitter=0.0):
        self.agents[owner][0].on_timer()
        if jitter:
            delay = max(1, int(period * (1 + self._jitter_rng.uniform(-jitter, jitter))))
        else:
            delay = period
        self.schedule(self.now + delay, self._timer, owner, period, jitter)

    def _tell(self, owner, method, payload):
        ag, lat = self.agents[owner]
        self.schedule(self.now + lat, getattr(ag, method), payload)

    # ---- exchange actions
    def submit(self, o):
        fills, stp = self.book.submit(o, self.now)
        for f in fills:
            self._on_fill(f)
        for oid in stp:
            if o.owner in self.agents:
                self._tell(o.owner, "on_cancel", oid)

    def cancel(self, oid, owner):
        ro = self.book.index.get(oid)
        if ro is not None and ro.owner == owner:
            self.book.cancel(oid)
        if owner in self.agents:  # ack = "order is no longer live"
            self._tell(owner, "on_cancel", oid)

    def _on_fill(self, f):
        tk = f.taker_side
        for owner, side in ((f.taker_owner, tk), (f.maker_owner, Side(-tk))):
            self.pos[owner] += side * f.size
            self.cash[owner] -= side * f.price * f.size
        self.fills.append(f)
        self._h.update(
            f"{f.ts},{f.price},{f.size},{int(tk)},{f.taker_owner},{f.maker_owner}\n".encode()
        )
        tape = Trade(f.ts, f.price, f.size, tk)
        for owner in self.agents:
            self._tell(owner, "on_trade", tape)
        for owner, side, oid in (
            (f.taker_owner, tk, f.taker_order_id),
            (f.maker_owner, Side(-tk), f.maker_order_id),
        ):
            if owner in self.agents:
                self._tell(owner, "on_fill", AgentFill(f.ts, oid, Side(side), f.price, f.size))
