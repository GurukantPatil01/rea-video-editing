"""Resolve overlay timing independently of shot boundaries."""

import re
from bisect import bisect_left

import numpy as np

from ..effects.detect import _moves
from .picture import inserts


def _box(box):
    if (
        isinstance(box, (tuple, list))
        and len(box) == 4
        and all(type(x) in (float, int) and 0 <= x <= 1 for x in box)
    ):
        return dict(zip(("left", "top", "width", "height"), box, strict=True))
    return {}


def typography(study, frames, bounds, upstream, titles):
    cuts = [study.time(i) for i in bounds[1:-1]]
    cues = upstream["cues"]
    for cue in cues:
        start, end = cue["start"], cue["end"]
        crossed = sum(start < t < end for t in cuts)
        fields = _box(cue["box"])
        fields.update(
            cuts_crossed=crossed,
            embedded_candidate=cue["embedded"],
            highlight_candidate=cue["highlight"],
        )
        for prop, name in [
            ("height", "line_height"),
            ("lines", "lines"),
            ("weight", "stroke_density"),
        ]:
            if type(cue[prop]) in (float, int):
                fields[name] = cue[prop]
        for prop in ("fill", "stroke"):
            if re.fullmatch(r"#[0-9a-fA-F]{6}", str(cue[prop])):
                fields[prop] = cue[prop]
        kind = {
            "subtitle": "subtitle",
            "huazi": "styled text",
            "title": "title",
            "label": "label",
        }.get(cue["kind"], "text")
        if cue["entry"] in {"pop", "slide", "fade", "cut", "typewriter"}:
            fields["entry"] = cue["entry"]
        description = f"OCR {kind} candidate"
        if "line_height" in fields:
            description += f" · height {fields['line_height']:.1%}"
        if crossed:
            description += f" · crosses {crossed} cut" + ("s" if crossed != 1 else "")
        study.add(
            "typography",
            "text_style",
            start,
            end,
            description,
            fields,
            track="overlay",
            status="inferred",
            method="REA OCR grouping and style estimates",
            review="Verify continuity across cuts and distinguish scene text from an added caption.",
        )
    for event in titles:
        first = study.frame(event["start_s"])
        band = frames.lines[first]
        study.add(
            "typography",
            "title_geometry",
            event["start_s"],
            event["end_s"],
            f"Centered glyph band · {band.height} px visible height on entrance",
            {
                "initial_height_px": band.height,
                "initial_width_px": band.width,
                "initial_height": round(band.height / frames.size[1], 6),
                "initial_width": round(band.width / frames.size[0], 6),
            },
            track="overlay",
            method="Connected components of contrasting shapes",
        )
    study.cover(
        "typography",
        f"{len(cues)} OCR groups and {len(titles)} geometric title entrances.",
        ("OCR is off or unavailable. " if not study.records["run"]["ocr"] else "")
        + "Text identity and exact font settings require review. Overlapping text groups and title motion are separate observations.",
    )


def graphics(study, frames, upstream, titles):
    for event in titles:
        first = study.frame(event["start_s"])
        last = bisect_left(study.times, event["end_s"])
        widths = [f.width for f in frames.lines[first:last]]
        study.add(
            "graphics",
            "title_animation",
            event["start_s"],
            event["end_s"],
            f"Title expands {widths[0]} → {max(widths)} px and settles at {widths[-1]} px",
            {
                "initial_width_px": widths[0],
                "peak_width_px": max(widths),
                "final_width_px": widths[-1],
            },
            method="Per-frame glyph bounds",
            track="overlay",
        )
    moves = list(_moves(frames.rows))
    for move in moves:
        a, b = move.start, move.stop - 1
        x, y = frames.rows[a]["box"], frames.rows[b]["box"]
        study.add(
            "graphics",
            "graphic_translation",
            study.time(a),
            study.time(b + 1),
            f"Object moves from ({x['cx']:.0%}, {x['cy']:.0%}) to ({y['cx']:.0%}, {y['cy']:.0%})",
            {
                "initial_x": x["cx"],
                "initial_y": x["cy"],
                "final_x": y["cx"],
                "final_y": y["cy"],
                "arrival_s": study.time(b),
            },
            method="Centroid path of a high-contrast silhouette",
            track="overlay",
            status="inferred",
            review="Is this a separate graphic, subject movement or camera motion?",
        )
    # Retain upstream reveals as review candidates without counting every label as a graphic.
    known = [
        (x["start_s"], x["end_s"])
        for x in study.findings
        if x["area"] in ("typography", "graphics")
    ]
    reveals = 0
    for shot in upstream["shots"]:
        if shot["type"] == "still_motion":
            continue
        for event in shot["motion"]:
            box = _box(event["box"])
            if (
                not box
                or event["kind"] not in {"appear", "disappear", "change"}
                or box["width"] * box["height"] > 0.55
            ):
                continue
            a, b = event["t0"], event["t1"]
            if (
                a is None
                or b is None
                or any(a < end and b > start for start, end in known)
            ):
                continue
            if study.add(
                "graphics",
                "region_change",
                a,
                b,
                "Local reveal or graphic change candidate",
                box,
                method="REA region motion",
                status="inferred",
                track="overlay",
                review="Is this a diagram reveal, moving footage or an overlay?",
            ):
                reveals += 1
    study.cover(
        "graphics",
        f"Title animations · {len(titles)}. Moving shapes · {len(moves)}. Other changes · {reveals}.",
        "Source layers and original keyframe curves cannot be recovered reliably from a flattened image.",
    )


def flat_panel(study, frames, box, a, b):
    """Require spatial detail in at least one interior sample before suggesting PiP."""
    for portion in (0.25, 0.5, 0.75):
        thumb = frames.thumbs[study.frame(a + (b - a) * portion)]
        h, w = thumb.shape[:2]
        x, y = box["left"], box["top"]
        patch = thumb[
            round(y * h) : round((y + box["height"]) * h),
            round(x * w) : round((x + box["width"]) * w),
        ]
        if patch.size and np.ptp(patch, axis=(0, 1)).max() > 10:
            return False
    return True


def layout(study, frames, bounds, upstream):
    count = inserts(study, frames, bounds)
    panels = 0
    for sticker in upstream["stickers"]:
        box = _box(sticker["bbox"] or sticker["box"])
        a, b = sticker["t0"], sticker["t1"]
        if not box or a is None or b is None:
            continue
        area = box["width"] * box["height"]
        panel = area >= 0.04 and area < 0.65
        flat = panel and flat_panel(study, frames, box, a, b)
        if flat:
            box["flat_region"] = True
        if study.add(
            "broll",
            "panel_candidate" if panel else "sticker_candidate",
            a,
            b,
            "Flat region · insufficient evidence for inset"
            if flat
            else "Possible inset picture"
            if panel
            else "Small overlay candidate",
            box,
            track="overlay",
            method="REA persistent overlay bounds and interior samples",
            status="inferred",
            review="Check whether this is an inset video, a fixed layout or a sticker.",
        ):
            panels += 1
    study.cover(
        "broll",
        f"Possible cutaways · {count}. Insets or stickers · {panels}.",
        "Visual similarity suggests a cutaway. Review the subject and narration to establish its role.",
    )
