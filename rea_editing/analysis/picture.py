"""Cross-check shot changes with pixels and summarize pace, camera and look."""

from itertools import groupby, pairwise
from statistics import median

import cv2
import numpy as np

from ..effects.detect import _picture


def distance(a, b):
    return float(cv2.absdiff(a, b).mean())


def wipes(thumbs):
    """A narrow band of change must travel across most of one axis."""
    for axis in (0, 1):
        track = []
        for i in range(1, len(thumbs) + 1):
            point = None
            if i < len(thumbs):
                delta = cv2.absdiff(thumbs[i], thumbs[i - 1]).max(axis=2)
                band = (delta > 22).mean(axis=axis)
                active = np.flatnonzero(band > 0.55)
                if len(active) and active[-1] - active[0] < 0.30 * len(band):
                    point = float(active.mean() / len(band))
            if point is not None:
                track.append(point)
                continue
            if (
                len(track) >= 4
                and abs(track[-1] - track[0]) > 0.62
                and np.abs(np.diff(track)).sum() < 1.18
            ):
                direction = ("right", "left") if axis == 0 else ("down", "up")
                yield i - len(track), i, direction[int(track[-1] < track[0])]
            track = []


def boundaries(study, frames, upstream):
    rows, thumbs = frames.rows, frames.thumbs
    n = len(rows)
    labels = {x["frame"]: x.get("transition") for x in upstream["shots"][1:]}
    peaks = {
        i
        for i in range(1, n)
        if rows[i]["change"] > 0.58 or distance(thumbs[i - 1], thumbs[i]) > 55
    }
    flash = set()
    cuts = set()
    for i in sorted(peaks):
        if i in flash:
            continue
        for j in range(i + 1, min(i + 4, n)):
            if (
                j in peaks
                and distance(thumbs[i - 1], thumbs[j]) < 12
                and abs(rows[i]["luma"] - rows[i - 1]["luma"]) > 65
            ):
                flash.update(range(i, j + 1))
                study.add(
                    "transitions",
                    "flash_candidate",
                    study.time(i),
                    study.time(j),
                    "Brief brightness excursion with a return to the same picture",
                    {
                        "frames": j - i,
                        "luma_step": round(
                            abs(rows[i]["luma"] - rows[i - 1]["luma"]), 2
                        ),
                    },
                    method="Short A–B–A brightness excursion",
                    status="inferred",
                    review="Flash, exposure change or a very short insert?",
                )
                break
    ramps = [
        (
            c.start,
            c.stop,
            "fade",
            "out" if rows[c.start]["luma"] > rows[c.stop - 1]["luma"] else "in",
        )
        for c in _picture(rows)
        if c.kind == "fade"
    ]
    ramps.extend((a, b, "wipe", direction) for a, b, direction in wipes(thumbs))
    for a, b, kind, direction in ramps:
        study.add(
            "transitions",
            kind + "_candidate",
            study.time(a),
            study.time(b),
            f"{kind.title()} {direction} · {b - a} frames",
            {
                "direction": direction,
                "frames": b - a,
                "duration_s": round(study.time(b) - study.time(a), 4),
            },
            method="Dark luma ramp"
            if kind == "fade"
            else "Sweeping band of pixel changes",
            review="Check for lighting changes or foreground occlusion.",
            status="inferred",
        )
        if kind == "wipe":
            cuts.add((a + b) // 2)
    for i in sorted(peaks | set(labels)):
        if i in flash or any(a < i < b for a, b, _, _ in ramps):
            continue
        delta = distance(thumbs[i - 1], thumbs[i])
        isolated = all(
            distance(thumbs[j - 1], thumbs[j]) < max(12, delta * 0.55)
            for j in (i - 1, i + 1)
            if 0 < j < n
        )
        supported = isolated and (i in peaks or i in labels and delta > 14)
        agreement = labels.get(i) in ("cut", "jump", "jump_cut")
        if supported:
            cuts.add(i)
        elif i not in labels and i > 1 and i - 1 in peaks:
            continue
        description = (
            "Abrupt cut candidate" if supported else "Unresolved shot boundary"
        )
        study.add(
            "transitions",
            "cut_candidate" if supported else "boundary_review",
            study.time(i),
            study.time(i + 1),
            f"{description} · frame {i}",
            {
                "change_fraction": round(rows[i]["change"], 3),
                "mean_difference": round(delta, 2),
                "upstream_boundary": i in labels,
                "upstream_cut": agreement,
            },
            method="Frame difference, adjacent change and upstream comparison",
            status="inferred",
            review=None
            if supported and agreement
            else "Check the neighboring frames for a whip pan, flash or upstream disagreement.",
        )
    cuts = sorted(cuts)
    study.cover(
        "transitions",
        f"Picture boundaries · {len(cuts)}. Fade or wipe candidates · {len(ramps)}.",
        "A rendered change cannot establish the editor's preset. Check unresolved boundaries.",
    )
    return [0, *cuts, n]


def pace(study, frames, bounds):
    durations = []
    for a, b in pairwise(bounds):
        start, end = study.time(a), study.time(b)
        length = end - start
        durations.append(length)
        study.add(
            "pacing",
            "shot_interval",
            start,
            end,
            f"{length:.2f} s between picture boundaries",
            {"duration_s": round(length, 5), "frames": b - a},
            method="Intervals between corroborated picture changes",
        )
    for still, indices in groupby(
        range(1, len(frames.rows)),
        lambda i: distance(frames.thumbs[i], frames.thumbs[i - 1]) < 0.42,
    ):
        if not still:
            continue
        ids = list(indices)
        a, b = ids[0] - 1, ids[-1] + 1
        if study.time(b) - study.time(a) >= 0.5:
            study.add(
                "pacing",
                "visual_hold",
                study.time(a),
                study.time(b),
                "Near-static picture",
                {"frames": b - a},
                method="Mean consecutive thumbnail difference below 0.42",
            )
    sections = []
    for k in range(3):
        start, end = study.duration * k / 3, study.duration * (k + 1) / 3
        count = sum(start <= study.time(i) < end for i in bounds[1:-1])
        sections.append({"start_s": start, "end_s": end, "changes": count})
    study.metrics["pacing"] = {
        "intervals": len(durations),
        "cuts_per_minute": round((len(durations) - 1) * 60 / study.duration, 2),
        "median_s": round(median(durations), 4),
        "mean_s": round(study.duration / len(durations), 4),
        "sections": sections,
    }
    study.cover(
        "pacing",
        f"{len(durations)} intervals · median {median(durations):.2f} s. Changes across thirds · "
        + " / ".join(str(s["changes"]) for s in sections)
        + ".",
        "These are equal time sections. A static picture alone does not prove a freeze effect.",
    )


def camera(study, frames, bounds, upstream):
    moves = 0
    for first, stop in pairwise(bounds):
        steps = [(a, b, v) for a, b, v in frames.motion if first <= a < b < stop]
        reliable = [v for _, _, v in steps if v is not None]
        if not reliable or len(reliable) < len(steps) * 0.45:
            continue
        # Compose the incremental transforms about the image center.
        dx = dy = roll = 0.0
        scale = 1.0
        for tx, ty, zoom, angle in reliable:
            c = float(zoom * np.cos(np.radians(angle)))
            s = float(zoom * np.sin(np.radians(angle)))
            dx, dy = (
                c * dx - s * dy / frames.aspect + tx,
                s * dx * frames.aspect + c * dy + ty,
            )
            scale *= zoom
            roll += angle
        if (
            abs(dx) < 0.018
            and abs(dy) < 0.018
            and abs(roll) < 1.5
            and abs(scale - 1) < 0.025
        ):
            continue
        active = [
            (a, b)
            for a, b, v in steps
            if v
            and (
                abs(v[0]) + abs(v[1]) > 0.002
                or abs(v[2] - 1) > 0.003
                or abs(v[3]) > 0.2
            )
        ]
        if not active:
            continue
        start, end = study.time(active[0][0]), study.time(min(stop, active[-1][1] + 1))
        support = any(
            s["frame"] < stop
            and first < s["end"]
            and any(
                set(seg.get("moves", [])) - {"static", "unknown"}
                for seg in s["camera"].get("segments", [])
            )
            for s in upstream["shots"]
        )
        moves += 1
        study.add(
            "camera",
            "global_motion",
            start,
            end,
            f"Apparent scale {scale:.2f}× · image drift {dx:+.1%} horizontal, {dy:+.1%} vertical",
            {
                "scale_ratio": round(scale, 4),
                "shift_x": round(float(dx), 4),
                "shift_y": round(float(dy), 4),
                "roll_degrees": round(float(roll), 2),
                "supported_pairs": len(reliable),
                "upstream_motion": support,
            },
            method="Spatially distributed optical flow with robust similarity transforms",
            review="Check for a subject filling the frame. Physical versus digital movement is unresolved.",
        )
    study.cover(
        "camera",
        f"Intervals with distributed motion · {moves}."
        if moves
        else "No well-supported global movement.",
        "Image motion alone cannot distinguish camera movement from reframing. Sparse texture can prevent tracking.",
    )


def color(study, frames, bounds):
    palettes = []
    for a, b in pairwise(bounds):
        sample = np.stack(frames.thumbs[a : b : max(1, (b - a) // 12)]).reshape(-1, 3)
        codes = (sample.astype(int) // 32) @ np.array([1, 8, 64])
        tones = []
        for code in np.bincount(codes).argsort()[::-1][:3]:
            pixels = sample[codes == code]
            if len(pixels):
                tones.append(
                    "#"
                    + "".join(f"{v:02x}" for v in pixels.mean(axis=0).astype(int)[::-1])
                )
        stats = [s[1:] for s in frames.looks if a <= s[0] < b]
        luma = float(np.mean([frames.rows[i]["luma"] for i in range(a, b)]))
        metrics = {"dominant_rgb": tones[0], "luma": round(luma, 2)}
        if stats:
            sat, spread, edge = np.median(stats, axis=0)
            metrics.update(
                saturation=round(float(sat), 3),
                contrast_p95_p05=round(float(spread), 2),
                edge_std=round(float(edge), 2),
            )
        key = study.add(
            "color",
            "rendered_look",
            study.time(a),
            study.time(b),
            f"Dominant {tones[0]} · mean luma {luma:.0f}/255",
            metrics,
            method="Quantized RGB modes, HSV saturation, luma percentiles and edge response",
        )
        palettes.append({"id": key, "colors": tones})
    study.metrics["palette"] = palettes
    study.cover(
        "color",
        f"{len(palettes)} palettes sampled across the edit.",
        "Lighting, scenery and grading all affect pixels. Original LUT, grade settings and intent have insufficient evidence.",
    )


def inserts(study, frames, bounds):
    shots = list(pairwise(bounds))
    count = 0
    for before, (a, b), after in zip(shots, shots[1:], shots[2:]):
        if study.time(b) - study.time(a) > 12 or b - a < 4:
            continue
        left, mid, right = (
            frames.thumbs[(x + y) // 2] for x, y in (before, (a, b), after)
        )
        match = distance(left, right)
        contrast = min(distance(left, mid), distance(right, mid))
        if match < 18 and contrast > max(32, match * 2.5):
            # Guard against both shots showing the same structure under different grades.
            g1, g2 = (
                cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(float).ravel()
                for img in (left, mid)
            )
            if min(g1.std(), g2.std()) < 4 or abs(np.corrcoef(g1, g2)[0, 1]) > 0.96:
                continue
            count += 1
            study.add(
                "broll",
                "cutaway_candidate",
                study.time(a),
                study.time(b),
                "Different picture between two visually similar shots",
                {
                    "return_difference": round(match, 2),
                    "insert_difference": round(contrast, 2),
                    "duration_s": round(study.time(b) - study.time(a), 4),
                },
                method="A–B–A comparison of representative frames",
                status="inferred",
                review="Does this illustrate the main subject, or is it another angle or a color change?",
            )
    return count
