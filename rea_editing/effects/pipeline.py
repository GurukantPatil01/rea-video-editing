"""From a source time to one independently verified effect skill."""

import json
import tempfile
from pathlib import Path

from ..records import validate
from ..skill import export_skill
from .detect import candidates, choose, collect
from .portable import build, projection
from .source import Video, prior_records, region_box
from .viewer import write_report


def _records(video, item, rows, style):
    records = {
        "version": 1,
        "run": video.run,
        "events": [],
        "evidence": [],
        "rules": style["rules"],
        "skill": style["skill"],
    }
    if item is None:
        return records
    refs = []
    for i in range(item.start, item.stop):
        row = rows[i]
        if item.kind == "title":
            values = {"width_px": row["box"]["width_px"]}
        elif item.kind == "cut":
            values = {"changed_fraction": row["change"]}
        elif item.kind == "fade":
            values = {"luma": row["luma"]}
        else:
            values = {coord: row["box"][coord] for coord in ("cx", "cy")}
        for unit, value in values.items():
            key = f"{item.id}-{i}-{unit}"
            refs.append(key)
            records["evidence"].append(
                {
                    "id": key,
                    "status": "measured",
                    "method": "Decoded frame measurement",
                    "unit": unit,
                    "value": value,
                    "source": f"frames/{i:08d}.jpg",
                    "time_s": row["time_s"],
                    "pts": row["pts"],
                    "frame": i,
                }
            )
    records["events"].append(
        {
            "id": item.id,
            "kind": item.kind + "_candidate",
            "track": "picture" if item.kind in ("cut", "fade") else "overlay",
            "start_s": video.time(item.start),
            "end_s": video.time(item.stop),
            "evidence_ids": refs,
        }
    )
    return records


def _compare(prior, item, region):
    if (
        not prior
        or not item
        or region != (0.0, 0.0, 1.0, 1.0)
        or item.kind not in ("title", "cut")
    ):
        return None
    points = {p["id"]: p for p in prior["evidence"]}
    checks = []
    for event in prior["events"]:
        if item.kind == "title" and event["kind"] == "title_pop_candidate":
            roles = {role: points.get(f"{event['id']}-{role}") for role in item.marks}
        elif item.kind == "cut" and event["kind"] == "shot":
            roles = {"cut": points.get(f"{event['id']}-start")}
        else:
            continue
        if all(roles.values()):
            checks.append(
                max(abs(p["frame"] - item.marks[role]) for role, p in roles.items())
            )
    return min(checks, default=None)


def extract(source, output, *, at=None, span=None, hint=None, region=None, reuse=None):
    if output.exists():
        raise ValueError("output already exists. Choose a new directory")
    region = region_box(region)
    video = Video.inspect(source)
    first, stop, request = video.bounds(at, span)
    prior = prior_records(reuse, video)
    rows, lines = collect(video, first, stop, region, prior)
    found = candidates(rows, lines, video)
    item, issue = choose(found, first, stop, hint)
    comparison = _compare(prior, item, region)
    warnings = [issue] if issue else []
    if video.end_estimated:
        warnings.append(
            "Final frame duration unavailable. Only its end time was estimated from the preceding frame interval."
        )
    if item and not item.exit_seen:
        warnings.append(
            "An effect boundary reaches the source edge. Its complete duration is uncertain."
        )
    if comparison is not None and comparison > 1:
        warnings.append(
            "M1 and measured timing differ by more than one frame. Review the evidence."
        )
    a = max(min(rows), min(first, item.start if item else first) - 3)
    b = min(max(rows) + 1, max(stop, item.stop if item else stop) + 3)
    details = []
    for c in found:
        if c.matches(first, stop) or (item and c.matches(item.start, item.stop)):
            details.append(
                {
                    "kind": c.kind,
                    "id": c.id,
                    "start": c.start,
                    "stop": c.stop,
                    "marks": c.marks,
                    "exit_seen": c.exit_seen,
                    "selected": c == item,
                }
            )
    if item and len(details) > 1:
        warnings.append(
            "Other candidates overlap the selection. Only the chosen effect enters the skill."
        )
    style = build(projection(item, rows, video))
    records = _records(video, item, rows, style)
    validate(records)
    manifest = {
        "version": 1,
        "run": video.run,
        "request": request,
        "region": region,
        "selected": item.id if item else None,
        "candidates": details,
        "status": "limited" if not item else "review" if warnings else "ready",
        "warnings": warnings,
        "reused_m1": prior is not None,
        "max_landmark_delta_frames": comparison,
        "selection_frames": [first, stop],
        "inspection_frames": [a, b],
        "search_frames": [min(rows), max(rows) + 1],
        "final_duration_estimated": video.end_estimated,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        root = Path(temp) / "result"
        root.mkdir()
        for name, data in (
            ("timeline", records),
            ("manifest", manifest),
            ("frames", [rows[i] for i in range(a, b)]),
        ):
            (root / f"{name}.json").write_text(
                json.dumps(data, indent=2, allow_nan=False) + "\n"
            )
        write_report(root, video, manifest, style, rows, item)
        folder = export_skill(root / "skill", style).relative_to(root)
        root.rename(output)
    return output / folder, manifest
