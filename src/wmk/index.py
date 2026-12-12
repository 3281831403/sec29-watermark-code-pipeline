"""A question starts at one reel, so the table keeps that reel's shards
and, under each shard, the reading ids in arrival order.

The packed form is a compact, fully deterministic byte document: a small
header, the reel name table, then one fixed-width little-endian record per
reading.  Groups and per-shard aggregates are rebuilt while reading, so a
reader never needs a second pass over the payload.
"""

from __future__ import annotations

import struct

from . import STATES, Tally

_MAGIC = b"WM1"
_VERSION = 1
_HEADER = struct.Struct("<3sBHH")
_RECORD = struct.Struct("<HBBHBB")


def _aggregate(records, tally=None):
    """Group readings by reel then shard, and pre-reduce each slot.

    ``slots[reel][shard]`` is ``[wiped_count, max_hold]`` ready for the
    question stage, which then only touches one entry per shard.
    """
    groups = {}
    slots = {}
    for record in records:
        if tally is not None:
            tally.charge(1)
        reel = record["reel"]
        shard = record["shard"]
        bucket = groups.setdefault(reel, {})
        ids = bucket.get(shard)
        if ids is None:
            bucket[shard] = [record["id"]]
        else:
            ids.append(record["id"])
        slot_bucket = slots.setdefault(reel, {})
        slot = slot_bucket.get(shard)
        if slot is None:
            slot_bucket[shard] = [0, 0]
            slot = slot_bucket[shard]
        if record["state"] == "wiped":
            slot[0] += 1
            if record["hold"] > slot[1]:
                slot[1] = record["hold"]
    return groups, slots


def build(records, tally=None):
    """Group admitted readings by reel, then by shard."""
    tally = Tally() if tally is None else tally
    groups, slots = _aggregate(records, tally)
    keys = sorted(groups)
    return {
        "records": list(records),
        "groups": groups,
        "slots": slots,
        "keys": keys,
    }


def serialize(index, tally=None):
    """Write the table out as deterministic bytes."""
    tally = Tally() if tally is None else tally
    names = sorted(index["keys"])
    place = {name: position for position, name in enumerate(names)}
    parts = [_HEADER.pack(_MAGIC, _VERSION, len(names), len(index["records"]))]
    for name in names:
        encoded = name.encode("utf-8")
        parts.append(struct.pack("<B", len(encoded)))
        parts.append(encoded)
    state_place = {state: position for position, state in enumerate(STATES)}
    for record in index["records"]:
        tally.charge(1)
        parts.append(
            _RECORD.pack(
                record["id"],
                place[record["reel"]],
                int(record["frame"]),
                int(record["hold"]),
                state_place[record["state"]],
                int(record["shard"][6:8]),
            )
        )
    return b"".join(parts)


def deserialize(data):
    """Rebuild a table from :func:`serialize` output."""
    magic, version, reel_count, record_count = _HEADER.unpack_from(data, 0)
    if magic != _MAGIC:
        raise ValueError("unknown table payload")
    if version != _VERSION:
        raise ValueError("unsupported table version")
    offset = _HEADER.size
    names = []
    for _ in range(reel_count):
        (length,) = struct.unpack_from("<B", data, offset)
        offset += 1
        names.append(data[offset:offset + length].decode("utf-8"))
        offset += length
    records = []
    groups = {}
    slots = {}
    for _ in range(record_count):
        rid, reel_slot, frame, hold, state_slot, shard_number = _RECORD.unpack_from(
            data, offset
        )
        offset += _RECORD.size
        reel = names[reel_slot]
        shard = "shard-%02d" % shard_number
        state = STATES[state_slot]
        records.append(
            {
                "id": int(rid),
                "reel": reel,
                "shard": shard,
                "frame": int(frame),
                "swatch": "",
                "hold": int(hold),
                "claim": "",
                "state": state,
            }
        )
        bucket = groups.setdefault(reel, {})
        ids = bucket.get(shard)
        if ids is None:
            bucket[shard] = [rid]
        else:
            ids.append(rid)
        slot_bucket = slots.setdefault(reel, {})
        slot = slot_bucket.get(shard)
        if slot is None:
            slot_bucket[shard] = [0, 0]
            slot = slot_bucket[shard]
        if state == "wiped":
            slot[0] += 1
            if hold > slot[1]:
                slot[1] = hold
    return {
        "records": records,
        "groups": groups,
        "slots": slots,
        "keys": sorted(groups),
    }
