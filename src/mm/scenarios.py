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


def build_scenario(seed, agent, scenario="adversarial", limits=None, owner="mm"):
    sc = SCENARIOS[scenario]
    e = Engine(seed, jump_rate=sc["jump_rate"])
    NoiseTrader(e, **NOISE).start()
    if sc["informed"]:
        InformedTrader(e, **sc["informed"]).start()
    for name in sc["adversaries"]:
        _ADV[name](e).start()
    e.add_agent(owner, RiskGuard(agent, limits or Limits()))
    return e
