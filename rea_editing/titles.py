"""Conservative detector for a single centered line on a plain background."""

from dataclasses import dataclass
from itertools import groupby, pairwise
from statistics import median

import cv2
import numpy as np


@dataclass(frozen=True)
class Line:
    width: int
    height: int
    letters: int
    left: int = 0
    top: int = 0


def measure(image):
    """Estimate the ink extent. Reject busy fields and non-text geometry."""
    h, w = image.shape[:2]
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    bg = int(np.median(gray[::8, ::8]))
    if np.mean(cv2.absdiff(gray[::8, ::8], bg) < 16) < 0.80:
        return None
    mask = (cv2.absdiff(gray, bg) > 60).astype("uint8")
    boxes = cv2.connectedComponentsWithStats(mask)[2][1:]
    letters = [
        (int(x), int(y), int(a), int(b))
        for x, y, a, b, area in boxes
        if 0.035 * h <= b <= 0.36 * h
        and 0.05 * b <= a <= 1.6 * b
        and 0.07 <= area / (a * b) <= 0.95
        and abs(y + b / 2 - h / 2) < 0.12 * h
    ]
    if len(letters) < 3:
        return None
    left = min(x for x, _, _, _ in letters)
    right = max(x + a for x, _, a, _ in letters)
    top = min(y for _, y, _, _ in letters)
    bottom = max(y + b for _, y, _, b in letters)
    if (
        abs((right + left) / 2 - w / 2) > 0.09 * w
        or right - left < 2 * (bottom - top)
        or left < 0.01 * w
        or right > 0.99 * w
        or bottom - top > 1.65 * median(b for _, _, _, b in letters)
    ):
        return None
    return Line(right - left, bottom - top, len(letters), left, top)


def scan(source, expected, wanted=None):
    """Read sequentially. A second pass saves only the selected evidence stills."""
    video = cv2.VideoCapture(str(source.resolve()), cv2.CAP_FFMPEG)
    try:
        if not video.isOpened():
            raise ValueError("cannot decode input with OpenCV FFmpeg")
        for index in range(expected):
            ok, image = video.read()
            if not ok:
                raise ValueError(f"decoder stopped at frame {index} of {expected}")
            if wanted is None:
                yield measure(image)
            elif index in wanted:
                h, w = image.shape[:2]
                scale = min(1, 720 / max(w, h))
                thumb = cv2.resize(
                    image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA
                )
                if not cv2.imwrite(str(wanted[index]), thumb):
                    raise OSError("could not save evidence still")
        if video.grab():
            raise ValueError("decoder produced extra frames")
    finally:
        video.release()


def landmarks(lines, times, first, stop):
    """Require visible growth, an overshoot, relaxation and at least three held frames."""
    if first == 0 or stop - first < 6:
        return None
    group = lines[first:stop]
    widths = [line.width for line in group]
    settled = median(widths[-3:])
    peak = widths.index(max(widths))
    if peak < 2 or not (
        widths[0] < 0.94 * settled and 1.03 <= widths[peak] / settled <= 1.45
    ):
        return None
    if any(abs(item.letters - group[0].letters) > 1 for item in group):
        return None
    if abs(group[peak].height / group[0].height - widths[peak] / widths[0]) > 0.18:
        return None
    tolerance = max(1, 0.012 * settled)
    if any(a - b > tolerance for a, b in pairwise(widths[: peak + 1])):
        return None
    # Last out-of-band frame, then the first frame holding the final width.
    settle = 1 + max(i for i, x in enumerate(widths) if abs(x - settled) > tolerance)
    if (
        len(group) - settle < 3
        or times[first + settle] - times[first] > 1.5
        or any(widths[i + 1] - widths[i] > tolerance for i in range(peak, settle))
    ):
        return None
    return first, first + peak, first + settle


def analyze_titles(source, clock, records, folder, *, lines=None):
    _, pts, times = clock
    if lines is None:
        lines = list(scan(source, len(times)))
    images = {}
    for visible, indices in groupby(range(len(lines)), lambda i: lines[i] is not None):
        if not visible:
            continue
        frames = list(indices)
        stop = frames[-1] + 1
        points = landmarks(lines, times, frames[0], stop)
        if not points:
            continue
        first = points[0]
        key = f"title-{first:06d}"
        refs = []
        for role, i in zip(("start", "peak", "settle"), points, strict=True):
            ref = f"{key}-{role}"
            refs.append(ref)
            path = folder / "evidence" / f"{ref}.jpg"
            images[i] = path
            records["evidence"].append(
                {
                    "id": ref,
                    "frame": i,
                    "time_s": times[i],
                    "pts": pts[i],
                    "method": "Centered glyph band width",
                    "unit": "px",
                    "status": "measured",
                    "value": lines[i].width,
                    "source": path.relative_to(folder).as_posix(),
                }
            )
        refs.append(f"{key}-font")
        records["evidence"].append(
            {
                "id": refs[-1],
                "frame": first,
                "pts": pts[first],
                "time_s": times[first],
                "source": f"source-frame:{first}",
                "method": "Rendered pixels only",
                "status": "insufficient evidence",
                "unit": "font family",
                "value": None,
                "reason": "No original font metadata is available.",
            }
        )
        records["events"].append(
            {
                "id": key,
                "track": "overlay",
                "kind": "title_pop_candidate",
                "start_s": times[first],
                "end_s": times[stop]
                if stop < len(times)
                else records["run"]["duration_s"],
                "evidence_ids": refs,
            }
        )
    if images:
        (folder / "evidence").mkdir(exist_ok=True)
        list(scan(source, len(times), images))
