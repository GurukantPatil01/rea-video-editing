"""One pass for frame signals, title geometry, global motion, and local previews."""

import json
import tempfile
from bisect import bisect_left
from dataclasses import astuple, dataclass
from zipfile import BadZipFile

import cv2
import numpy as np

from ..effects.detect import _observe
from ..titles import Line


def transform(before, after):
    """Fit only when tracks span the canvas, to reject a moving central subject."""
    p = cv2.goodFeaturesToTrack(before, 180, 0.012, 6)
    if p is None or len(p) < 12:
        return None
    q, ok, err = cv2.calcOpticalFlowPyrLK(before, after, p, None)
    valid = (ok[:, 0] == 1) & (err[:, 0] < 18)
    if valid.sum() < 12:
        return None
    m, inliers = cv2.estimateAffinePartial2D(
        p[valid], q[valid], ransacReprojThreshold=1.65
    )
    if m is None or inliers.sum() < 10 or inliers.sum() < len(p) * 0.6:
        return None
    h, w = before.shape
    xy = p[valid][inliers.ravel() > 0, 0] / [w, h]
    if cv2.contourArea(cv2.convexHull(xy.astype(np.float32))) < 0.24:
        return None
    center = np.array([w / 2, h / 2])
    dx, dy = (m[:, :2] @ center + m[:, 2] - center) / [w, h]
    return [
        float(dx),
        float(dy),
        float(np.hypot(m[0, 0], m[1, 0])),
        float(np.degrees(np.arctan2(m[1, 0], m[0, 0]))),
    ]


@dataclass
class Frames:
    rows: dict
    lines: list
    thumbs: list
    motion: list
    looks: list
    aspect: float = 1.0
    size: tuple[int, int] | None = None


WINDOW_SECONDS = 30


def windows(times):
    start = 0
    while start < len(times):
        boundary = (int(times[start] // WINDOW_SECONDS) + 1) * WINDOW_SECONDS
        stop = bisect_left(times, boundary, lo=start + 1)
        yield start, stop
        start = stop


def save_window(path, meta, thumbs, gray):
    temp = path.with_suffix(".part")
    with temp.open("wb") as f:
        np.savez_compressed(
            f, meta=json.dumps(meta, allow_nan=False), thumbs=thumbs, gray=gray
        )
    temp.replace(path)


def read_window(path, identity, previews, second):
    try:
        with np.load(path, allow_pickle=False) as data:
            meta = json.loads(str(data["meta"]))
            thumbs, gray = data["thumbs"], data["gray"]
        count = identity["stop"] - identity["start"]
        if (
            meta["identity"] != identity
            or len(meta["rows"]) != count
            or len(meta["lines"]) != count
            or thumbs.shape != (count, 18, 32, 3)
            or gray.ndim != 2
            or not second <= meta["second"] <= identity["duration"] + 1
            or any(
                not (previews / f"{n}.jpg").is_file()
                for n in range(second, meta["second"])
            )
        ):
            return None
        return meta, thumbs, gray
    except (OSError, ValueError, TypeError, KeyError, BadZipFile, EOFError):
        return None


def inspect(source, study, folder):
    """Store small global signals, retaining only one working window of pixels.

    Each boundary carries the previous thumbnail and optical-flow sample. Detect
    complete events after joining these signals, including long holds and titles.
    """
    rows, lines, motion, looks = {}, [], [], []
    previews = folder / "seconds"
    cache = folder / "windows"
    previews.mkdir(exist_ok=True)
    cache.mkdir(exist_ok=True)
    count = len(study.times)
    with tempfile.TemporaryFile(dir=cache) as scratch:
        thumbs = np.memmap(scratch, dtype=np.uint8, mode="w+", shape=(count, 18, 32, 3))
    previous, old = 0, None
    second = 0
    next_sample = 0
    cap = cv2.VideoCapture(str(source.resolve()), cv2.CAP_FFMPEG)
    run = study.records["run"]
    reused = 0
    completed = []
    try:
        for start, stop in windows(study.times):
            path = cache / f"{start:08d}.npz"
            identity = {
                "version": 1,
                "sha256": run["sha256"],
                "duration": study.duration,
                "start": start,
                "stop": stop,
                "revision": run["revision"],
                "ocr": run["ocr"],
                "opencv": cv2.__version__,
            }
            hit = (
                read_window(path, identity, previews, second) if path.exists() else None
            )
            if hit:
                meta, pixels, old = hit
                # Sequential grabs avoid unreliable VFR seeks while skipping analysis.
                for i in range(start, stop):
                    if not cap.grab():
                        raise ValueError(f"Video ended before frame {i}")
                rows.update(enumerate(meta["rows"], start))
                lines.extend(Line(*raw) if raw else None for raw in meta["lines"])
                motion.extend(meta["motion"])
                looks.extend(meta["looks"])
                thumbs[start:stop] = pixels
                previous, second, next_sample = (
                    meta["previous"],
                    meta["second"],
                    meta["next_sample"],
                )
                w, h = meta["size"]
                reused += 1
            else:
                m, l = len(motion), len(looks)
                for i in range(start, stop):
                    time = study.times[i]
                    ok, image = cap.read()
                    if not ok:
                        raise ValueError(f"Video ended before frame {i}")
                    row, line, thumb = _observe(image, (0, 0, 1, 1))
                    row["change"] = (
                        float(
                            np.mean(cv2.absdiff(thumb, thumbs[i - 1]).max(axis=2) > 45)
                        )
                        if i
                        else 0.0
                    )
                    rows[i] = row
                    lines.append(line)
                    thumbs[i] = thumb
                    if i == 0 or time >= next_sample or row["change"] > 0.5:
                        h, w = image.shape[:2]
                        ratio = min(1, 352 / max(w, h))
                        small = cv2.resize(
                            image,
                            None,
                            fx=ratio,
                            fy=ratio,
                            interpolation=cv2.INTER_AREA,
                        )
                        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
                        if old is not None:
                            motion.append((previous, i, transform(old, gray)))
                        previous, old = i, gray
                        next_sample = time + 0.15
                        sat = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)[:, :, 1]
                        lo, hi = np.percentile(gray, [5, 95])
                        looks.append(
                            (
                                i,
                                float(sat.mean() / 255),
                                float(hi - lo),
                                float(cv2.Laplacian(gray, cv2.CV_32F).std()),
                            )
                        )
                    while second < study.duration and study.time(i + 1) > min(
                        second + 0.5, (second + study.duration) / 2
                    ):
                        ratio = min(1, 560 / max(image.shape[:2]))
                        if not cv2.imwrite(
                            str(previews / f"{second}.jpg"),
                            cv2.resize(
                                image,
                                None,
                                fx=ratio,
                                fy=ratio,
                                interpolation=cv2.INTER_AREA,
                            ),
                        ):
                            raise OSError("Could not write second preview")
                        second += 1

                meta = {
                    "identity": identity,
                    "previous": previous,
                    "second": second,
                    "next_sample": next_sample,
                    "size": [w, h],
                    "motion": motion[m:],
                    "looks": looks[l:],
                    "rows": [rows[i] for i in range(start, stop)],
                    "lines": [
                        astuple(line) if line else None for line in lines[start:stop]
                    ],
                }
                save_window(path, meta, thumbs[start:stop], old)
            completed.append([start, stop])
        if cap.grab():
            raise ValueError("unexpected extra frame")
    finally:
        cap.release()
    study.metrics["processing"] = {
        "window_s": WINDOW_SECONDS,
        "frame_ranges": completed,
        "reused": reused,
        "thumbnail_scratch_bytes": int(thumbs.nbytes),
        "window_cache_bytes": sum(
            (cache / f"{a:08d}.npz").stat().st_size for a, _ in completed
        ),
    }
    return Frames(rows, lines, thumbs, motion, looks, w / h, (w, h))
