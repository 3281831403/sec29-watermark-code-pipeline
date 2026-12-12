"""Question screening and row assembly.

A question names one reel, a floor on wiped marks and a cap on rows.
Screening is strict: exactly the three keys, the reel shaped like the
grammar, a non-boolean integer floor inside ``0..4`` and a non-boolean
integer cap inside ``1..12``.  A refused question never reaches the table
and moves no counter.

Only readings whose recomputed state is ``wiped`` count.  Each row is one
shard of the named reel: ``wiped`` is how many wiped readings the shard
carries and ``hold`` is the largest survival hold among them.  Shards with
zero wiped readings still appear when the floor is zero.  Rows are ranked by
``(-wiped, -hold, shard)`` and only then trimmed to ``take``, which makes a
``take=2`` answer exactly the first two rows of a ``take=12`` answer.
"""

from __future__ import annotations

import re

from . import Tally

_REEL = re.compile(r"^reel-[0-9]{3,6}$")

FLOOR_MIN = 0
FLOOR_MAX = 4
TAKE_MIN = 1
TAKE_MAX = 12
_REQUIRED_KEYS = frozenset(("reel", "min_wiped", "take"))


def valid(spec):
    """Return ``(ok, reason)`` for a question."""
    if not isinstance(spec, dict):
        return False, "spec_shape"
    if set(spec) != _REQUIRED_KEYS:
        return False, "spec_keys"
    reel = spec["reel"]
    if not isinstance(reel, str) or not _REEL.match(reel):
        return False, "spec_scope"
    floor = spec["min_wiped"]
    if isinstance(floor, bool) or not isinstance(floor, int):
        return False, "spec_floor_type"
    if not FLOOR_MIN <= floor <= FLOOR_MAX:
        return False, "spec_floor_range"
    take = spec["take"]
    if isinstance(take, bool) or not isinstance(take, int):
        return False, "spec_take_type"
    if not TAKE_MIN <= take <= TAKE_MAX:
        return False, "spec_take_range"
    return True, ""


def run(index, memo, spec, tally=None):
    """Assemble the rows for an already screened question."""
    tally = Tally() if tally is None else tally
    reel = spec["reel"]
    floor = spec["min_wiped"]
    take = spec["take"]
    key = (reel, floor, take)

    ready = memo.take(key)
    if ready is not None:
        return ready

    rows = []
    for name, slot in index["slots"].get(reel, {}).items():
        tally.charge(1)
        wiped, deepest = slot
        if wiped < floor:
            continue
        rows.append({"shard": name, "wiped": wiped, "hold": deepest})

    rows.sort(key=lambda row: (-row["wiped"], -row["hold"], row["shard"]))
    rows = rows[:take]
    memo.hold(key, rows)
    # Return a private copy as well: the store already kept one, and the
    # caller must never be able to touch the cached canonical answer.
    return [dict(row) for row in rows]
