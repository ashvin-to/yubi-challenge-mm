import json
from dataclasses import replace

import pytest

from mm.exchange.protocol import (
    BookEvent,
    CancelAck,
    CancelEvent,
    FillEvent,
    NewOrderEvent,
    OrderAck,
    OrderReject,
    PositionEvent,
    ProtocolError,
    ProtocolSpec,
    TradeEvent,
    decode,
    encode_ack,
    encode_book,
    encode_cancel,
    encode_cancel_ack,
    encode_fill,
    encode_new_order,
    encode_position,
    encode_reject,
    encode_trade,
)
from mm.types import Side

B, S = Side.BUY, Side.SELL


def test_default_spec_fields():
    s = ProtocolSpec()
    assert (s.msg_new_order, s.msg_cancel, s.msg_ack, s.msg_reject, s.msg_fill,
            s.msg_trade, s.msg_book, s.msg_cancel_ack, s.msg_position) == (
        "new_order", "cancel", "ack", "reject", "fill", "trade", "book",
        "cancel_ack", "position")
    assert (s.f_type, s.f_client_order_id, s.f_exchange_order_id, s.f_fill_id,
            s.f_trade_id, s.f_side, s.f_price, s.f_size, s.f_reason, s.f_bids,
            s.f_asks, s.f_position, s.f_ts) == (
        "type", "client_order_id", "exchange_order_id", "fill_id", "trade_id",
        "side", "price", "size", "reason", "bids", "asks", "position", "ts")
    assert s.tick_size == 1 and s.time_unit == "us"
    assert (s.side_buy, s.side_sell) == ("buy", "sell")


def test_round_trip_every_message_type():
    s = ProtocolSpec()
    cases = [
        (encode_new_order(s, 7, B, 10001, 2), NewOrderEvent(7, B, 10001, 2)),
        (encode_cancel(s, 7, 900), CancelEvent(7, 900)),
        (encode_cancel(s, 7), CancelEvent(7, None)),
        (encode_ack(s, 7, 900), OrderAck(7, 900)),
        (encode_reject(s, 7, "too_big", 900), OrderReject(7, "too_big", 900)),
        (encode_reject(s, 7, "too_big"), OrderReject(7, "too_big", None)),
        (encode_fill(s, 42, 7, 900, S, 10002, 3, ts=123),
         FillEvent(42, 7, 900, S, 10002, 3, 123)),
        (encode_fill(s, None, 7, None, B, 10002, 3),
         FillEvent(None, 7, None, B, 10002, 3, None)),
        (encode_trade(s, B, 10003, 4, trade_id=9, ts=5), TradeEvent(9, B, 10003, 4, 5)),
        (encode_book(s, ((10001, 3), (10000, 5)), ((10002, 4),), ts=7),
         BookEvent(((10001, 3), (10000, 5)), ((10002, 4),), 7)),
        (encode_book(s, (), ()), BookEvent((), (), None)),
        (encode_cancel_ack(s, 7, 900), CancelAck(7, 900)),
        (encode_position(s, -12, ts=3), PositionEvent(-12, 3)),
    ]
    for line, expected in cases:
        assert decode(s, line) == expected, line


def test_tick_conversion_exact_multiple_only():
    s = replace(ProtocolSpec(), tick_size=10)
    line = encode_new_order(s, 1, B, 1001, 1)
    assert json.loads(line)["price"] == 10010
    assert decode(s, line).price == 1001
    book_line = encode_book(s, ((999, 1),), ((1001, 1),))
    assert decode(s, book_line) == BookEvent(((999, 1),), ((1001, 1),), None)
    # off-tick wire prices raise, in every price-bearing message
    for payload in (
        {"type": "new_order", "client_order_id": 1, "side": "buy", "price": 10005, "size": 1},
        {"type": "fill", "client_order_id": 1, "side": "buy", "price": 9999, "size": 1},
        {"type": "trade", "side": "sell", "price": 1, "size": 1},
        {"type": "book", "bids": [[10005, 1]], "asks": []},
    ):
        with pytest.raises(ProtocolError):
            decode(s, json.dumps(payload))


def test_malformed_inputs_raise_protocol_error():
    s = ProtocolSpec()
    bad_lines = [
        "",
        "not json",
        "[1,2,3]",
        '"just a string"',
        "{}",
        '{"type": 3}',
        '{"type": "nope"}',
        '{"type": "new_order", "client_order_id": 1, "side": "buy", "size": 1}',  # no price
        '{"type": "new_order", "client_order_id": 1, "side": "hold", "price": 10, "size": 1}',
        '{"type": "new_order", "client_order_id": 1, "side": "buy", "price": 10.5, "size": 1}',
        '{"type": "new_order", "client_order_id": 1, "side": "buy", "price": true, "size": 1}',
        '{"type": "new_order", "client_order_id": 1, "side": "buy", "price": 10, "size": 0}',
        '{"type": "new_order", "client_order_id": 1, "side": "buy", "price": -10, "size": 1}',
        '{"type": "fill", "client_order_id": 1, "side": "buy", "price": 10, "size": -1}',
        '{"type": "ack", "client_order_id": 1}',  # no exchange_order_id
        '{"type": "book", "bids": [[10]], "asks": []}',
        '{"type": "book", "bids": "x", "asks": []}',
        '{"type": "position", "position": 1.5}',
        '{"type": "reject", "client_order_id": 1, "reason": 3}',
    ]
    for line in bad_lines:
        with pytest.raises(ProtocolError):
            decode(s, line)


def test_encode_rejects_bad_internal_values():
    s = ProtocolSpec()
    with pytest.raises(ProtocolError):
        encode_new_order(s, 1, B, 0, 1)
    with pytest.raises(ProtocolError):
        encode_new_order(s, 1, B, 100, 0)
    with pytest.raises(ProtocolError):
        encode_fill(s, 1, 1, 1, "buy", 100, 1)
    with pytest.raises(ProtocolError):
        encode_book(s, ((0, 1),), ())
    with pytest.raises(ValueError):
        replace(s, tick_size=0)
