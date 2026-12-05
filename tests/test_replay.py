"""Offline replay mechanics on synthetic trades (no network in tests)."""


from mm.agents.fixed_spread import FixedSpread
from mm.replay import ReplayTrade, convert_trades, read_agg_csv, replay
from mm.risk.guard import Limits, RiskGuard
from mm.types import Side

B, S = Side.BUY, Side.SELL


def test_convert_trades_normalizes_to_bp_ticks():
    raw = [{"T": 1000, "p": "43019.18000000", "q": "0.00012000", "m": True},
           {"T": 1001, "p": "43019.19000000", "q": "0.00100000", "m": False}]
    trades = convert_trades(raw)
    # first price -> 10000 ticks (1 tick ~= 1bp); a 1-cent move rounds away
    assert trades[0] == ReplayTrade(0, 10_000, 1, S)
    assert trades[1] == ReplayTrade(1000, 10_000, 1, B)


def test_read_agg_csv_header(tmp_path):
    p = tmp_path / "agg.csv"
    p.write_text(
        "agg_trade_id,price,quantity,first_trade_id,last_trade_id,transact_time,is_buyer_maker\n"
        "1,43019.18000000,0.00100000,10,11,1730000000000,true\n"
        "2,43020.00000000,0.00200000,12,12,1730000001000,false\n")
    rows = read_agg_csv(p)
    assert rows[0]["T"] == "1730000000000" and rows[0]["m"] is True
    assert rows[1]["m"] is False
    trades = convert_trades(rows)
    assert trades[0].taker_side == S and trades[1].taker_side == B
    assert trades[1].ts_us == 1_000_000
    # microsecond timestamps (Binance Vision daily CSVs) pass through unscaled
    us = convert_trades([{"T": 1_796_342_400_061_493, "p": "52853.16", "q": "1.0", "m": False},
                         {"T": 1_796_342_400_062_493, "p": "52853.16", "q": "1.0", "m": False}])
    assert us[1].ts_us == 1000
    assert read_agg_csv(p, start=1, limit=1)[0]["p"] == "43020.00000000"


def test_replay_fills_crossed_quotes_and_marks_to_last():
    trades = [
        ReplayTrade(0, 10_000, 1, B),          # establishes mid, timer places 9998/10002
        ReplayTrade(1_000, 9_990, 5, S),        # crosses bid -> fill 1 @ 9998
        ReplayTrade(2_000, 10_010, 5, B),       # crosses ask -> fill 1 @ 10002
    ]
    agent = RiskGuard(FixedSpread(k=2, size=1, max_pos=10), Limits())
    r = replay(agent, trades)
    assert r["fills"] == 2
    assert r["pos"] == 0
    assert r["pnl_ticks"] == 4  # -9998 + 10002, marked at last=10010 with pos 0
