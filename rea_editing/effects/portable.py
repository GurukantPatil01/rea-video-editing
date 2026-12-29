"""Generate a single isolated effect. Only validated measurements enter instructions."""

import hashlib
import json

from ..skill import build_style

NAMES = {
    "title": "title overshoot",
    "move": "graphic translation",
    "cut": "abrupt cut",
    "fade": "brightness fade",
    "unknown": "limited review",
}


def projection(item, rows, video):
    if item is None:
        return {"kind": "unknown", "samples": []}
    samples = []
    for i in range(item.start, item.stop):
        row = rows[i]
        box = row["box"]
        sample = [i, row["time_s"]]
        if item.kind == "title":
            sample.append(box["width_px"])
        elif item.kind == "move":
            sample.extend([box["cx"], box["cy"]])
        elif item.kind == "fade":
            sample.append(row["luma"])
        elif item.kind == "cut":
            sample.append(row["change"])
        samples.append(sample)
    return {
        "kind": item.kind,
        "samples": samples,
        "marks": item.marks,
        "exit_seen": item.exit_seen,
        "end_s": video.time(item.stop),
    }


def _validate(data):
    if not isinstance(data, dict) or data.get("kind") not in tuple(NAMES):
        raise ValueError("unrecognized effect")
    kind = data["kind"]
    if kind == "unknown":
        if data != {"kind": "unknown", "samples": []}:
            raise ValueError("invalid limited skill")
        return
    if (
        set(data) != {"kind", "samples", "marks", "exit_seen", "end_s"}
        or type(data["exit_seen"]) is not bool
    ):
        raise ValueError("invalid effect metadata")
    samples = data["samples"]
    if not isinstance(samples, list) or not samples:
        raise ValueError("effect observations missing")
    prev = -1
    for index, row in enumerate(samples):
        if (
            not isinstance(row, list)
            or len(row) != (4 if kind == "move" else 3)
            or not all(type(x) in (int, float) and 0 <= x < 1e10 for x in row)
            or type(row[0]) is not int
            or row[0] != samples[0][0] + index
            or row[1] <= prev
        ):
            raise ValueError("invalid effect samples")
        if (
            kind == "title"
            and (type(row[2]) is not int or row[2] == 0)
            or kind == "move"
            and max(row[2:]) > 1
            or kind == "fade"
            and row[2] > 255
            or kind == "cut"
            and not 0.7 < row[2] <= 1
        ):
            raise ValueError("invalid effect measurements")
        prev = row[1]
    first, last = samples[0][0], samples[-1][0]
    marks = data["marks"]
    if (
        not isinstance(marks, dict)
        or not all(type(i) is int for i in marks.values())
        or type(data["end_s"]) not in (int, float)
        or not prev < data["end_s"] < 1e10
    ):
        raise ValueError("invalid effect bounds")
    if kind == "title":
        if (
            set(marks) != {"start", "peak", "settle"}
            or first != marks["start"]
            or not first < marks["peak"] < marks["settle"] <= last
        ):
            raise ValueError("invalid title landmarks")
    elif kind == "cut":
        if (
            len(samples) != 1
            or first < 1
            or marks != {"before": first - 1, "cut": first}
        ):
            raise ValueError("invalid cut landmarks")
    elif first == last or marks != {
        "start": first,
        ("end" if kind == "fade" else "arrival"): last,
    }:
        raise ValueError("invalid motion landmarks")


def _describe(data):
    kind = data["kind"]
    samples = data["samples"]
    first, t0 = samples[0][:2]
    duration = (samples[-1][1] - t0) * 1000
    marks = data["marks"]
    if kind == "title":
        example = {}
        for role, frame in marks.items():
            i, t, width = samples[frame - first]
            example[role] = {"frame": i, "time_s": t, "width_px": width}
        rule = build_style([example])["rules"][0]
        if data["exit_seen"]:
            rule["timing"] += (
                f" The band disappeared at +{(data['end_s'] - t0) * 1000:.1f} ms. Adapt the hold to the new copy."
            )
        return rule, [
            "Font family, original easing and layer opacity — insufficient evidence.",
            "Text identity is inferred from the shape of the visible band.",
        ]
    if kind == "move":
        a, b = samples[0][2:], samples[-1][2:]
        trigger = "Use for a single moving graphic on a clear field."
        action = f"Move the center from ({a[0]:.1%}, {a[1]:.1%}) to ({b[0]:.1%}, {b[1]:.1%}) of the canvas."
        timing = f"Allow {duration:.1f} ms for travel. Follow the measured center coordinates."
        verify = "Check the path and endpoints against the new layout."
        limits = [
            "Original easing and whether the movement was added in post — insufficient evidence."
        ]
    elif kind == "cut":
        trigger = "Use on a deliberate change between two distinct shots."
        action = "Switch the full picture on a single frame without a blend."
        timing = "End the outgoing picture at the incoming picture's first frame."
        verify = "Step across the edit. The incoming picture should replace the outgoing one in one frame."
        limits = [
            "This is a candidate based on abrupt image change. A flash or exposure change can look similar."
        ]
    else:
        light, dark = samples[0][2], samples[-1][2]
        trigger = "Use for a transition between a visible picture and near-black."
        action = "Fade " + ("toward black." if light > dark else "up from black.")
        timing = f"Match the brightness ramp over {duration:.1f} ms."
        verify = "Compare the start, midpoint and end brightness."
        limits = [
            "Actual layer opacity — insufficient evidence. The exported curve approximates measured luma."
        ]
    key = f"{kind}-{first:06d}"
    return {
        "id": "effect-" + key,
        "trigger": trigger,
        "scope": "isolated",
        "action": action,
        "timing": timing,
        "exceptions": ["Skip when the new content has no corresponding visual cue."],
        "verify": verify,
        "event_ids": [key],
    }, limits


def build(data):
    _validate(data)
    kind = data["kind"]
    rules = []
    if kind == "unknown":
        limits = [
            "Insufficient evidence for a single supported effect. Do not apply an assumed edit."
        ]
    else:
        rule, limits = _describe(data)
        rules = [rule]
        if not data["exit_seen"]:
            limits.append(
                "Unresolved boundary — insufficient evidence beyond the measured interval."
            )
    digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:10]
    name = f"rea-effect-{kind}-{digest}"
    skill = {
        "name": name,
        "description": f"Adapt one measured {NAMES[kind]} to a new edit."
        if rules
        else "Review an inconclusive effect selection.",
        "rule_ids": [r["id"] for r in rules],
        "limitations": limits,
    }
    return {"version": 1, "skill": skill, "rules": rules, "effect": data}


def _guide(data):
    rows = data["samples"]
    kind = data["kind"]
    if kind == "cut":
        return """# Cut placement

In Remotion, end the outgoing Sequence at the first local frame of the incoming Sequence. In a web editor, snap the two clip edges to the same timeline position. Inspect both adjacent frames and keep the audio decision independent.
"""
    if kind == "title":
        rows = rows[: data["marks"]["settle"] - rows[0][0] + 1]
        channels = {"scale": [round(r[2] / rows[-1][2], 6) for r in rows]}
        apply = "Apply scale to the title around its center. Hold the last value until the copy should leave."
    elif kind == "fade":
        low = min(row[2] for row in rows)
        high = max(row[2] for row in rows)
        if high == low:
            raise ValueError("constant brightness curve")
        channels = {
            "blackOverlayOpacity": [
                round((high - r[2]) / (high - low), 6) for r in rows
            ]
        }
        apply = "Use blackOverlayOpacity on a black overlay as an approximation. Check the rendered brightness."
    else:
        channels = {"x": [r[2] for r in rows], "y": [r[3] for r in rows]}
        apply = "Place the graphic center at x times the composition width and y times its height, measured from the upper left."
    times = [round(r[1] - rows[0][1], 9) for r in rows]
    lines = [
        "# Remotion and web editors",
        "",
        apply,
        "",
        "Start a Sequence at the new cue. Import interpolate, useCurrentFrame and useVideoConfig from remotion. Time is in seconds relative to this cue.",
        "",
        "~~~tsx",
        "const t = useCurrentFrame() / useVideoConfig().fps",
        f"const times = {json.dumps(times)}",
        "const clamp = {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'} as const",
    ]
    for name, values in channels.items():
        lines.append(
            f"const {name} = interpolate(t, times, {json.dumps(values)}, clamp)"
        )
    lines += [
        "~~~",
        "",
        "In other web editors place keyframes at the same offsets. Interpolate linearly between samples. The source easing preset is unknown.",
        "",
        "| Offset (ms) | " + " | ".join(channels) + " |",
        "| --- |" + " --- |" * len(channels),
    ]
    for i, t in enumerate(times):
        lines.append(
            f"| {t * 1000:.2f} | "
            + " | ".join(str(v[i]) for v in channels.values())
            + " |"
        )
    return "\n".join(lines) + "\n"


def files(style):
    data, skill = style["effect"], style["skill"]
    lines = [
        "---",
        f"name: {skill['name']}",
        f"description: {skill['description']}",
        "---",
        "",
        "# " + NAMES[data["kind"]].capitalize(),
        "",
    ]
    output = {}
    for rule in style["rules"]:
        lines.extend(
            [
                rule["trigger"],
                "",
                rule["action"],
                "",
                rule["timing"],
                "",
                *rule["exceptions"],
                "",
                rule["verify"],
                "",
                "This example is isolated. Align it to the new content cue.",
                f"Source interval {data['samples'][0][1]:.6f}–{data['end_s']:.6f} s (end exclusive).",
                "",
                "[Remotion and web editor instructions](references/editors.md)",
                "",
            ]
        )
        output["references/editors.md"] = _guide(data)
    lines.extend(
        ["## Limits", "", *skill["limitations"], "", "[Measurements](style.json)", ""]
    )
    output["SKILL.md"] = "\n".join(lines)
    output["style.json"] = (
        json.dumps(style, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    )
    return output
