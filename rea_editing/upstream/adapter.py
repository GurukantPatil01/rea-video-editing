"""Validate the public VIDEO.md format before reading revision-specific detail."""

import hashlib
import json
import math
import subprocess
from bisect import bisect_left
from pathlib import Path

import videomd
import yaml

from ..media import timestamps
from ..records import validate


class PackageError(ValueError):
    """The package cannot be safely matched to this video or contract."""


def _number(value):
    if type(value) not in (float, int) or not math.isfinite(value):
        raise PackageError("invalid numeric field")
    return value


def _read(root: Path, source: Path, revision: str | None, clock):
    errors = videomd.check(root)
    if errors:
        raise PackageError(f"invalid VIDEO.md package: {errors[0]}")
    package = videomd.read(root)
    card = package["card"]
    raw = json.loads((root / "breakdown.json").read_text(encoding="utf-8"))
    if raw["schema"] != "rea_video.breakdown.v1" or raw["tool"]["name"] != "rea-video":
        raise PackageError("unsupported REA Video breakdown schema or producer")
    meta = raw["source"]
    with source.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != meta["sha256"] or digest != card["source"]["sha256"]:
        raise PackageError(
            "source hash mismatch between MP4, VIDEO.md and breakdown.json"
        )

    base, pts, times = clock or timestamps(source)
    duration = _number(meta["duration"])
    if abs(duration - card["source"]["duration"]) > videomd.TIME_TOLERANCE:
        raise PackageError("source durations disagree")
    if duration <= times[-1]:
        raise PackageError("duration does not cover final source frame")
    packaging = raw.get("packaging") or {}
    run = {
        "sha256": digest,
        "duration_s": duration,
        "revision": revision,
        "scope": "whole",
        "audio_stream": meta["has_audio"],
        "ocr": raw.get("analysis", {}).get("ocr"),
        "packaging": "text_cues" in packaging,
        "time_base": base,
        "frames": len(pts),
    }
    records = {"version": 1, "run": run, "evidence": [], "events": [], "rules": []}

    def evidence(key, frame, path, method, status, value, unit, **extra):
        records["evidence"].append(
            dict(
                id=key,
                frame=frame,
                pts=pts[frame],
                time_s=times[frame],
                source="breakdown.json#" + path,
                method=method,
                status=status,
                value=value,
                unit=unit,
                **extra,
            )
        )
        return key

    previous = 0
    if not raw["shots"] or len(raw["shots"]) != len(package["timeline"]):
        raise PackageError("inconsistent shot count")
    for i, (shot, row) in enumerate(
        zip(raw["shots"], package["timeline"], strict=True)
    ):
        first, stop = shot["start_frame"], shot["end_frame"]
        if (
            type(first) is not int
            or type(stop) is not int
            or not previous == first < stop <= len(pts)
        ):
            raise PackageError(f"shot {i + 1}: invalid or discontinuous frame range")
        previous = stop
        start = times[first]
        end = times[stop] if stop < len(pts) else duration
        if shot["index"] != row["shot"]:
            raise PackageError(f"shot {i + 1}: index mismatch")
        for field, actual in (("start", start), ("end", end)):
            if (
                abs(_number(shot[field]) - row[field]) > videomd.TIME_TOLERANCE
                or abs(shot[field] - actual) > 0.0011
            ):
                raise PackageError(
                    f"shot {i + 1}: {field} disagrees with timeline or presentation timestamps"
                )

        key = f"shot-{row['shot']}"
        refs = [
            evidence(
                f"{key}-start",
                first,
                f"/shots/{i}/start_frame",
                "REA boundary located by ffprobe PTS",
                "measured",
                first,
                "frame",
            )
        ]
        if i:
            label = shot.get("transition_in")
            known = isinstance(label, str) and label.strip().lower() not in (
                "",
                "unknown",
                "start",
            )
            refs.append(
                evidence(
                    f"{key}-transition",
                    first,
                    f"/shots/{i}/transition_in",
                    "REA transition classifier",
                    "inferred" if known else "insufficient evidence",
                    label if known else None,
                    "label",
                    **({} if known else {"reason": "no usable transition label"}),
                )
            )
        records["events"].append(
            {
                "id": key,
                "track": "picture",
                "kind": "shot",
                "start_s": start,
                "end_s": end,
                "evidence_ids": refs,
            }
        )
    if previous != len(pts):
        raise PackageError("shot intervals do not cover the source")

    # OCR cues can cross cuts. Preserve their estimated span and never infer
    # how many times a graphic appeared from these records alone.
    cues = packaging.get("text_cues", [])
    if not isinstance(cues, list):
        raise PackageError("packaging.text_cues must be an array")
    for i, cue in enumerate(cues):
        start, end = _number(cue["t0"]), _number(cue["t1"])
        first = bisect_left(times, start)
        if first == len(pts) or times[first] >= end:
            raise PackageError(f"text cue {i + 1} contains no source frame")
        key = f"text-{i + 1}"
        ref = evidence(
            f"{key}-candidate",
            first,
            f"/packaging/text_cues/{i}",
            "REA text cue",
            "inferred",
            "text",
            "label",
        )
        records["events"].append(
            {
                "id": key,
                "track": "overlay",
                "kind": "text_candidate",
                "start_s": start,
                "end_s": end,
                "evidence_ids": [ref],
            }
        )
    validate(records)
    return records


def read_package(
    root: Path, source: Path, *, revision: str | None = None, clock=None
) -> dict:
    """For existing packages the exact generator revision may be unknown."""
    try:
        return _read(root, source, revision, clock)
    except PackageError:
        raise
    except subprocess.CalledProcessError as exc:
        raise PackageError(f"ffprobe failed: {exc.stderr.strip()}") from exc
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        IndexError,
        OverflowError,
        ZeroDivisionError,
        yaml.YAMLError,
    ) as exc:
        raise PackageError(f"invalid or inaccessible package/source: {exc}") from exc


def analysis_inputs(root):
    """Expose optional structured observations. Do not pass OCR text or report prose."""
    raw = json.loads((root / "breakdown.json").read_text(encoding="utf-8"))
    pack = raw.get("packaging") or {}
    cues = []
    for cue in pack.get("text_cues") or []:
        style = cue.get("style") or {}
        cues.append(
            {
                "start": cue["t0"],
                "end": cue["t1"],
                "box": cue.get("bbox_median") or cue.get("bbox"),
                "height": cue.get("line_h"),
                "lines": cue.get("n_lines"),
                "embedded": bool(cue.get("part_of_picture")),
                "kind": cue.get("kind"),
                "entry": (cue.get("anim_in") or {}).get("kind"),
                "highlight": bool(
                    style.get("highlight") or style.get("highlight_name")
                ),
                "fill": style.get("fill"),
                "stroke": style.get("stroke"),
                "weight": style.get("weight"),
            }
        )
    audio = raw.get("audio") or {}
    music = audio.get("music") or {}
    return {
        "cues": cues,
        "stickers": [
            {k: s.get(k) for k in ("t0", "t1", "kind", "bbox", "box")}
            for s in pack.get("stickers") or []
        ],
        "voice": (audio.get("voice") or {}).get("segments") or [],
        "beats": music.get("beats") or [],
        "tempo": audio.get("tempo_bpm"),
        "music": music.get("segments") or [],
        "sfx": [e.get("t") for e in (audio.get("sfx") or {}).get("events") or []],
        "shots": [
            {
                "frame": s["start_frame"],
                "end": s["end_frame"],
                "transition": s.get("transition_in"),
                "camera": (s.get("features") or {}).get("camera_track") or {},
                "type": (s.get("base") or {}).get("label"),
                "motion": [
                    {k: e.get(k) for k in ("t0", "t1", "kind", "box", "scale", "slide")}
                    for e in (s.get("motion") or {}).get("events") or []
                ],
            }
            for s in raw["shots"]
        ],
    }
