"""Bounded store for answered row lists.

Keys are the triple a caller asks with.  The store keeps at most
``capacity`` answers and evicts the least recently used one; a capacity of
zero stores nothing at all.  Every answer is copied on the way in and on the
way out, so a caller that mutates the list it received can never poison a
later answer for the same question.
"""

from __future__ import annotations

from collections import OrderedDict


def _copy_rows(rows):
    """Shallow-copy the row list and each flat row dict."""
    return [dict(row) for row in rows]


class Memo:
    """A bounded LRU store for assembled answers."""

    def __init__(self, capacity=8):
        self.capacity = int(capacity)
        self._items = OrderedDict()
        self.hits = 0
        self.misses = 0

    def take(self, key):
        """Return a private copy of the cached rows, or ``None`` on miss."""
        cached = self._items.get(key)
        if cached is None:
            self.misses += 1
            return None
        self.hits += 1
        self._items.move_to_end(key)
        return _copy_rows(cached)

    def hold(self, key, rows):
        """Store a private copy of ``rows`` under ``key``."""
        if self.capacity <= 0:
            return
        if key in self._items:
            self._items.move_to_end(key)
        self._items[key] = _copy_rows(rows)
        while len(self._items) > self.capacity:
            self._items.popitem(last=False)

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._items)}

    def __len__(self):
        return len(self._items)
