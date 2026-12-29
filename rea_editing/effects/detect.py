"""Local frame measurements and separate candidates for foreground and picture edits."""

import re
from bisect import bisect_left
from dataclasses import dataclass
from itertools import groupby

import cv2
import numpy as np

from ..titles import landmarks, measure

LABELS = {
    "title": "Title overshoot",
    "cut": "Abrupt picture change",
    "fade": "Fade to or from black",
    "move": "Graphic movement",
}
HINTS = {
    "title": r"\b(titles?|text|type|typography|caption|pop|bounce|overshoot)\b",
    "cut": r"\b(cut|jump|switch)\b",
    "fade": r"\b(fade|fading|darken|black|brighten)\b",
    "move": r"\b(slide|move|movement|graphic|logo|translation)\b",
}


@dataclass
class Candidate:
    kind: str
    start: int
    stop: int
    marks: dict
    exit_seen: bool = True

    @property
    def id(self):
        return f"{self.kind}-{self.start:06d}"

    def matches(self, first, stop):
        return first < self.stop and self.start < stop


def _geometry(roi, region):
    x, y, w, h = region
    height, width = roi.shape[:2]
    line = measure(roi)
    if line:
        left, top, a, b = line.left, line.top, line.width, line.height
    else:
        # Follow only a single compact silhouette on a near-uniform field.
        gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
        bg = int(np.median(gray[::8, ::8]))
        mask = (cv2.absdiff(gray, bg) > 60).astype("uint8")
        if not 0.002 < mask.mean() < 0.25:
            return None, None
        components = cv2.connectedComponentsWithStats(mask)[2][1:]
        solid = [box for box in components if box[4] > width * height * 0.002]
        if len(solid) != 1:
            return None, None
        left, top, a, b, area = map(int, solid[0])
        if (
            area < 0.45 * a * b
            or min(a, b) < 6
            or left * top == 0
            or left + a >= width
            or top + b >= height
        ):
            return None, None
    return line, {
        "cx": round(x + w * (left + a / 2) / width, 6),
        "cy": round(y + h * (top + b / 2) / height, 6),
        "width_px": a,
        "height_px": b,
        "type": "glyphs" if line else "silhouette",
    }


def _observe(image, region):
    height, width = image.shape[:2]
    x, y, w, h = region
    left, top, right, bottom = (
        round(width * x),
        round(height * y),
        round(width * (x + w)),
        round(height * (y + h)),
    )
    if min(right - left, bottom - top) < 16:
        raise ValueError("region must span at least 16 pixels on each axis")
    local = image[top:bottom, left:right]
    line, box = _geometry(local, region)
    thumb = cv2.resize(image, (32, 18), interpolation=cv2.INTER_AREA)
    row = {
        "luma": round(float(cv2.cvtColor(thumb, cv2.COLOR_BGR2GRAY).mean()), 3),
        "box": box,
        "mean_rgb": [round(float(v), 1) for v in thumb.mean(axis=(0, 1))[::-1]],
    }
    return row, line, thumb


def collect(video, first, stop, region, prior):
    """Pad both sides, then extend any active track that reaches a search edge."""
    start_s, end_s = video.time(first), video.time(stop)
    if prior and region == (0.0, 0.0, 1.0, 1.0):
        for event in prior["events"]:
            if (
                event["kind"] == "title_pop_candidate"
                and event["start_s"] < end_s
                and event["end_s"] > start_s
            ):
                start_s = min(start_s, event["start_s"])
                end_s = max(end_s, event["end_s"])
    times = video.times
    left = max(0, bisect_left(times, start_s - 0.8) - 1)
    right = min(len(times), bisect_left(times, end_s + 0.8) + 1)
    frames = {}

    def add(a, b):
        for i, image in video.decode(a, b):
            frames[i] = _observe(image, region)

    add(left, right)

    def active(i, j, anchor):
        a, b = frames[i][0], frames[j][0]
        # Extend only the track leading back to the selection. A nearby
        # unrelated caption or a fluctuating scene cannot pull in the full MP4.
        direction = j - i
        path = range(i, anchor, direction)
        if (
            a["box"]
            and (a["box"]["type"] == "glyphs" or a["box"] != b["box"])
            and all(
                (frames[k][0]["box"] or {}).get("type") == a["box"]["type"]
                for k in path
            )
        ):
            return True
        delta = b["luma"] - a["luma"]
        if abs(delta) < 0.4:
            return False
        sign = 1 if delta > 0 else -1
        return all(
            0.4
            <= (frames[k + direction][0]["luma"] - frames[k][0]["luma"]) * sign
            <= 45
            for k in path
        )

    step = max(12, right - left)
    while left > 0 and active(left, left + 1, first):
        new = max(0, left - step)
        add(new, left)
        left, step = new, step * 2
    step = max(12, right - left)
    while right < len(times) and active(right - 1, right - 2, stop - 1):
        new = min(len(times), right + step)
        add(right, new)
        right, step = new, step * 2
    lines = [None] * len(times)
    rows = {}
    for i in range(left, right):
        row, lines[i], thumb = frames[i]
        row.update(frame=i, time_s=times[i], pts=video.pts[i], change=None)
        if i > left:
            diff = cv2.absdiff(thumb, frames[i - 1][2]).max(axis=2)
            row["change"] = round(float(np.mean(diff > 45)), 5)
        rows[i] = row
    return rows, lines


def _picture(rows):
    """Separate abrupt changes from gradual dark ramps. Labels are interpretations."""
    start = min(rows)
    sign = 0
    for i in range(start + 1, max(rows) + 2):
        step = 0
        if i in rows:
            if rows[i]["change"] > 0.70:
                yield Candidate("cut", i, i + 1, {"before": i - 1, "cut": i})
            else:
                delta = rows[i]["luma"] - rows[i - 1]["luma"]
                step = 1 if delta > 0.4 else -1 if delta < -0.4 else 0
        if step != sign:
            if sign and i - start >= 5:
                a, b = rows[start]["luma"], rows[i - 1]["luma"]
                if min(a, b) < 20 and abs(b - a) >= 55:
                    yield Candidate(
                        "fade",
                        start,
                        i,
                        {"start": start, "end": i - 1},
                        start > min(rows) and i in rows,
                    )
            start, sign = i - 1, step


def _moves(rows):
    for present, indices in groupby(
        rows, lambda i: (rows[i]["box"] or {}).get("type") == "silhouette"
    ):
        if not present:
            continue
        frames = list(indices)
        if len(frames) < 4:
            continue
        boxes = [rows[i]["box"] for i in frames]
        if any(
            max(b[k] for b in boxes) > 1.08 * min(b[k] for b in boxes)
            for k in ("width_px", "height_px")
        ):
            continue
        xy = np.array([(b["cx"], b["cy"]) for b in boxes])
        speed = np.linalg.norm(np.diff(xy, axis=0), axis=1)
        moving = np.flatnonzero(speed > 0.001)
        if (
            len(moving) < 3
            or speed.max() > 0.20
            or np.linalg.norm(xy[-1] - xy[0]) < max(0.04, 0.9 * speed.sum())
        ):
            continue
        a, b = frames[int(moving[0])], frames[int(moving[-1]) + 1]
        yield Candidate(
            "move",
            a,
            b + 1,
            {"start": a, "arrival": b},
            a > min(rows) and b < max(rows),
        )


def candidates(rows, lines, video):
    found = list(_picture(rows)) + list(_moves(rows))
    for visible, indices in groupby(rows, lambda i: lines[i] is not None):
        if visible:
            frames = list(indices)
            a, b = frames[0], frames[-1] + 1
            points = landmarks(lines, video.times, a, b)
            if points and a > min(rows):
                found.append(
                    Candidate(
                        "title",
                        a,
                        b,
                        dict(zip(("start", "peak", "settle"), points, strict=True)),
                        b <= max(rows),
                    )
                )
    return sorted(found, key=lambda c: c.start)


def choose(found, first, stop, hint):
    matches = [c for c in found if c.matches(first, stop)]
    if hint:
        kinds = [k for k, v in HINTS.items() if re.search(v, hint, re.IGNORECASE)]
        if len(kinds) != 1:
            return (
                None,
                "Hint unclear or unsupported. Specify title, cut, fade or move.",
            )
        matches = [c for c in matches if c.kind == kinds[0]]
    if len(matches) > 1:
        return (
            None,
            "Multiple effects match. Narrow the time range, specify a hint or isolate the object with --region.",
        )
    if not matches:
        return (
            None,
            "No supported motion matched the selection. The effect may be static, cropped or outside detector coverage.",
        )
    return matches[0], None
