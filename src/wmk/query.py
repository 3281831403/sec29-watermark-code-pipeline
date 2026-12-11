"""Question screening and row assembly.

A question names one reel, a floor on wiped marks and a cap on rows.
Only wiped marks count.

Screening checks the reel name; the floor and the cap are read with their
documented defaults.  A row is one shard of the named reel.
"""

from __future__ import annotations

import re

from . import Tally

_REEL = re.compile(r"^reel-[0-9]{3,6}$")


def valid(spec):
    """Return ``(ok, reason)`` for a question."""
    if not isinstance(spec, dict):
        return False, "spec_shape"
    if not set(spec) >= {"reel"}:
        return False, "spec_keys"
    reel = spec["reel"]
    if not isinstance(reel, str) or not _REEL.match(reel):
        return False, "spec_scope"
    return True, ""


def run(index, memo, spec, tally=None):
    """Assemble the rows for an already screened question."""
    tally = Tally() if tally is None else tally
    reel = spec.get("reel", "")
    floor = spec.get("min_wiped", 0)
    take = spec.get("take", 0)
    key = (reel, floor, take)
    ready = memo.take(key)
    if ready is not None:
        return ready
    by_id = index["by_id"]
    rows = []
    for name, ids in index["groups"].get(reel, {}).items():
        tally.charge(2)
        count = 0
        deepest = 0
        for rid in ids:
            tally.charge(2)
            record = by_id[rid]
            count += 1
            if record["hold"] > deepest:
                deepest = record["hold"]
        if count < floor:
            continue
        rows.append({"shard": name, "wiped": count, "hold": deepest})
    rows = rows[:take]
    rows.sort(key=lambda row: row["shard"])
    memo.hold(key, rows)
    return rows
