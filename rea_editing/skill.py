"""Build a portable skill from a strictly numeric projection of the private records."""

import hashlib
import json
from pathlib import Path
from statistics import median

ROLES = ("start", "peak", "settle")
UNKNOWN = "Original font family and easing preset — insufficient evidence."
EMPTY = "No supported centered title overshoot was measured. Do not assume this technique is present."
TRIGGER = "Use when a short, centered title first appears against a plain, high-contrast background."


def examples(records):
    by_id = {point["id"]: point for point in records["evidence"]}
    result = []
    for event in records["events"]:
        if event["kind"] != "title_pop_candidate":
            continue
        sample = {}
        for role in ROLES:
            point = by_id[f"{event['id']}-{role}"]
            sample[role] = {
                "frame": point["frame"],
                "time_s": point["time_s"],
                "width_px": point["value"],
            }
        result.append(sample)
    return result


def _validate_examples(samples):
    if type(samples) is not list:
        raise ValueError("expected a list of title observations")
    last_frame = last_time = -1
    for sample in samples:
        if not isinstance(sample, dict) or set(sample) != set(ROLES):
            raise ValueError("invalid title landmarks")
        for role in ROLES:
            p = sample[role]
            if not isinstance(p, dict) or set(p) != {"frame", "width_px", "time_s"}:
                raise ValueError("unexpected fields in landmark")
            frame, width, time = p["frame"], p["width_px"], p["time_s"]
            if (
                type(frame) is not int
                or frame < 0
                or frame <= last_frame
                or type(width) is not int
                or not 0 < width <= 100000
                or type(time) not in (float, int)
                or not 0 <= time < 1e9
                or time <= last_time
            ):
                raise ValueError("invalid or unordered landmark")
            last_frame, last_time = frame, time
        if (
            not sample["start"]["width_px"]
            < sample["settle"]["width_px"]
            < sample["peak"]["width_px"]
        ):
            raise ValueError("invalid title overshoot")


def profile(sample):
    start, peak, settle = (sample[r] for r in ROLES)
    return (
        start["width_px"] / settle["width_px"],
        peak["width_px"] / settle["width_px"],
        peak["time_s"] - start["time_s"],
        settle["time_s"] - start["time_s"],
    )


def _similar(a, b):
    # Match normalized geometry and timing, not the source text or absolute frame numbers.
    return all(
        abs(x - y) <= limit
        for x, y, limit in zip(
            profile(a), profile(b), (0.05, 0.04, 0.045, 0.045), strict=True
        )
    )


def _rule(group):
    start, peak, up, total = (
        median(column) for column in zip(*(profile(s) for s in group), strict=True)
    )
    ids = [f"title-{sample['start']['frame']:06d}" for sample in group]
    return {
        "id": "pop-" + ids[0],
        "scope": "recurring" if len(ids) > 1 else "isolated",
        "event_ids": ids,
        "trigger": TRIGGER,
        "action": f"Scale around the center from {start:.1%} to {peak:.1%} of the final width, then settle at 100%. Preserve the aspect ratio.",
        "timing": f"Start on the title cue. Reach the peak at +{up * 1000:.1f} ms and settle at +{total * 1000:.1f} ms. Hold the final size while the title remains visible.",
        "exceptions": [
            "Skip continuous subtitles, busy backgrounds and titles already on screen."
        ],
        "verify": "Check the three widths and the timing. Keep the widest state inside the safe area.",
    }


PROFILE = {
    "median_shot_s": "Median picture interval (s)",
    "camera_scale": "Mean apparent scale ratio across motion intervals",
    "text_height_fraction": "Mean OCR line height as a frame fraction",
    "cuts": "Abrupt cut candidates",
    "fades": "Fade candidates",
    "wipes": "Wipe candidates",
    "cutaways": "Possible B-roll inserts",
    "translations": "Graphic translations",
    "luma": "Mean shot brightness on a 0–255 scale",
    "saturation": "Mean shot saturation on a 0–1 scale",
    "transients": "Short sound onsets",
    "peak_dbfs": "Mix peak in dBFS",
}


def build_style(samples, study=None):
    _validate_examples(samples)
    groups = []
    for sample in samples:
        for group in groups:
            if all(_similar(sample, other) for other in group):
                group.append(sample)
                break
        else:
            groups.append([sample])
    rules = [_rule(group) for group in groups]
    digest = hashlib.sha256(json.dumps(samples, sort_keys=True).encode()).hexdigest()[
        :10
    ]
    skill = {
        "name": f"rea-title-pop-{digest}" if rules else "rea-limited-review",
        "description": "Apply a measured scale overshoot to a centered title entrance."
        if rules
        else "Review limitations when no title entrance can be established.",
        "rule_ids": [rule["id"] for rule in rules],
        "limitations": [
            UNKNOWN,
            "Title identity is inferred from visible shapes. The trigger is an editing recommendation.",
        ]
        if rules
        else [EMPTY, UNKNOWN],
    }
    style = {"version": 1, "skill": skill, "rules": rules, "observations": samples}
    if study is not None:
        if (
            not isinstance(study, dict)
            or set(study) != set(PROFILE)
            or any(
                v is not None and (type(v) not in (float, int) or not -1e6 < v < 1e6)
                for v in study.values()
            )
        ):
            raise ValueError("invalid numeric study")
        style["reference_profile"] = {key: study[key] for key in PROFILE}
        tag = hashlib.sha256(json.dumps(style, sort_keys=True).encode()).hexdigest()[
            :10
        ]
        skill["name"] = f"rea-study-{tag}"
        skill["description"] = (
            "Review measured editing characteristics and apply any supported title rules."
        )
    return style


def _files(style):
    if style.get("version") == 2 and "effect" not in style:
        from .style.portable import files

        return files(style)

    if "effect" in style:
        from .effects.portable import files

        return files(style)
    skill = style["skill"]
    lines = [
        "---",
        f"name: {skill['name']}",
        f"description: {skill['description']}",
        "---",
        "",
        "# Centered title entrance" if style["rules"] else "# Limited analysis",
        "",
    ]
    if "reference_profile" in style:
        lines[-2] = "# Editing reference"
    editor = [
        "# Applying the motion",
        "",
        "Choose the final title size for the new layout. Use the new title cue as time zero. Source times in style.json are evidence only.",
        "",
    ]
    for i, rule in enumerate(style["rules"], 1):
        count = len(rule["event_ids"])
        lines.extend(
            [
                f"## Motion {i} · {rule['scope']}",
                "",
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
                f"Based on {count} observed entrance{'s' if count != 1 else ''}. "
                + (
                    "Treat this as an optional one-off."
                    if count == 1
                    else "Use selectively on matching title cards."
                ),
                "",
            ]
        )
        samples = [
            s
            for s in style["observations"]
            if f"title-{s['start']['frame']:06d}" in rule["event_ids"]
        ]
        a, b, peak, settle = (
            median(x) for x in zip(*(profile(s) for s in samples), strict=True)
        )
        editor.extend(
            [
                f"## Motion {i}",
                "",
                "### Remotion",
                "",
                "Import interpolate, useCurrentFrame and useVideoConfig from remotion. Inside a Sequence that starts on the new title cue, use the local frame.",
                "",
                "~~~tsx",
                "const frame = useCurrentFrame()",
                "const { fps } = useVideoConfig()",
                f"const peak = Math.max(1, Math.round({peak:.6f} * fps))",
                f"const settle = Math.max(peak + 1, Math.round({settle:.6f} * fps))",
                f"const scale = interpolate(frame, [0, peak, settle], [{a:.5f}, {b:.5f}, 1], {{",
                "  extrapolateLeft: 'clamp', extrapolateRight: 'clamp',",
                "})",
                "~~~",
                "",
                "Apply scale to the title only, with a centered transform origin. Linear interpolation is an implementation choice.",
                "",
                "### Other web editors",
                "",
                f"Set scale keyframes at 0 ms, {peak * 1000:.1f} ms and {settle * 1000:.1f} ms. Use {a:.1%}, {b:.1%} and 100%. Hold the final keyframe.",
                "",
            ]
        )
    lines.extend(
        [
            "## Limits",
            "",
            *skill["limitations"],
            "",
            "[Measurements and rules](style.json)",
        ]
    )
    if "reference_profile" in style:
        lines.extend(
            [
                "",
                "## Reference measurements",
                "",
                "Use as context only. Counts describe candidates in one reference. A zero means the detector found none.",
                "",
                "| Observation | Value |",
                "| --- | --- |",
            ]
        )
        for key, label in PROFILE.items():
            value = style["reference_profile"][key]
            lines.append(
                f"| {label} | {value if value is not None else 'insufficient evidence'} |"
            )
        lines.append("")
    files = {}
    if style["rules"]:
        lines.append("[Remotion and web editor guide](references/editors.md)")
        files["references/editors.md"] = "\n".join(editor)
    files["SKILL.md"] = "\n".join(lines) + "\n"
    files["style.json"] = (
        json.dumps(style, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    )
    return files


def check_skill(folder: Path):
    """Only the moved folder is needed. Rebuild from numeric facts to detect stray content."""
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("expected a standalone skill directory")
    entries = set()
    for path in folder.rglob("*"):
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise ValueError("unexpected linked or special file in skill")
        entries.add(path.relative_to(folder).as_posix())
    raw = json.loads((folder / "style.json").read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not ("effect" in raw or "observations" in raw):
        raise ValueError("invalid style.json")
    if "effect" in raw:
        from .effects.portable import build

        style = build(raw["effect"])
    elif raw.get("version") == 2:
        from .style.portable import build

        style = build(
            raw.get("observations"), raw.get("reference_profile"), raw.get("reference")
        )
    else:
        style = build_style(raw.get("observations"), raw.get("reference_profile"))
    files = _files(style)
    expected = set(files)
    if style["rules"]:
        expected.add("references")
    if entries != expected or folder.name != style["skill"]["name"]:
        raise ValueError("unexpected skill name or file list")
    for name, content in files.items():
        if (folder / name).read_text(encoding="utf-8") != content:
            raise ValueError(f"unexpected content in {name}")
    return style


def export_skill(root, style):
    folder = root / style["skill"]["name"]
    folder.mkdir(parents=True, exist_ok=False)
    for name, content in _files(style).items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    check_skill(folder)
    return folder
