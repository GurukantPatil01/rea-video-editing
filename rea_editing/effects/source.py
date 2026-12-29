"""Index compressed video packets once. Decode only the selected presentation window."""

import hashlib
import json
import math
import re
import subprocess
import tempfile
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import numpy as np

from ..records import validate


def seconds(text):
    if not re.fullmatch(r"(?:\d+:){0,2}\d+(?:\.\d+)?", text):
        raise ValueError("use seconds, MM:SS.sss or HH:MM:SS.sss")
    parts = list(map(float, text.split(":")))
    if any(value >= 60 for value in parts[1:]) or not math.isfinite(parts[0]):
        raise ValueError(f"invalid timestamp: {text}")
    return sum(value * 60**power for power, value in enumerate(reversed(parts)))


def region_box(region):
    if region is None:
        return (0.0, 0.0, 1.0, 1.0)
    x, y, w, h = region
    if not (0 <= x < x + w <= 1 and 0 <= y < y + h <= 1):
        raise ValueError(
            "region must fit inside the frame. Use fractional left top width height"
        )
    return tuple(region)


@dataclass
class Video:
    source: Path
    pts: list[int]
    times: list[float]
    run: dict
    width: int
    height: int
    end_estimated: bool

    @classmethod
    def inspect(cls, source):
        if not source.is_file() or source.suffix.lower() != ".mp4":
            raise ValueError("expected a local MP4 file")
        try:
            data = json.loads(
                subprocess.check_output(
                    [
                        "ffprobe",
                        "-v",
                        "error",
                        "-f",
                        "mov",
                        "-show_packets",
                        "-show_streams",
                        "-show_entries",
                        "stream=index,codec_type,width,height,duration_ts,time_base:stream_side_data=rotation:packet=stream_index,pts,duration,flags",
                        "-of",
                        "json",
                        str(source.resolve()),
                    ],
                    stderr=subprocess.PIPE,
                )
            )
            stream = next(s for s in data["streams"] if s["codec_type"] == "video")
            audio = any(s["codec_type"] == "audio" for s in data["streams"])
            packets = sorted(
                (p["pts"], p.get("duration", 0))
                for p in data["packets"]
                if p["stream_index"] == stream["index"] and "D" not in p["flags"]
            )
            base = Fraction(stream["time_base"])
            width, height = stream["width"], stream["height"]
            rotation = next(
                (
                    s["rotation"]
                    for s in stream.get("side_data_list", [])
                    if "rotation" in s
                ),
                0,
            )
        except (subprocess.CalledProcessError, KeyError, StopIteration) as exc:
            raise ValueError("cannot read the MP4 video packet index") from exc
        if rotation % 90:
            raise ValueError("non-orthogonal video rotation unsupported")
        if rotation % 180:
            width, height = height, width
        pts = [p for p, _ in packets]
        if not pts or len(set(pts)) != len(pts):
            raise ValueError("missing or ambiguous presentation timestamps")
        times = [float((p - pts[0]) * base) for p in pts]
        end = packets[-1][1] or (stream.get("duration_ts", 0) - (pts[-1] - pts[0]))
        estimated = end <= 0
        if estimated and len(pts) > 1:
            # Some VFR muxers report decoding duration before the final presentation.
            # Keep all actual timestamps and label the final frame extent as an estimate.
            end = pts[-1] - pts[-2]
        if end <= 0:
            raise ValueError("cannot establish the final video frame duration")
        duration = float((pts[-1] - pts[0] + end) * base)
        with source.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        return cls(
            source,
            pts,
            times,
            {
                "sha256": digest,
                "duration_s": duration,
                "revision": None,
                "scope": "effect",
                "audio_stream": audio,
                "ocr": False,
                "packaging": False,
                "time_base": str(base),
                "frames": len(pts),
            },
            width,
            height,
            estimated,
        )

    def bounds(self, at, span):
        if (at is None) == (span is None):
            raise ValueError("supply either --at or --range")
        start = seconds(at if at is not None else span[0])
        end = seconds(span[1]) if span else None
        duration = self.run["duration_s"]
        if start >= duration or (end is not None and not start < end <= duration):
            raise ValueError(
                f"selection outside video or empty. Duration {duration:.6f} seconds"
            )
        first = bisect_right(self.times, start) - 1
        stop = bisect_left(self.times, end) if end is not None else first + 1
        return first, stop, {"start_s": start, "end_s": end}

    def time(self, index):
        return self.times[index] if index < len(self.pts) else self.run["duration_s"]

    def decode(self, first, stop):
        # Seek before the target on the absolute stream clock. Preserve timestamps
        # and verify every frame, including reordered B-frames and variable rates.
        tick = Fraction(self.run["time_base"])
        seek = math.floor(self.pts[first] * tick * 1_000_000)
        args = ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-copyts"]
        if first and seek > 0:
            args.extend(["-seek_timestamp", "1", "-ss", f"{seek}us"])
        args.extend(
            [
                "-f",
                "mov",
                "-i",
                str(self.source.resolve()),
                "-map",
                "0:v:0",
                "-vf",
                "showinfo",
                "-frames:v",
                str(stop - first),
                "-fps_mode",
                "passthrough",
                "-pix_fmt",
                "bgr24",
                "-f",
                "rawvideo",
                "-",
            ]
        )
        size = self.height * self.width * 3
        with (
            tempfile.TemporaryFile() as log,
            subprocess.Popen(args, stdout=subprocess.PIPE, stderr=log) as proc,
        ):
            for index in range(first, stop):
                buf = proc.stdout.read(size)
                if len(buf) != size:
                    raise ValueError(f"decoder stopped at frame {index}")
                yield (
                    index,
                    np.frombuffer(buf, dtype=np.uint8).reshape(
                        self.height, self.width, 3
                    ),
                )
            if proc.wait():
                raise ValueError("FFmpeg could not decode selected frames")
            log.seek(0)
            actual = [
                int(m[1])
                for line in log
                if (m := re.search(rb"n:\s*\d+\s+pts:\s*(-?\d+)", line))
            ]
            if actual[: stop - first] != self.pts[first:stop]:
                raise ValueError(
                    "decoded timestamps disagree with the MP4 packet index"
                )


def prior_records(path, video):
    if path is None:
        return None
    data = json.loads((path / "timeline.json" if path.is_dir() else path).read_text())
    validate(data)
    run = data["run"]
    if run["scope"] != "whole" or any(
        run[field] != video.run[field] for field in ("sha256", "frames", "time_base")
    ):
        raise ValueError("M1 analysis does not match this MP4")
    return data
