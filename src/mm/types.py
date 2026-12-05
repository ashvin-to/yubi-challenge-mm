from dataclasses import dataclass
from enum import IntEnum


class Side(IntEnum):
    BUY = 1
    SELL = -1


@dataclass(slots=True)
class Order:
    id: int
    owner: str
    side: Side
    price: int  # integer ticks
    size: int
    tif: str = "GTC"  # GTC | IOC


@dataclass(frozen=True, slots=True)
class Fill:
    ts: int
    price: int
    size: int
    taker_side: Side
    taker_owner: str
    maker_owner: str
    taker_order_id: int
    maker_order_id: int


@dataclass(frozen=True, slots=True)
class AgentFill:  # a fill from one agent's own perspective
    ts: int
    order_id: int
    side: Side
    price: int
    size: int


@dataclass(frozen=True, slots=True)
class Trade:  # anonymous public tape
    ts: int
    price: int
    size: int
    taker_side: Side


@dataclass(frozen=True, slots=True)
class Book:
    bids: tuple  # ((price, size), ...) best first
    asks: tuple

    @property
    def best_bid(self):
        return self.bids[0][0] if self.bids else None

    @property
    def best_ask(self):
        return self.asks[0][0] if self.asks else None

    @property
    def mid(self):
        if not self.bids or not self.asks:
            return None
        return (self.bids[0][0] + self.asks[0][0]) / 2
