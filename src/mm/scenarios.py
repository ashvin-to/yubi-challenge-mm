from .engine import Engine
from .risk.guard import Limits, RiskGuard
from .traders import InformedTrader, MomentumIgnitor, NoiseTrader, QuoteSniper, Spoofer

NOISE = dict(rate_hz=20, mkt_prob=0.2, max_off=6)
INFORMED = dict(rate_hz=20, thr=1, size=5)

SCENARIOS = {
    "benign": dict(jump_rate=0.05, informed=None, adversaries=()),
    "informed": dict(jump_rate=0.2, informed=INFORMED, adversaries=()),
    "adversarial": dict(jump_rate=0.2, informed=INFORMED,
                        adversaries=("sniper", "ignitor", "spoofer")),
    "spoof_only": dict(jump_rate=0.05, informed=None, adversaries=("spoofer",)),
}
_ADV = {"sniper": QuoteSniper, "ignitor": MomentumIgnitor, "spoofer": Spoofer}


def build_scenario(seed, agent, scenario="adversarial", limits=None, owner="mm",
                   noise_rate_scale=1.0, informed_rate_scale=1.0,
                   latency_us=500, timer_us=10_000, jump_sd=None, sniper_size_scale=1.0,
                   timer_jitter=0.0):
    if noise_rate_scale <= 0 or informed_rate_scale <= 0 or sniper_size_scale <= 0:
        raise ValueError("rate/size scales must be positive")
    sc = SCENARIOS[scenario]
    e = Engine(seed, jump_rate=sc["jump_rate"],
               **({} if jump_sd is None else {"jump_sd": jump_sd}))
    NoiseTrader(e, **dict(NOISE, rate_hz=NOISE["rate_hz"] * noise_rate_scale)).start()
    if sc["informed"]:
        InformedTrader(e, **dict(sc["informed"],
                                   rate_hz=sc["informed"]["rate_hz"] * informed_rate_scale)).start()
    for name in sc["adversaries"]:
        if name == "sniper":  # QuoteSniper default size is 8 (traders.py)
            QuoteSniper(e, size=round(8 * sniper_size_scale)).start()
        else:
            _ADV[name](e).start()
    e.add_agent(owner, RiskGuard(agent, limits or Limits()),
                latency_us=latency_us, timer_us=timer_us, timer_jitter=timer_jitter)
    return e
