"""Inspect source presentation order independently of REA shot labels."""

import itertools
import json
import subprocess
from fractions import Fraction


def timestamps(source):
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-f",
            "mov",
            "-select_streams",
            "v:0",
            "-show_frames",
            "-show_entries",
            "stream=time_base:frame=best_effort_timestamp",
            "-of",
            "json",
            str(source.resolve()),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    info = json.loads(probe.stdout)
    pts = [int(frame["best_effort_timestamp"]) for frame in info["frames"]]
    if not pts or any(b <= a for a, b in itertools.pairwise(pts)):
        raise ValueError("missing or non-increasing frame timestamps")
    base = info["streams"][0]["time_base"]
    tick = Fraction(base)
    times = [float((p - pts[0]) * tick) for p in pts]
    return base, pts, times
