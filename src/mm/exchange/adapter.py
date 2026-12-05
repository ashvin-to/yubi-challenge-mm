from abc import ABC, abstractmethod

from ..types import Book, Side


class ExchangeAdapter(ABC):
    """The only surface an agent sees. Swap this for the tournament client."""

    @abstractmethod
    def now(self) -> int: ...  # microseconds

    @abstractmethod
    def book(self, depth: int = 5) -> Book: ...

    @abstractmethod
    def place_quote(self, side: Side, price: int, size: int): ...  # -> order id | None

    @abstractmethod
    def cancel(self, order_id: int) -> None: ...  # ack arrives via Agent.on_cancel
