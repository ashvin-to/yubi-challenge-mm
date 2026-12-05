import math

from .base import Agent


class FixedSpread(Agent):
    def __init__(self, k=2, size=1, max_pos=10):
        super().__init__()
        self.k, self.size, self.max_pos = k, size, max_pos

    def on_timer(self):
        b = self.ex.book(1)
        if b.mid is None:
            return
        self.quote_pair(math.floor(b.mid - self.k), math.ceil(b.mid + self.k),
                        self.size, self.max_pos, b)
