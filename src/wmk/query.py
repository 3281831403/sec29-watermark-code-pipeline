"""Question screening and row assembly.

A question names one reel, a floor on wiped marks and a cap on rows.
Only wiped marks count: each row is one shard of the named reel, with the
number of wiped readings and the longest hold seen among them.  Rows are
ranked by wiped count, then hold, then shard name, and trimmed to ``take``.

Screening checks the exact three-key shape, the reel name, integer types
and the documented ranges.  A refused question never reaches the table.
"""

from __future__ import annotations

import re

from . import Tally

_REEL = re.compile(r"^reel-[0-9]{3,6}$")
_FLOOR_MIN = 0
_FLOOR_MAX = 4
_TAKE_MIN = 1
_TAKE_MAX = 12
_REQUIRED = ("reel", "min_wiped", "take")


def valid(spec):
    """Return ``(ok, reason)`` for a question."""
    if not isinstance(spec, dict):
        return False, "spec_shape"
    if set(spec) != set(_REQUIRED):
        return False, "spec_keys"
    reel = spec["reel"]
    if not isinstance(reel, str) or not _REEL.match(reel):
        return False, "spec_scope"
    floor = spec["min_wiped"]
    if isinstance(floor, bool) or not isinstance(floor, int):
        return False, "spec_floor_type"
    if not _FLOOR_MIN <= floor <= _FLOOR_MAX:
        return False, "spec_floor_range"
    take = spec["take"]
    if isinstance(take, bool) or not isinstance(take, int):
        return False, "spec_take_type"
    if not _TAKE_MIN <= take <= _TAKE_MAX:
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
    return [dict(row) for row in rows]
