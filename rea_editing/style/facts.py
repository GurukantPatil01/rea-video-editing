"""The only data allowed to cross from an analysis into a whole-edit skill."""

import re

AREAS = {
    "pacing": "Pacing",
    "camera": "Camera movement",
    "typography": "Typography",
    "transitions": "Transitions",
    "broll": "B-roll and layout",
    "graphics": "Motion graphics",
    "color": "Color and grade",
    "sound": "Sound design",
}

BOX = "left top width height"
# Mandatory fields, then optional fields. No OCR strings, user notes or media paths.
FIELDS = {
    "shot_interval": ("pacing", "frames", ""),
    "global_motion": (
        "camera",
        "scale_ratio shift_x shift_y roll_degrees supported_pairs",
        "",
    ),
    "text_style": ("typography", BOX, "fill stroke cuts_crossed embedded_candidate"),
    "title_geometry": ("typography", "initial_height initial_width", ""),
    "cut_candidate": ("transitions", "change_fraction upstream_cut", ""),
    "fade_candidate": ("transitions", "direction", ""),
    "wipe_candidate": ("transitions", "direction", ""),
    "cutaway_candidate": ("broll", "return_difference insert_difference", ""),
    "panel_candidate": ("broll", BOX, "flat_region"),
    "graphic_translation": (
        "graphics",
        "initial_x initial_y final_x final_y arrival_s",
        "",
    ),
    "rendered_look": ("color", "dominant_rgb luma saturation contrast_p95_p05", ""),
    "transient": ("sound", "voice_overlap visual_offset_ms", ""),
    "speech_gap": ("sound", "duration_s", ""),
    "beat_proximity": ("sound", "beat_offset_ms", ""),
}
USABLE = ("observed", "pending", "confirm")
DECISIONS = (*USABLE, "reject", "uncertain", "conflict")
FRACTIONS = set(
    (
        BOX
        + " initial_x initial_y final_x final_y change_fraction saturation initial_height initial_width"
    ).split()
)


def number(x, lo=0, hi=1e9):
    return type(x) in (float, int) and lo <= x <= hi


def valid_metric(kind, key, value):
    if key in {"fill", "stroke", "dominant_rgb"}:
        return isinstance(value, str) and re.fullmatch(r"#[a-fA-F0-9]{6}", value)
    if key == "direction":
        return value in (
            ("out", "in")
            if kind == "fade_candidate"
            else ("up", "right", "down", "left")
        )
    if key in {"embedded_candidate", "voice_overlap", "upstream_cut", "flat_region"}:
        return type(value) is bool
    if key in {"frames", "cuts_crossed", "supported_pairs"}:
        return type(value) is int and 0 <= value <= 1e9
    if key in FRACTIONS:
        return number(value, 0, 1)
    if key in {"luma", "contrast_p95_p05", "return_difference", "insert_difference"}:
        return number(value, 0, 255)
    if key == "scale_ratio":
        return number(value, 0.01, 100)
    if key in {"shift_x", "shift_y"}:
        return number(value, -10, 10)
    if key in {"visual_offset_ms", "beat_offset_ms", "roll_degrees"}:
        return number(value, -1e9)
    return number(value)


def validate_fact(f, duration):
    if type(f) is not dict or set(f) != {
        "id",
        "kind",
        "start_s",
        "end_s",
        "values",
        "decision",
    }:
        raise ValueError("invalid evidence fields")
    kind, v = f["kind"], f["values"]
    if not isinstance(kind, str) or kind not in FIELDS or not isinstance(v, dict):
        raise ValueError("unknown evidence type")
    area, required, optional = FIELDS[kind]
    if (
        not isinstance(f["id"], str)
        or not re.fullmatch(area + r"-[0-9]{4,10}", f["id"])
        or f["decision"] not in DECISIONS
        or not number(f["start_s"])
        or not number(f["end_s"])
        or not f["start_s"] < f["end_s"] <= duration
        or set(required.split()) - v.keys()
        or v.keys() - (required + " " + optional).split()
        or not all(valid_metric(kind, k, x) for k, x in v.items())
    ):
        raise ValueError("invalid style evidence")
    if "left" in v and (
        min(v["width"], v["height"]) <= 0
        or v["left"] + v["width"] > 1.0001
        or v["top"] + v["height"] > 1.0001
    ):
        raise ValueError("overlay outside picture")
    if "arrival_s" in v and not f["start_s"] < v["arrival_s"] < f["end_s"]:
        raise ValueError("invalid arrival time")


def project(study):
    duration = study["seconds"][-1]["end_s"]
    result = []
    for item in study["findings"]:
        kind = item["kind"]
        if kind not in FIELDS or item["status"] not in ("measured", "inferred"):
            continue
        _, required, optional = FIELDS[kind]
        metrics = item["metrics"]
        values = {
            k: metrics[k] for k in (required + " " + optional).split() if k in metrics
        }
        fact = {k: item[k] for k in ("id", "kind", "start_s", "end_s")}
        fact.update(
            values=values,
            decision="pending"
            if item["review"] or kind == "title_geometry"
            else "observed",
        )
        try:
            validate_fact(fact, duration)
        except ValueError:
            # Missing OCR geometry, partial shot statistics or out-of-frame boxes
            # remain in the private study. They cannot supply render parameters.
            continue
        result.append(fact)
    return {"duration_s": duration, "facts": result}
