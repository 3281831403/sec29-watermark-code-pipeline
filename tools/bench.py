"""Print every counted target beside its limit for this repository.

Usage, from the repository root::

    python tools/bench.py

The material is generated here, so a reading moves only when the implementation
moves.  One line per target: value, comparison, limit, verdict.  The last line
repeats the readings as JSON.
"""

from __future__ import annotations

import hashlib
import gc
import json
import random
import re
import sys
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wmk import Tally, cache, index, pipeline, query  # noqa: E402

CORPUS = 300
BAD = 15
QUERIES = 26
CAPACITY = 8

LARGE_CORPUS = 3000
LARGE_BAD = 150
LARGE_QUERIES = 260

ACCEPTED = CORPUS - BAD
LARGE_ACCEPTED = LARGE_CORPUS - LARGE_BAD

SCOPES = ('reel-0101', 'reel-0202', 'reel-0303', 'reel-0404', 'reel-0505', 'reel-0606')
UNITS = ('shard-01', 'shard-02', 'shard-03', 'shard-04', 'shard-05', 'shard-06', 'shard-07', 'shard-08')
FLOORS = (0, 1, 2, 3, 4)
TAKES = (1, 2, 3, 4, 6)
CAPACITIES = (0, 1, 2, 8)

CODES = ('bad_shape', 'bad_reel', 'bad_shard', 'bad_frame', 'bad_hold', 'bad_swatch', 'bad_claim')
SCOPE_KEY = "reels"
TOPS = "top_reels"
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

LIMITS = {'bytes': 8276, 'intake': 1512, 'large': 125848, 'peak': 1797884, 'take1': 1279, 'units': 1481}

SEED = 3300

BAD_LINES = ['a:b:c', 'reel-0101:shard-01:1:0a1b2c3d', 'REEL-0101:shard-01:1:0a1b2c3d:12:carried', 'reel-0101:SHARD-01:1:0a1b2c3d:12:carried', 'reel-0101:shard-01:128:0a1b2c3d:12:carried', 'reel-0101:shard-01:1:0a1b2c3d:0:carried', 'reel-0101:shard-01:1:0A1B2C3D:12:carried', 'reel-0101:shard-01:1:0a1b2c3d:12:', 'reel-0101:shard-01::0a1b2c3d:12:carried', '', '   ', 'reel-0101:shard-01:1:0a1b2c3d:12:carried:x', ':shard-01:1:0a1b2c3d:12:carried', 'reel-0101:1shard-01:1:0a1b2c3d:12:carried', 'reel-0101:shard-01:-1:0a1b2c3d:12:carried']

MALFORMED = ['a:b:c', '', '   ', 'reel-0101:shard-01:1:0a1b2c3d', 'reel-0101:shard-01:1:0a1b2c3d:12:carried:x', 'REEL-0101:shard-01:1:0a1b2c3d:12:carried', ':shard-01:1:0a1b2c3d:12:carried', 'reel-0101:SHARD-01:1:0a1b2c3d:12:carried', 'reel-0101:1shard-01:1:0a1b2c3d:12:carried', 'reel-0101:shard-01:128:0a1b2c3d:12:carried', 'reel-0101:shard-01:-1:0a1b2c3d:12:carried', 'reel-0101:shard-01:١٢:0a1b2c3d:12:carried', 'reel-0101:shard-01::0a1b2c3d:12:carried', 'reel-0101:shard-01:1:0a1b2c3d:0:carried', 'reel-0101:shard-01:1:0a1b2c3d:257:carried', 'reel-0101:shard-01:1:0a1b2c3d:١٢:carried', 'reel-0101:shard-01:1:0a1b2c3d: 12:carried', 'reel-0101:shard-01:1:0A1B2C3D:12:carried', 'reel-0101:shard-01:1:0a1b2c3:12:carried', 'reel-0101:shard-01:1:0a1b2c3d0:12:carried', 'reel-0101:shard-01:1:0a1b2c3d:12:', 'reel-0101:shard-01:1:0a1b2c3d:12:clean', 'reel-0101:shard-01:1:0a1b2c3d:12:carried.', 'reel-0101:shard-01::0a1b2c3d:12:carried']


def honest(reel, shard, frame):
    seed = "watermark-code/%s/%s/%d" % (reel, shard, frame)
    return hashlib.sha1(seed.encode("utf-8")).hexdigest()[:8]


def parse_reference(lines):
    """Independent reading of a batch, used as ground truth."""
    records = []
    for line in lines:
        parts = line.strip().split(":")
        if len(parts) != 6:
            continue
        reel, shard, frame_text, swatch, hold_text, claim = parts
        if not SCOPE_RE.match(reel):
            continue
        if not UNIT_RE.match(shard):
            continue
        if not DEC_RE.match(frame_text):
            continue
        frame = int(frame_text)
        if frame < 0 or frame > 127:
            continue
        if not DEC_RE.match(hold_text):
            continue
        hold = int(hold_text)
        if hold < 1 or hold > 256:
            continue
        if not DIGEST_RE.match(swatch):
            continue
        if claim not in ("carried", "wiped"):
            continue
        healthy = "carried" if swatch == honest(reel, shard, frame) else "wiped"
        records.append(
            {
                "id": len(records),
                "reel": reel,
                "shard": shard,
                "frame": frame,
                "swatch": swatch,
                "hold": hold,
                "claim": claim,
                "state": healthy,
            }
        )
    return records


def rank(row):
    return (-row["wiped"], -row["hold"], row["shard"])


def scope_of(records):
    return len({record["reel"] for record in records})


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


def top_of(records):
    counts = {}
    for record in records:
        if record["state"] != "wiped":
            continue
        counts[record["reel"]] = counts.get(record["reel"], 0) + 1
    return sorted(counts, key=lambda name: (-counts[name], name))[:3]


def spec_at(reel, floor, take):
    return {"reel": reel, "min_wiped": floor, "take": take}


def make_specs(seed, n, take=None):
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        out.append(
            spec_at(
                rng.choice(SCOPES),
                rng.choice(FLOORS),
                take if take is not None else rng.choice(TAKES),
            )
        )
    return out


def f1(got, want):
    got_items = {tuple(row[field] for field in ROW_FIELDS) for row in got}
    want_items = {tuple(row[field] for field in ROW_FIELDS) for row in want}
    if not want_items:
        return 1.0 if not got_items else 0.0
    if not got_items:
        return 0.0
    common = len(got_items & want_items)
    if not common:
        return 0.0
    precision = common / len(got_items)
    recall = common / len(want_items)
    return 2 * precision * recall / (precision + recall)


BAD_SPECS = [
    "not a question",
    None,
    9,
    {},
    {"reel": SCOPES[0], "min_wiped": 1},
    {"reel": SCOPES[0], "min_wiped": 1, "take": 3, "extra": 1},
    {"reel": "", "min_wiped": 1, "take": 3},
    {"min_wiped": 1, "take": 3},
    {"reel": SCOPES[0].upper(), "min_wiped": 1, "take": 3},
    {"reel": SCOPES[0], "min_wiped": -1, "take": 3},
    {"reel": SCOPES[0], "min_wiped": 4 + 1, "take": 3},
    {"reel": SCOPES[0], "min_wiped": 1, "take": 0},
    {"reel": SCOPES[0], "min_wiped": 1, "take": 12 + 1},
    {"reel": SCOPES[0], "min_wiped": True, "take": 3},
]


def bad_lines():
    return list(BAD_LINES)


def malformed_24():
    return list(MALFORMED)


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


def batch_with_rejects(seed, total, bad):
    good = make_lines(seed, total - bad)
    half = len(good) // 2
    noisy = (bad_lines() * (bad // len(bad_lines()) + 1))[:bad]
    return good[:half] + noisy + good[half:]


def readings():
    out = []
    lines = batch_with_rejects(SEED + 21, CORPUS, BAD)
    reference = parse_reference(lines)

    tally = Tally()
    state = pipeline.open_batch(lines, capacity=CAPACITY, tally=tally)
    out.append(("intake units", tally.units, "<=", LIMITS["intake"]))
    report = pipeline.summary(state)
    out.append(("accepted lines", report["accepted"], "==", ACCEPTED))
    out.append(("rejected lines", report["rejected"], "==", BAD))
    out.append(("summary keys", len(report), "==", len(EXPECTED_FIELDS)))
    data = index.serialize(state["index"])
    out.append(("payload bytes", len(data), "<=", LIMITS["bytes"]))
    out.append(("same payload", 1 if index.serialize(state["index"]) == data else 0, "==", 1))

    asked = pipeline.open_batch(lines, capacity=CAPACITY)
    scores = []
    for spec in make_specs(SEED + 31, QUERIES):
        scores.append(f1(pipeline.ask(asked, spec)["rows"], reference_rows(reference, spec)))
    out.append(("mean overlap", round(sum(scores) / len(scores), 4), ">=", 0.95))
    out.append(("question units", asked["tally"].units, "<=", LIMITS["units"]))

    tight = pipeline.open_batch(lines, capacity=CAPACITY)
    tight_scores = []
    for spec in make_specs(SEED + 32, QUERIES, take=1):
        tight_scores.append(f1(pipeline.ask(tight, spec)["rows"], reference_rows(reference, spec)))
    out.append(("take1 units", tight["tally"].units, "<=", LIMITS["take1"]))
    out.append(("take1 overlap", round(sum(tight_scores) / len(tight_scores), 4), ">=", 0.95))

    warm = pipeline.open_batch(lines, capacity=CAPACITY)
    warm_specs = [
        spec_at(SCOPES[position % 3], FLOORS[position % len(FLOORS)], 5)
        for position in range(max(1, CAPACITY - 1))
    ]
    before = warm["tally"].units
    first = [pipeline.ask(warm, spec)["rows"] for spec in warm_specs]
    first_cost = warm["tally"].units - before
    before = warm["tally"].units
    second = [pipeline.ask(warm, spec)["rows"] for spec in warm_specs]
    second_cost = warm["tally"].units - before
    out.append(
        ("warm ratio", round(0.0 if not first_cost else second_cost / first_cost, 3), "<=", 0.05)
    )
    wrong = sum(
        1
        for spec, rows in zip(warm_specs, second)
        if rows != reference_rows(reference, spec)
    )
    out.append(("warm mismatch", wrong + (0 if first == second else 1), "==", 0))

    large_lines = batch_with_rejects(SEED + 71, LARGE_CORPUS, LARGE_BAD)
    large_reference = parse_reference(large_lines)
    large = pipeline.open_batch(large_lines, capacity=CAPACITY)
    large_scores = []
    for spec in make_specs(SEED + 201, LARGE_QUERIES):
        large_scores.append(
            f1(pipeline.ask(large, spec)["rows"], reference_rows(large_reference, spec))
        )
    out.append(("tenfold overlap", round(sum(large_scores) / len(large_scores), 4), ">=", 0.95))
    out.append(("tenfold units", large["tally"].units, "<=", LIMITS["large"]))

    memory_lines = batch_with_rejects(SEED + 72, LARGE_CORPUS, LARGE_BAD)
    gc.collect()
    tracemalloc.start()
    memory_state = pipeline.open_batch(memory_lines, capacity=CAPACITY)
    for spec in make_specs(SEED + 202, 100):
        pipeline.ask(memory_state, spec)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    out.append(("tenfold peak", peak, "<=", LIMITS["peak"]))

    faulty = pipeline.open_batch(bad_lines())
    out.append(("faulty refused", pipeline.summary(faulty)["rejected"], "==", BAD))

    probe = pipeline.open_batch(make_lines(SEED + 22, 80), capacity=CAPACITY)
    leaked = 0
    for spec in BAD_SPECS[:12]:
        try:
            answer = pipeline.ask(probe, spec)
            if answer.get("ok"):
                leaked += 1
        except Exception:
            leaked += 1
    out.append(("invalid accepted", leaked, "==", 0))

    one = pipeline.open_batch(make_lines(SEED + 23, CORPUS), capacity=CAPACITY)
    two = pipeline.open_batch(make_lines(SEED + 23, CORPUS), capacity=CAPACITY)
    out.append(("same summary", 1 if pipeline.text(one) == pipeline.text(two) else 0, "==", 1))

    restored = index.deserialize(data)
    mismatch = 0
    for spec in make_specs(SEED + 33, 6):
        if query.run(restored, cache.Memo(4), spec) != reference_rows(reference, spec):
            mismatch += 1
    out.append(("roundtrip mismatch", mismatch, "==", 0))
    return out


def main():
    print("%-22s %14s   %-12s %s" % ("target", "value", "threshold", "verdict"))
    failures = 0
    try:
        measured = readings()
    except Exception as exc:  # pragma: no cover - a shipped build may raise
        print("measurement failed: %r" % (exc,))
        return 1
    metrics = {}
    for name, value, op, limit in measured:
        if op == "<=":
            ok = value <= limit
        elif op == ">=":
            ok = value >= limit
        else:
            ok = value == limit
        failures += 0 if ok else 1
        metrics[name] = value
        print("%-22s %14s   %-12s %s" % (name, value, op + " " + str(limit), "PASS" if ok else "FAIL"))
    print("\n%d/%d targets met" % (len(measured) - failures, len(measured)))
    print("METRICS " + json.dumps(metrics, sort_keys=True))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
