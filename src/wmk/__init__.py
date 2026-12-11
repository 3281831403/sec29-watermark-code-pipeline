"""Forensic read-out of the watermark codes baked into each shard.

Stages exchange plain dicts; these shapes are the frozen contract:

    Record = {"id": int, "reel": str, "shard": str, "frame": int,
              "swatch": str, "hold": int, "claim": str, "state": str}
    Row    = {"shard": str, "wiped": int, "hold": int}
    Spec   = {"reel": str, "min_wiped": int, "take": int}

A swatch is honest when it is the first eight hex digits of the SHA-1
of ``watermark-code/<reel>/<shard>/<frame>`` in UTF-8; every other
swatch came from a re-encode that dropped the mark.  The shard claim is
advisory and never decides a reading.

Every stage charges abstract work units for what it touches; a caller may hand
in a :class:`Tally`, otherwise the stage keeps a throw-away counter.
"""

from __future__ import annotations

__all__ = ["Tally", "STATES", "CLAIMS", "__version__"]

__version__ = "1"

STATES = ("carried", "wiped")
CLAIMS = ("carried", "wiped")


class Tally:
    """Counts abstract work units charged by the stages that touch a reel."""

    __slots__ = ("units",)

    def __init__(self):
        self.units = 0

    def charge(self, amount=1):
        amount = int(amount)
        if amount > 0:
            self.units += amount

    def reset(self):
        self.units = 0

    def __repr__(self):  # pragma: no cover - debugging aid
        return "Tally(units=%d)" % self.units
