"""Match labeled event onsets against a validated whole-video timeline."""

import json

from .records import validate
from .skill import check_skill
from .style.facts import FIELDS, number

KINDS = set(FIELDS) | {
    "title_animation",
    "quiet_mix",
    "voice_candidate",
    "music_candidate",
    "visual_hold",
    "flash_candidate",
    "boundary_review",
    "region_change",
    "sticker_candidate",
}


def counts(hits, predictions, expected):
    return {
        "matched": hits,
        "extra": predictions - hits,
        "missed": expected - hits,
        "precision": hits / predictions if predictions else None,
        "recall": hits / expected if expected else None,
    }


def match(predictions, expected, tolerance):
    # With a fixed tolerance per kind, matching the first eligible pair
    # maximizes the number of matches without reusing any detection.
    times = sorted(predictions)
    index = hits = 0
    for start in sorted(expected):
        while index < len(times) and times[index] < start - tolerance - 1e-9:
            index += 1
        if index < len(times) and times[index] <= start + tolerance + 1e-9:
            hits += 1
            index += 1
    return counts(hits, len(times), len(expected))


def score(records, labels):
    run = records["run"]
    duration = run["duration_s"]
    if (
        not isinstance(labels, dict)
        or set(labels) - {"version", "frames", "duration_s", "sha256", "events"}
        or type(labels.get("version")) is not int
        or labels["version"] != 1
        or type(labels.get("frames")) is not int
        or labels["frames"] != run["frames"]
        or not number(labels.get("duration_s"))
        or abs(labels["duration_s"] - duration) > 0.001
        or labels.get("sha256", run["sha256"]) != run["sha256"]
        or not isinstance(labels.get("events"), dict)
        or not labels["events"]
    ):
        raise ValueError(
            "expected version 1 labels for this reference and a nonempty events map"
        )
    results = {}
    for kind, spec in labels["events"].items():
        if (
            kind not in KINDS
            or not isinstance(spec, dict)
            or set(spec) != {"starts_s", "tolerance_s"}
        ):
            raise ValueError("unknown event kind or invalid label format")
        starts, tolerance = spec["starts_s"], spec["tolerance_s"]
        if (
            not number(tolerance, 0, duration)
            or not isinstance(starts, list)
            or any(not number(s) or s >= duration for s in starts)
            or len(starts) != len(set(starts))
        ):
            raise ValueError(
                f"invalid tolerance or duplicate/out-of-range labels for {kind}"
            )
        predictions = [e["start_s"] for e in records["events"] if e["kind"] == kind]
        results[kind] = match(predictions, starts, tolerance)

    def total(key):
        return sum(row[key] for row in results.values())

    hits = total("matched")
    return {
        "version": 1,
        "passed": not (total("missed") or total("extra")),
        "total": counts(hits, hits + total("extra"), hits + total("missed")),
        "events": results,
    }


def evaluate(folder, labels):
    records = json.loads((folder / "timeline.json").read_text())
    validate(records)
    if records["run"]["scope"] != "whole" or "skill" not in records:
        raise ValueError("evaluation requires a whole-video analysis")
    skills = list((folder / "skill").glob("rea-edit-*"))
    if len(skills) != 1:
        raise ValueError("expected exactly one whole-video skill")
    style = check_skill(skills[0])
    if any(style[key] != records[key] for key in ("skill", "rules")):
        raise ValueError("exported skill disagrees with the timeline")
    return score(records, json.loads(labels.read_text()))
