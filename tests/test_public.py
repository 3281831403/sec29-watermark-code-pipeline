"""Public checks for the watermark read-out.

The material is generated deterministically, so a failure is reproducible.
These checks pin what a batch says about itself, what a row looks like, how the
floor trims a row list, that a broken line never reaches the table, and that the
summary keeps its eleven columns.
"""

from __future__ import annotations

import hashlib
import json
import random
import re

from wmk import pipeline

CORPUS = 300
BAD = 15
SEED = 3300

SCOPES = ('reel-0101', 'reel-0202', 'reel-0303', 'reel-0404', 'reel-0505', 'reel-0606')
UNITS = ('shard-01', 'shard-02', 'shard-03', 'shard-04', 'shard-05', 'shard-06', 'shard-07', 'shard-08')
FLOORS = (0, 1, 2, 3, 4)

ROW_FIELDS = ("shard", "wiped", "hold")

EXPECTED_FIELDS = {
    "accepted",
    "rejected",
    "reject_reasons",
    "records",
    "reels",
    "requests",
    "served",
    "memo_hits",
    "memo_misses",
    "top_reels",
    "version",
}

SCOPE_RE = re.compile("^reel-[0-9]{3,6}$")
UNIT_RE = re.compile("^shard-[0-9]{2}$")
DEC_RE = re.compile("^[0-9]{1,4}$")
DIGEST_RE = re.compile("^[0-9a-f]{8}$")


def honest(reel, shard, frame):
    seed = "watermark-code/%s/%s/%d" % (reel, shard, frame)
    return hashlib.sha1(seed.encode("utf-8")).hexdigest()[:8]


def make_lines(seed, n):
    rng = random.Random(seed)
    out = []
    for position in range(n):
        reel = SCOPES[position] if position < len(SCOPES) else rng.choice(SCOPES)
        shard = rng.choice(UNITS)
        frame = rng.randint(0, 127)
        swatch = honest(reel, shard, frame)
        if rng.random() >= 0.55:
            swatch = "".join(rng.choice("0123456789abcdef") for _ in range(8))
        hold = rng.randint(1, 256)
        clean = swatch == honest(reel, shard, frame)
        if rng.random() < 0.72:
            claim = "carried" if clean else "wiped"
        else:
            claim = "wiped" if clean else "carried"
        out.append(":".join([reel, shard, str(frame), swatch, str(hold), claim]))
    return out


BAD_LINES = ['a:b:c', 'reel-0101:shard-01:1:0a1b2c3d', 'REEL-0101:shard-01:1:0a1b2c3d:12:carried', 'reel-0101:SHARD-01:1:0a1b2c3d:12:carried', 'reel-0101:shard-01:128:0a1b2c3d:12:carried', 'reel-0101:shard-01:1:0a1b2c3d:0:carried', 'reel-0101:shard-01:1:0A1B2C3D:12:carried', 'reel-0101:shard-01:1:0a1b2c3d:12:', 'reel-0101:shard-01::0a1b2c3d:12:carried', '', '   ', 'reel-0101:shard-01:1:0a1b2c3d:12:carried:x', ':shard-01:1:0a1b2c3d:12:carried', 'reel-0101:1shard-01:1:0a1b2c3d:12:carried', 'reel-0101:shard-01:-1:0a1b2c3d:12:carried']


def bad_lines():
    return list(BAD_LINES)


def parse_reference(lines):
    records = []
    for line in lines:
        parts = line.strip().split(":")
        if len(parts) != 6:
            continue
        reel, shard, frame_text, swatch, hold_text, claim = parts
        if not SCOPE_RE.match(reel) or not UNIT_RE.match(shard):
            continue
        if not DEC_RE.match(frame_text) or not DEC_RE.match(hold_text):
            continue
        frame, hold = int(frame_text), int(hold_text)
        if frame > 127 or not 1 <= hold <= 256:
            continue
        if not DIGEST_RE.match(swatch):
            continue
        if claim not in ("carried", "wiped"):
            continue
        records.append(
            {
                "id": len(records),
                "reel": reel,
                "shard": shard,
                "frame": frame,
                "hold": hold,
                "claim": claim,
                "state": "carried" if swatch == honest(reel, shard, frame) else "wiped",
            }
        )
    return records


def rank(row):
    return (-row["wiped"], -row["hold"], row["shard"])


def reference_rows(records, spec):
    slots = {}
    for record in records:
        if record["reel"] != spec["reel"]:
            continue
        slot = slots.setdefault(record["shard"], {"wiped": 0, "hold": 0})
        if record["state"] != "wiped":
            continue
        slot["wiped"] += 1
        if record["hold"] > slot["hold"]:
            slot["hold"] = record["hold"]
    rows = [
        {"shard": name, "wiped": slot["wiped"], "hold": slot["hold"]}
        for name, slot in slots.items()
        if slot["wiped"] >= spec["min_wiped"]
    ]
    rows.sort(key=rank)
    return rows[: spec["take"]]


def spec_at(reel, floor, take):
    return {"reel": reel, "min_wiped": floor, "take": take}


def test_counts_and_reasons():
    lines = make_lines(SEED + 11, CORPUS - BAD) + bad_lines()
    state = pipeline.open_batch(lines)
    report = pipeline.summary(state)
    assert report["accepted"] == CORPUS - BAD
    assert report["rejected"] == BAD
    assert report["records"] == CORPUS - BAD
    assert sum(report["reject_reasons"].values()) == BAD


def test_row_shape_and_ranking():
    lines = make_lines(SEED + 12, CORPUS)
    reference = parse_reference(lines)
    state = pipeline.open_batch(lines)
    spec = spec_at(SCOPES[0], 1, 5)
    answer = pipeline.ask(state, spec)
    assert answer["ok"] is True
    rows = answer["rows"]
    assert isinstance(rows, list)
    assert rows
    assert len(rows) <= 5
    for row in rows:
        assert set(row) == set(ROW_FIELDS)
        assert isinstance(row["wiped"], int) and not isinstance(row["wiped"], bool)
        assert isinstance(row["hold"], int)
        assert row["wiped"] >= 1
        assert row["hold"] >= 1
    assert [tuple(row[field] for field in ROW_FIELDS) for row in rows] == [
        tuple(row[field] for field in ROW_FIELDS) for row in reference_rows(reference, spec)
    ]
    order = [rank(row) for row in rows]
    assert order == sorted(order)


def test_floor_trims_rows():
    lines = make_lines(SEED + 13, CORPUS)
    reference = parse_reference(lines)
    state = pipeline.open_batch(lines)
    for floor in FLOORS:
        spec = spec_at(SCOPES[1], floor, min(12, 12))
        got = pipeline.ask(state, spec)["rows"]
        assert got == reference_rows(reference, spec), floor
        assert all(row["wiped"] >= floor for row in got), floor


def test_broken_lines_never_reach_table():
    good = make_lines(SEED + 14, 32)
    lines = good[:16] + bad_lines() + good[16:]
    state = pipeline.open_batch(lines)
    report = pipeline.summary(state)
    assert report["accepted"] == 32
    assert report["rejected"] == BAD
    assert report["records"] == 32
    assert len(state["index"]["records"]) == 32


def test_summary_columns_and_text():
    lines = make_lines(SEED + 15, 64)
    state = pipeline.open_batch(lines)
    report = pipeline.summary(state)
    assert set(report) == EXPECTED_FIELDS
    assert report["version"] == "1"
    assert report["accepted"] == 64
    assert isinstance(report["top_reels"], list)
    assert len(report["top_reels"]) <= 3
    assert json.loads(pipeline.text(state)) == report
