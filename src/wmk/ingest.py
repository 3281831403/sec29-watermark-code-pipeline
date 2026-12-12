"""Intake for the watermark read-out.

Six fields separated by a colon: the source reel, the encoded shard,
the frame index, the eight hex digit swatch, how many frames the mark
survived, and what the shard claims happened.

A line is taken whole or refused under the first rule it broke; a refused line
never reaches the table.  Each line costs one unit, each admitted reading two
more.
"""

from __future__ import annotations

import hashlib
import re

from . import CLAIMS, Tally

_REEL = re.compile(r"^reel-[0-9]{3,6}$")
_SHARD = re.compile(r"^shard-[0-9]{2}$")
_DEC = re.compile(r"^[0-9]{1,4}$")
_SWATCH = re.compile(r"^[0-9a-f]{8}$")


def honest(reel, shard, frame):
    """The swatch a clean encoded shard leaves behind."""
    seed = "watermark-code/%s/%s/%d" % (reel, shard, frame)
    return hashlib.sha1(seed.encode("utf-8")).hexdigest()[:8]


def read(lines, tally=None):
    """Split raw lines into records; returns ``(records, refused)``.

    Validation follows the documented field order, so a line breaking more
    than one rule is booked under the first rule it broke.  The shard claim
    is advisory: the real state is recomputed from the swatch.
    """
    tally = Tally() if tally is None else tally
    records = []
    refused = {}

    def refuse(code):
        refused[code] = refused.get(code, 0) + 1

    for line in lines:
        tally.charge(1)
        parts = line.strip().split(":")
        if len(parts) != 6:
            refuse("bad_shape")
            continue
        reel, shard, frame_text, swatch, hold_text, claim = parts
        if not _REEL.match(reel):
            refuse("bad_reel")
            continue
        if not _SHARD.match(shard):
            refuse("bad_shard")
            continue
        if not _DEC.match(frame_text):
            refuse("bad_frame")
            continue
        frame = int(frame_text)
        if frame > 127:
            refuse("bad_frame")
            continue
        if not _DEC.match(hold_text):
            refuse("bad_hold")
            continue
        hold = int(hold_text)
        if hold < 1 or hold > 256:
            refuse("bad_hold")
            continue
        if not _SWATCH.match(swatch):
            refuse("bad_swatch")
            continue
        if claim not in CLAIMS:
            refuse("bad_claim")
            continue
        state = "carried" if swatch == honest(reel, shard, frame) else "wiped"
        tally.charge(2)
        records.append(
            {
                "id": len(records),
                "reel": reel,
                "shard": shard,
                "frame": frame,
                "swatch": swatch,
                "hold": hold,
                "claim": claim,
                "state": state,
            }
        )
    return records, refused
