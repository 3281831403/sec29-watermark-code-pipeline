"""Bounded store for answered row lists.

Keys are the triple a caller asks with.  The store keeps at most
``capacity`` answers and evicts the least recently used one; a capacity of
zero stores nothing.  Answers are copied on the way in and on the way out,
so a caller mutating a returned list can never poison a later answer.
"""

from __future__ import annotations

from collections import OrderedDict


def _copy(rows):
    return [dict(row) for row in rows]


class Memo:
    """A bounded store for assembled answers."""

    def __init__(self, capacity=8):
        self.capacity = int(capacity)
        self._items = OrderedDict()
        self.hits = 0
        self.misses = 0

    def take(self, key):
        item = self._items.get(key)
        if item is None:
            self.misses += 1
            return None
        self.hits += 1
        self._items.move_to_end(key)
        return _copy(item)

    def hold(self, key, rows):
        stored = _copy(rows)
        if key in self._items:
            self._items.move_to_end(key)
        self._items[key] = stored
        while len(self._items) > self.capacity:
            self._items.popitem(last=False)

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._items)}
