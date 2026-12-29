"""Compare independent examples. Keep opportunities and timing anchors auditable."""

from statistics import median

from ..skill import ROLES, _rule, profile
from .facts import AREAS, FIELDS, USABLE, number, validate_fact
from .recipes import recipe


def length(f):
    return f["end_s"] - f["start_s"]


def channels(rgb):
    return tuple(int(rgb[i : i + 2], 16) for i in (1, 3, 5))


def similar(a, b):
    kind = a["kind"]
    if kind != b["kind"]:
        return False
    x, y = a["values"], b["values"]
    if kind in {"cut_candidate", "transient", "beat_proximity"}:
        return abs(a.get("offset", 0) - b.get("offset", 0)) <= 45
    if kind == "rendered_look":
        return (
            max(
                abs(i - j)
                for i, j in zip(
                    channels(x["dominant_rgb"]),
                    channels(y["dominant_rgb"]),
                    strict=True,
                )
            )
            <= 32
            and abs(x["luma"] - y["luma"]) <= 24
            and abs(x["saturation"] - y["saturation"]) <= 0.14
            and abs(x["contrast_p95_p05"] - y["contrast_p95_p05"]) <= 45
        )
    if kind == "text_style":
        return (
            abs(x["top"] - y["top"]) <= 0.045
            and abs(x["left"] + x["width"] / 2 - y["left"] - y["width"] / 2) <= 0.07
            and abs(x["height"] - y["height"]) <= 0.025
            and bool(x.get("cuts_crossed")) == bool(y.get("cuts_crossed"))
            and all(
                (k not in x and k not in y)
                or (
                    k in x
                    and k in y
                    and max(
                        abs(i - j)
                        for i, j in zip(channels(x[k]), channels(y[k]), strict=True)
                    )
                    <= 40
                )
                for k in ("fill", "stroke")
            )
        )
    if kind == "title_geometry":
        return (
            abs(x["initial_height"] - y["initial_height"]) <= 0.02
            and abs(x["initial_width"] - y["initial_width"]) <= 0.1
        )
    if max(length(a), length(b)) > 1.4 * min(length(a), length(b)):
        return False
    if kind == "global_motion":
        return all(
            abs(x[k] - y[k]) <= delta
            for k, delta in [
                ("scale_ratio", 0.06),
                ("shift_x", 0.04),
                ("shift_y", 0.04),
                ("roll_degrees", 2),
            ]
        ) and all(
            (x[k] - origin) * (y[k] - origin) >= 0
            or max(abs(x[k] - origin), abs(y[k] - origin)) < eps
            for k, origin, eps in [
                ("scale_ratio", 1, 0.025),
                ("shift_x", 0, 0.018),
                ("shift_y", 0, 0.018),
                ("roll_degrees", 0, 1.5),
            ]
        )
    if kind in {"panel_candidate", "graphic_translation"}:
        return all(
            abs(x[k] - y[k]) <= 0.06 for k in x if k not in ("arrival_s", "flat_region")
        )
    return x.get("direction") == y.get("direction")


def independent(items):
    """Touching OCR fragments in the same region are one opportunity, not repetitions."""
    result = []
    for f in sorted(items, key=lambda x: x["start_s"]):
        if result:
            prev = result[-1]
            gap = f["start_s"] - prev.get("until", prev["end_s"])
            # Concurrent text boxes or panels in different parts of the image
            # can both be real. Merge only fragments in the same region.
            if f["kind"] in ("text_style", "panel_candidate") and not similar(prev, f):
                result.append(f)
                continue
            if gap < 0 or (
                gap <= 0.12
                and f["kind"]
                in {
                    "text_style",
                    "panel_candidate",
                    "graphic_translation",
                    "global_motion",
                    "title_geometry",
                }
                and similar(prev, f)
            ):
                if f["end_s"] > prev.get("until", prev["end_s"]):
                    result[-1] = {**prev, "until": f["end_s"]}
                continue
        result.append(f)
    return result


def clusters(items):
    groups = []
    for f in items:
        for group in groups:
            if all(similar(f, other) for other in group):
                group.append(f)
                break
        else:
            groups.append([f])
    return sorted(groups, key=len, reverse=True)


def basis(area, kind, group, opportunities, duration, context):
    ids = [f["id"] for f in group]
    anchors = [f["anchor"] for f in group if "anchor" in f]
    matched = set(anchors or ids)
    other = [i for i in opportunities if i not in matched]
    sections = sorted({min(2, int(f["start_s"] * 3 / duration)) for f in group})
    return {
        "area": area,
        "technique": kind,
        "context": context,
        "occurrences": len(ids),
        "opportunities": len(opportunities),
        "counterexample_ids": other,
        "anchor_ids": anchors,
        "thirds": [("first", "middle", "last")[i] for i in sections],
        "pending": sum(f.get("decision") == "pending" for f in group),
        "confirmed": sum(f.get("decision") == "confirm" for f in group),
    }


def compile_rules(base, source):
    if (
        not isinstance(source, dict)
        or set(source) != {"duration_s", "facts"}
        or not number(source["duration_s"])
        or not source["duration_s"]
        or type(source["facts"]) is not list
    ):
        raise ValueError("invalid reference observations")
    duration = source["duration_s"]
    seen = set()
    for f in source["facts"]:
        validate_fact(f, duration)
        if f["id"] in seen:
            raise ValueError("duplicate style evidence")
        seen.add(f["id"])
    withheld = [f for f in source["facts"] if f["decision"] not in USABLE]
    bad_cuts = {f["start_s"] for f in withheld if f["kind"] == "cut_candidate"}
    geometry = [f for f in source["facts"] if f["kind"] == "title_geometry"]
    title_reviews = {f["start_s"]: f["decision"] for f in geometry}
    bad_titles = {t for t, decision in title_reviews.items() if decision not in USABLE}
    available = {}
    for f in source["facts"]:
        if f["decision"] not in USABLE:
            continue
        if f["kind"] in {
            "shot_interval",
            "rendered_look",
            "cutaway_candidate",
            "beat_proximity",
        } and bad_cuts.intersection((f["start_s"], f["end_s"])):
            continue
        if f["kind"] == "text_style" and any(
            f["start_s"] < t < f["end_s"] for t in bad_cuts
        ):
            continue
        if f["values"].get("flat_region") and f["decision"] != "confirm":
            continue
        if f["kind"] == "global_motion" and f["values"]["supported_pairs"] < 2:
            continue
        available.setdefault(f["kind"], []).append(f)

    def items(kind):
        return independent(available.get(kind, []))

    rules = []
    support = {}
    samples = {
        f"title-{s['start']['frame']:06d}": s
        for s in base["observations"]
        if s["start"]["time_s"] not in bad_titles
    }
    for s in samples.values():
        if s["settle"]["time_s"] >= duration:
            raise ValueError("title outside reference")
    for rule in base["rules"]:
        # Refit title ratios after a review removes an occurrence.
        ids = [i for i in rule["event_ids"] if i in samples]
        if not ids:
            continue
        subset = [samples[i] for i in ids]
        new = _rule(subset)
        rules.append(new)
        support[new["id"]] = basis(
            "graphics",
            "title_pop",
            [
                {
                    "id": i,
                    "start_s": samples[i]["start"]["time_s"],
                    "decision": title_reviews.get(samples[i]["start"]["time_s"]),
                }
                for i in ids
            ],
            list(samples),
            duration,
            "centered title entrances",
        )

        support[new["id"]]["parameters"] = dict(
            zip(
                ("start_ratio", "peak_ratio", "peak_s", "settle_s"),
                (
                    round(median(col), 6)
                    for col in zip(*(profile(s) for s in subset), strict=True)
                ),
                strict=True,
            )
        )

    def emit(kind, examples, context, *, minimum=1, anchors=None):
        pool = [x["id"] for x in examples] if anchors is None else list(anchors)
        for group in clusters(examples)[:3]:
            if len(group) < minimum:
                continue
            area = FIELDS[kind][0]
            ids = [f["id"] for f in group]
            key = "use-" + ids[0]
            info = basis(area, kind, group, pool, duration, context)
            params, trigger, action, timing, skip, verify = recipe(kind, group, context)
            rules.append(
                {
                    "id": key,
                    "scope": "recurring" if len(group) > 1 else "isolated",
                    "event_ids": ids,
                    "trigger": trigger,
                    "action": action,
                    "timing": timing,
                    "exceptions": [skip],
                    "verify": verify,
                }
            )
            support[key] = {**info, "parameters": params}

    shots = items("shot_interval")
    if len(shots) >= 3:
        emit("shot_interval", shots, "picture intervals", minimum=2)
    emit("global_motion", items("global_motion"), "global moves")
    titles = items("title_geometry")
    emit("title_geometry", titles, "centered titles")
    text = [
        f
        for f in items("text_style")
        if not any(
            t["start_s"] < f["end_s"]
            and f["start_s"] < t["end_s"]
            and 0.25 < f["values"]["top"] < 0.65
            for t in geometry
        )
    ]
    emit("text_style", text, "text groups")
    cuts = items("cut_candidate")
    changes = cuts + items("wipe_candidate") + items("fade_candidate")
    for k in ("cut_candidate", "fade_candidate", "wipe_candidate"):
        emit(
            k,
            items(k),
            "transition candidates",
            minimum=2 if k == "cut_candidate" else 1,
            anchors=[f["id"] for f in changes],
        )
    for kind, context in [
        ("cutaway_candidate", "possible inserts"),
        ("panel_candidate", "insets"),
        ("graphic_translation", "moving shapes"),
    ]:
        emit(kind, items(kind), context)
    emit("rendered_look", items("rendered_look"), "sampled shots", minimum=2)
    emit("speech_gap", items("speech_gap"), "speech pauses", minimum=2)

    # One onset per unique visual cue. Reject syllables and ambiguous associations.
    cues = {
        "hard cut": {f["id"]: f["start_s"] for f in cuts},
        "title peak": {i: s["peak"]["time_s"] for i, s in samples.items()},
        "graphic start": {f["id"]: f["start_s"] for f in items("graphic_translation")},
    }
    hits = {cue: {} for cue in cues}
    for f in items("transient"):
        v = f["values"]
        if v["voice_overlap"] or abs(v["visual_offset_ms"]) > 120:
            continue
        matches = [
            (cue, i)
            for cue, points in cues.items()
            for i, t in points.items()
            if round((f["start_s"] - t) * 1000) == v["visual_offset_ms"]
        ]
        if len(matches) != 1:
            continue
        cue, i = matches[0]
        hits[cue].setdefault(i, {**f, "anchor": i, "offset": v["visual_offset_ms"]})
    for cue, points in cues.items():
        emit("transient", list(hits[cue].values()), cue, anchors=points)
    beats = [
        {**f, "offset": f["values"]["beat_offset_ms"]}
        for f in items("beat_proximity")
        if abs(f["values"]["beat_offset_ms"]) <= 100
        and any(c["start_s"] == f["start_s"] for c in cuts)
    ]
    emit(
        "beat_proximity",
        beats,
        "beat comparisons",
        minimum=2,
        anchors=[f["id"] for f in items("beat_proximity")],
    )
    # Keep a direct path from the skill to the evidence table, including
    # visual anchors used for sound offsets. Event IDs remain the v1 contract.
    values = {f["id"]: f["values"] for f in source["facts"]}
    for rule in rules:
        info = support[rule["id"]]
        info["evidence_ids"] = [
            f"{key}-{field}"
            for key in rule["event_ids"] + info["anchor_ids"]
            for field in (ROLES if key in samples else values[key])
        ]
    rules.sort(key=lambda r: list(AREAS).index(support[r["id"]]["area"]))
    return rules, support


def summary(info):
    n = info["occurrences"]
    count = f"{n} of {info['opportunities']} {info['context']}"
    if info["technique"] == "transient":
        count += " cues"
    location = ", ".join(info["thirds"])
    flags = []
    if info["pending"]:
        flags.append(f"{info['pending']} awaiting review")
    if info["confirmed"]:
        flags.append(f"{info['confirmed']} confirmed")
    return " · ".join([count, f"reference thirds ({location})", *flags])
