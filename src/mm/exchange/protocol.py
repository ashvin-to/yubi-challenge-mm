"""When the real spec arrives, edit only this file."""

import json
from dataclasses import dataclass

from ..types import Side


class ProtocolError(ValueError):
    """Unknown or malformed wire message. Raised by the codec; callers must not crash on it."""


@dataclass(frozen=True)
class ProtocolSpec:
    """Every wire-format string plus tick/time configuration, as plain values.

    Generic default: JSON-lines objects discriminated by the ``type`` field.
    Prices on the wire are ``internal_ticks * tick_size`` (integers); decoding
    requires an exact multiple of ``tick_size`` -- no float rounding anywhere.
    ``fill``/``new_order`` sides are the side of the order being filled/placed.
    """

    tick_size: int = 1
    time_unit: str = "us"  # wire timestamps are in microseconds ("us")
    # message types
    msg_new_order: str = "new_order"
    msg_cancel: str = "cancel"
    msg_ack: str = "ack"
    msg_reject: str = "reject"
    msg_fill: str = "fill"
    msg_trade: str = "trade"
    msg_book: str = "book"
    msg_cancel_ack: str = "cancel_ack"
    msg_position: str = "position"
    # field names
    f_type: str = "type"
    f_client_order_id: str = "client_order_id"
    f_exchange_order_id: str = "exchange_order_id"
    f_fill_id: str = "fill_id"
    f_trade_id: str = "trade_id"
    f_side: str = "side"
    f_price: str = "price"
    f_size: str = "size"
    f_reason: str = "reason"
    f_bids: str = "bids"
    f_asks: str = "asks"
    f_position: str = "position"
    f_ts: str = "ts"
    # side representations
    side_buy: str = "buy"
    side_sell: str = "sell"

    def __post_init__(self):
        if isinstance(self.tick_size, bool) or not isinstance(self.tick_size, int) or self.tick_size <= 0:
            raise ValueError(f"tick_size must be a positive int, got {self.tick_size!r}")


# ---- typed events (prices already converted to integer ticks) ----

@dataclass(frozen=True)
class NewOrderEvent:
    client_order_id: int | str
    side: Side
    price: int
    size: int


@dataclass(frozen=True)
class CancelEvent:
    client_order_id: int | str
    exchange_order_id: int | str | None = None


@dataclass(frozen=True)
class OrderAck:
    client_order_id: int | str
    exchange_order_id: int | str


@dataclass(frozen=True)
class OrderReject:
    client_order_id: int | str
    reason: str
    exchange_order_id: int | str | None = None


@dataclass(frozen=True)
class FillEvent:
    fill_id: int | str | None
    client_order_id: int | str
    exchange_order_id: int | str | None
    side: Side  # side of the (client) order that was filled
    price: int
    size: int
    ts: int | None = None


@dataclass(frozen=True)
class TradeEvent:
    trade_id: int | str | None
    side: Side  # taker side
    price: int
    size: int
    ts: int | None = None


@dataclass(frozen=True)
class BookEvent:
    bids: tuple  # ((price_ticks, size), ...) as sent (best-first expected)
    asks: tuple
    ts: int | None = None


@dataclass(frozen=True)
class CancelAck:
    client_order_id: int | str
    exchange_order_id: int | str | None = None


@dataclass(frozen=True)
class PositionEvent:
    position: int
    ts: int | None = None


# ---- validation / conversion helpers ----

def _fail(msg):
    raise ProtocolError(msg)


def _check_id(value, name):
    if value is None or isinstance(value, bool) or not isinstance(value, (int, str)):
        _fail(f"{name} must be int or str, got {value!r}")
    return value


def _to_wire_price(spec, price_ticks):
    if isinstance(price_ticks, bool) or not isinstance(price_ticks, int) or price_ticks <= 0:
        _fail(f"price must be a positive int of ticks, got {price_ticks!r}")
    return price_ticks * spec.tick_size


def _from_wire_price(spec, value):
    if isinstance(value, bool) or not isinstance(value, int):
        _fail(f"wire price must be an int, got {value!r}")
    if value % spec.tick_size != 0:
        _fail(f"wire price {value} is not an exact multiple of tick_size {spec.tick_size}")
    ticks = value // spec.tick_size
    if ticks <= 0:
        _fail(f"wire price {value} converts to non-positive ticks {ticks}")
    return ticks


def _to_wire_side(spec, side):
    if side == Side.BUY:
        return spec.side_buy
    if side == Side.SELL:
        return spec.side_sell
    _fail(f"unknown side {side!r}")


def _from_wire_side(spec, value):
    if value == spec.side_buy:
        return Side.BUY
    if value == spec.side_sell:
        return Side.SELL
    _fail(f"unknown side {value!r}")


def _check_size(value):
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        _fail(f"size must be a positive int, got {value!r}")
    return value


def _check_ts(value):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        _fail(f"timestamp must be a non-negative int, got {value!r}")
    return value


def _field(obj, name, required=True, default=None):
    if name not in obj:
        if required:
            _fail(f"missing field {name!r}")
        return default
    return obj[name]


def _int_field(obj, name, required=True, default=None):
    value = _field(obj, name, required, default)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        _fail(f"field {name!r} must be an int, got {value!r}")
    return value


def _id_field(obj, name, required=True, default=None):
    value = _field(obj, name, required, default)
    if value is None:
        return None
    return _check_id(value, name)


def _levels(spec, value, name):
    if not isinstance(value, list):
        _fail(f"field {name!r} must be a list of [price, size] pairs")
    out = []
    for lvl in value:
        if not isinstance(lvl, (list, tuple)) or len(lvl) != 2:
            _fail(f"book level in {name!r} must be a [price, size] pair, got {lvl!r}")
        out.append((_from_wire_price(spec, lvl[0]), _check_size(lvl[1])))
    return tuple(out)


# ---- encoders: internal ticks -> one JSON line ----

def _dump(obj):
    return json.dumps(obj, separators=(",", ":"))


def encode_new_order(spec, client_order_id, side, price, size):
    return _dump({
        spec.f_type: spec.msg_new_order,
        spec.f_client_order_id: _check_id(client_order_id, "client_order_id"),
        spec.f_side: _to_wire_side(spec, side),
        spec.f_price: _to_wire_price(spec, price),
        spec.f_size: _check_size(size),
    })


def encode_cancel(spec, client_order_id, exchange_order_id=None):
    obj = {
        spec.f_type: spec.msg_cancel,
        spec.f_client_order_id: _check_id(client_order_id, "client_order_id"),
    }
    if exchange_order_id is not None:
        obj[spec.f_exchange_order_id] = _check_id(exchange_order_id, "exchange_order_id")
    return _dump(obj)


def encode_ack(spec, client_order_id, exchange_order_id):
    return _dump({
        spec.f_type: spec.msg_ack,
        spec.f_client_order_id: _check_id(client_order_id, "client_order_id"),
        spec.f_exchange_order_id: _check_id(exchange_order_id, "exchange_order_id"),
    })


def encode_reject(spec, client_order_id, reason, exchange_order_id=None):
    if not isinstance(reason, str):
        _fail(f"reason must be a str, got {reason!r}")
    obj = {
        spec.f_type: spec.msg_reject,
        spec.f_client_order_id: _check_id(client_order_id, "client_order_id"),
        spec.f_reason: reason,
    }
    if exchange_order_id is not None:
        obj[spec.f_exchange_order_id] = _check_id(exchange_order_id, "exchange_order_id")
    return _dump(obj)


def encode_fill(spec, fill_id, client_order_id, exchange_order_id, side, price, size, ts=None):
    obj = {}
    obj[spec.f_type] = spec.msg_fill
    if fill_id is not None:
        obj[spec.f_fill_id] = _check_id(fill_id, "fill_id")
    obj[spec.f_client_order_id] = _check_id(client_order_id, "client_order_id")
    if exchange_order_id is not None:
        obj[spec.f_exchange_order_id] = _check_id(exchange_order_id, "exchange_order_id")
    obj[spec.f_side] = _to_wire_side(spec, side)
    obj[spec.f_price] = _to_wire_price(spec, price)
    obj[spec.f_size] = _check_size(size)
    if ts is not None:
        obj[spec.f_ts] = _check_ts(ts)
    return _dump(obj)


def encode_trade(spec, side, price, size, trade_id=None, ts=None):
    obj = {spec.f_type: spec.msg_trade}
    if trade_id is not None:
        obj[spec.f_trade_id] = _check_id(trade_id, "trade_id")
    obj[spec.f_side] = _to_wire_side(spec, side)
    obj[spec.f_price] = _to_wire_price(spec, price)
    obj[spec.f_size] = _check_size(size)
    if ts is not None:
        obj[spec.f_ts] = _check_ts(ts)
    return _dump(obj)


def encode_book(spec, bids, asks, ts=None):
    def conv(levels):
        out = []
        for price, size in levels:
            out.append([_to_wire_price(spec, price), _check_size(size)])
        return out

    obj = {
        spec.f_type: spec.msg_book,
        spec.f_bids: conv(bids),
        spec.f_asks: conv(asks),
    }
    if ts is not None:
        obj[spec.f_ts] = _check_ts(ts)
    return _dump(obj)


def encode_cancel_ack(spec, client_order_id, exchange_order_id=None):
    obj = {
        spec.f_type: spec.msg_cancel_ack,
        spec.f_client_order_id: _check_id(client_order_id, "client_order_id"),
    }
    if exchange_order_id is not None:
        obj[spec.f_exchange_order_id] = _check_id(exchange_order_id, "exchange_order_id")
    return _dump(obj)


def encode_position(spec, position, ts=None):
    if isinstance(position, bool) or not isinstance(position, int):
        _fail(f"position must be an int, got {position!r}")
    obj = {spec.f_type: spec.msg_position, spec.f_position: position}
    if ts is not None:
        obj[spec.f_ts] = _check_ts(ts)
    return _dump(obj)


# ---- decoder: one JSON line -> typed event (prices in ticks) ----

def decode(spec, line):
    try:
        obj = json.loads(line)
    except (json.JSONDecodeError, TypeError) as e:
        raise ProtocolError(f"malformed JSON line: {e}") from e
    if not isinstance(obj, dict):
        _fail(f"message must be a JSON object, got {type(obj).__name__}")
    mtype = obj.get(spec.f_type)
    if not isinstance(mtype, str) or not mtype:
        _fail(f"missing or invalid {spec.f_type!r} field")

    if mtype == spec.msg_new_order:
        return NewOrderEvent(
            client_order_id=_id_field(obj, spec.f_client_order_id),
            side=_from_wire_side(spec, _field(obj, spec.f_side)),
            price=_from_wire_price(spec, _field(obj, spec.f_price)),
            size=_check_size(_field(obj, spec.f_size)),
        )
    if mtype == spec.msg_cancel:
        return CancelEvent(
            client_order_id=_id_field(obj, spec.f_client_order_id),
            exchange_order_id=_id_field(obj, spec.f_exchange_order_id, required=False),
        )
    if mtype == spec.msg_ack:
        return OrderAck(
            client_order_id=_id_field(obj, spec.f_client_order_id),
            exchange_order_id=_id_field(obj, spec.f_exchange_order_id),
        )
    if mtype == spec.msg_reject:
        reason = _field(obj, spec.f_reason)
        if not isinstance(reason, str):
            _fail(f"field {spec.f_reason!r} must be a str, got {reason!r}")
        return OrderReject(
            client_order_id=_id_field(obj, spec.f_client_order_id),
            reason=reason,
            exchange_order_id=_id_field(obj, spec.f_exchange_order_id, required=False),
        )
    if mtype == spec.msg_fill:
        return FillEvent(
            fill_id=_id_field(obj, spec.f_fill_id, required=False),
            client_order_id=_id_field(obj, spec.f_client_order_id),
            exchange_order_id=_id_field(obj, spec.f_exchange_order_id, required=False),
            side=_from_wire_side(spec, _field(obj, spec.f_side)),
            price=_from_wire_price(spec, _field(obj, spec.f_price)),
            size=_check_size(_field(obj, spec.f_size)),
            ts=_int_field(obj, spec.f_ts, required=False),
        )
    if mtype == spec.msg_trade:
        return TradeEvent(
            trade_id=_id_field(obj, spec.f_trade_id, required=False),
            side=_from_wire_side(spec, _field(obj, spec.f_side)),
            price=_from_wire_price(spec, _field(obj, spec.f_price)),
            size=_check_size(_field(obj, spec.f_size)),
            ts=_int_field(obj, spec.f_ts, required=False),
        )
    if mtype == spec.msg_book:
        return BookEvent(
            bids=_levels(spec, _field(obj, spec.f_bids), spec.f_bids),
            asks=_levels(spec, _field(obj, spec.f_asks), spec.f_asks),
            ts=_int_field(obj, spec.f_ts, required=False),
        )
    if mtype == spec.msg_cancel_ack:
        return CancelAck(
            client_order_id=_id_field(obj, spec.f_client_order_id),
            exchange_order_id=_id_field(obj, spec.f_exchange_order_id, required=False),
        )
    if mtype == spec.msg_position:
        return PositionEvent(
            position=_int_field(obj, spec.f_position),
            ts=_int_field(obj, spec.f_ts, required=False),
        )
    _fail(f"unknown message type {mtype!r}")
