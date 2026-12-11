"""Bounded store for answered row lists.

Keys are the triple a caller asks with.
"""

from __future__ import annotations

from collections import OrderedDict


class Memo:
    """A bounded store for assembled answers."""

    def __init__(self, capacity=8):
        self.capacity = int(capacity)
        self._items = OrderedDict()
        self.hits = 0
        self.misses = 0

    def take(self, key):
        if key in self._items:
            self.hits += 1
            return self._items[key]
        self.misses += 1
        return None

    def hold(self, key, rows):
        self._items[key] = rows
        while len(self._items) > max(1, self.capacity):
            self._items.popitem(last=False)

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._items)}
