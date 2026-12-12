"""Eleven fixed keys in the finished form: what was taken, what was
refused and why, how many reels the batch covers, the three counters
(requests, rows served and the two memo counters), the busiest reels and a
version.

There is no timestamp or other per-call value, so the text form is a
deterministic function of the state: the same material rendered twice or
re-processed in a fresh batch yields byte-for-byte identical text.  The text
form is the same document with sorted keys.
"""

from __future__ import annotations

import json


def _busiest(index):
    """Reels with the most wiped readings, ties broken by reel name."""
    counts = {}
    for record in index["records"]:
        if record["state"] != "wiped":
            continue
        key = record["reel"]
        counts[key] = counts.get(key, 0) + 1
    return sorted(counts, key=lambda key: (-counts[key], key))[:3]


def build(state):
    """Collect the counters for a batch."""
    stats = state["stats"]
    store = state["memo"].stats()
    index = state["index"]
    return {
        "accepted": int(stats.get("accepted", 0)),
        "rejected": int(stats.get("rejected", 0)),
        "reject_reasons": dict(sorted(stats.get("reject_reasons", {}).items())),
        "records": int(stats.get("accepted", 0)),
        "reels": len(index["keys"]),
        "requests": int(stats.get("requests", 0)),
        "served": int(stats.get("served", 0)),
        "memo_hits": int(store["hits"]),
        "memo_misses": int(store["misses"]),
        "top_reels": _busiest(index),
        "version": "1",
    }


def render(report):
    """Render a summary as text."""
    return json.dumps(report, indent=1, sort_keys=True)
