"""A question starts at one reel, so the table keeps that reel's shards
and, under each shard, the reading ids in arrival order.

The packed form keeps one flat list per reading: id, reel slot, shard,
frame, hold and state slot, with the shard lists written alongside so a
reader can skip the rebuild.
"""

from __future__ import annotations

import json

from . import STATES, Tally

_MAGIC = "WM1"


def build(records, tally=None):
    """Group admitted readings by reel, then by shard."""
    tally = Tally() if tally is None else tally
    groups = {}
    for record in records:
        tally.charge(2)
        buckets = groups.setdefault(record["reel"], {})
        ids = buckets.setdefault(record["shard"], [])
        if not ids:
            ids.append(record["id"])
        tally.charge(2)
    return {
        "records": list(records),
        "by_id": {record["id"]: record for record in records},
        "groups": groups,
        "keys": sorted(groups),
    }


def serialize(index, tally=None):
    """Write the table out as bytes."""
    tally = Tally() if tally is None else tally
    names = index["keys"]
    place = {name: position for position, name in enumerate(names)}
    rows = []
    for record in index["records"]:
        tally.charge(1)
        rows.append(
            {
                "id": record["id"],
                "reel": place[record["reel"]],
                "shard": record["shard"],
                "frame": record["frame"],
                "hold": record["hold"],
                "state": STATES.index(record["state"]),
            }
        )
    payload = {
        "m": _MAGIC,
        "k": names,
        "r": rows,
        "g": {
            name: {unit: list(ids) for unit, ids in sorted(index["groups"][name].items())}
            for name in names
        },
    }
    return json.dumps(payload, sort_keys=True, indent=1).encode("utf-8")


def deserialize(data):
    """Rebuild a table from :func:`serialize` output."""
    payload = json.loads(data.decode("utf-8"))
    if payload.get("m") != _MAGIC:
        raise ValueError("unknown table payload")
    names = list(payload["k"])
    records = []
    groups = {}
    for packed in payload["r"]:
        rid = packed["id"]
        reel = names[packed["reel"]]
        unit = packed["shard"]
        records.append(
            {
                "id": int(rid),
                "reel": reel,
                "shard": unit,
                "frame": int(packed["frame"]),
                "swatch": "",
                "hold": int(packed["hold"]),
                "claim": "",
                "state": STATES[packed["state"]],
            }
        )
        groups.setdefault(reel, {}).setdefault(unit, []).append(int(rid))
    return {
        "records": records,
        "by_id": {record["id"]: record for record in records},
        "groups": groups,
        "keys": sorted(groups),
    }
