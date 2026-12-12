"""Grouped table over admitted readings.

A question starts at one reel, so the table keeps that reel's shards and,
under each shard, the reading ids in arrival order.  Alongside the id lists
it keeps one reduced slot per shard, ``[wiped_count, max_wiped_hold]``, so
the question stage touches a single entry per shard.

The archive is a compact, fully deterministic JSON document: the two name
tables (reels, shards) followed by one packed array per reading
``[id, reel_slot, shard_slot, frame, hold, state_slot]``.  The byte stream
is a pure function of the batch and stays far below the archive cap; on load
the groups and slots are rebuilt by the same fold used at intake.
"""

from __future__ import annotations

import json

from . import STATES, Tally

_MAGIC = "WM1"


def _fold(records, tally=None):
    """Group readings by reel then shard and reduce each shard slot."""
    groups = {}
    slots = {}
    for record in records:
        if tally is not None:
            tally.charge(1)
        reel = record["reel"]
        shard = record["shard"]

        reel_groups = groups.setdefault(reel, {})
        ids = reel_groups.get(shard)
        if ids is None:
            reel_groups[shard] = [record["id"]]
        else:
            ids.append(record["id"])

        reel_slots = slots.setdefault(reel, {})
        slot = reel_slots.get(shard)
        if slot is None:
            slot = [0, 0]
            reel_slots[shard] = slot
        if record["state"] == "wiped":
            slot[0] += 1
            if record["hold"] > slot[1]:
                slot[1] = record["hold"]
    return groups, slots


def build(records, tally=None):
    """Group admitted readings by reel, then by shard."""
    tally = Tally() if tally is None else tally
    groups, slots = _fold(records, tally)
    return {
        # The list is owned by the batch state; the index shares it rather
        # than keeping a second array of references.
        "records": records,
        "by_id": {record["id"]: record for record in records},
        "groups": groups,
        "slots": slots,
        "keys": sorted(groups),
    }


def serialize(index, tally=None):
    """Write the table out as compact deterministic bytes."""
    tally = Tally() if tally is None else tally
    names = sorted(index["keys"])
    reel_place = {name: position for position, name in enumerate(names)}
    units = sorted({record["shard"] for record in index["records"]})
    unit_place = {name: position for position, name in enumerate(units)}
    state_place = {state: position for position, state in enumerate(STATES)}

    packed = []
    for record in index["records"]:
        tally.charge(1)
        packed.append(
            [
                record["id"],
                reel_place[record["reel"]],
                unit_place[record["shard"]],
                record["frame"],
                record["hold"],
                state_place[record["state"]],
            ]
        )
    payload = {
        "m": _MAGIC,
        "k": names,
        "u": units,
        "r": packed,
    }
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def deserialize(data):
    """Rebuild a table from :func:`serialize` output."""
    payload = json.loads(data.decode("utf-8"))
    if payload.get("m") != _MAGIC:
        raise ValueError("unknown table payload")
    names = list(payload["k"])
    units = list(payload["u"])
    records = []
    for row in payload["r"]:
        rid, reel_slot, unit_slot, frame, hold, state_slot = row
        records.append(
            {
                "id": int(rid),
                "reel": names[int(reel_slot)],
                "shard": units[int(unit_slot)],
                "frame": int(frame),
                "swatch": "",
                "hold": int(hold),
                "claim": "",
                "state": STATES[int(state_slot)],
            }
        )
    return build(records)
