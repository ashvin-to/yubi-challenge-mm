"""`make run` entry point: quick end-to-end benchmark (well under 3 minutes)."""
from .agents.toxic_as import TUNED, ToxicAS
from .bench import main as bench_main
from .engine import Engine
from .risk.guard import Limits, RiskGuard
from .traders import InformedTrader, NoiseTrader


def build(seed, agent, limits=None):
    """Simple mixed-flow world used by the invariant tests."""
    e = Engine(seed)
    NoiseTrader(e).start()
    InformedTrader(e).start()
    e.add_agent("mm", RiskGuard(agent, limits or Limits()))
    return e


def pnl(e):
    return e.cash["mm"] + e.pos["mm"] * e.reference()


if __name__ == "__main__":
    bench_main(secs=120, seeds=8)
