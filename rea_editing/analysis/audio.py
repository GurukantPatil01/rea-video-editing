"""Analyze the decoded mix in 20 ms blocks aligned to the video time origin."""

import subprocess
from fractions import Fraction
from itertools import groupby, pairwise

import numpy as np

STEP = 0.02
RATE = 16000


def levels(source, origin, duration):
    command = [
        "ffmpeg",
        "-v",
        "error",
        "-nostdin",
        "-copyts",
        "-i",
        str(source.resolve()),
        "-map",
        "0:a:0",
        "-af",
        f"asetpts=PTS-({origin})/TB,aresample={RATE}:async=1:first_pts=0",
        "-t",
        str(duration),
        "-ac",
        "1",
        "-ar",
        str(RATE),
        "-f",
        "f32le",
        "-",
    ]
    n = int(STEP * RATE)
    values = []
    peak = 1e-6
    with subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    ) as proc:
        while raw := proc.stdout.read(4 * n * 250):
            samples = np.frombuffer(raw, dtype="<f4")
            blocks = np.pad(samples, (0, (-len(samples)) % n)).reshape(-1, n)
            values.append(10 * np.log10(np.maximum(1e-12, np.mean(blocks**2, axis=1))))
            peak = max(peak, float(np.abs(samples).max()))
        if proc.wait() or not values:
            raise ValueError("No usable audio samples")
    return np.concatenate(values), float(20 * np.log10(peak))


def transients(db):
    """Require a sharp rise over the preceding floor and a bounded decay."""
    previous = -10
    for i in range(1, len(db)):
        if (
            i - previous < 6
            or db[i] < -47
            or db[i] - np.median(db[max(0, i - 6) : i]) < 14
        ):
            continue
        end = min(len(db), i + 10)
        if end - i < 3:
            continue
        peak = float(max(db[i : min(end, i + 3)]))
        if peak - min(db[i + 2 : end]) >= 12:
            previous = i
            yield i, peak


def _segments(items, duration):
    for seg in items:
        if (
            isinstance(seg, (tuple, list))
            and len(seg) >= 2
            and all(isinstance(x, (float, int)) for x in seg[:2])
        ):
            a, b = max(0.0, seg[0]), min(duration, seg[1])
            if b > a:
                yield a, b


def sound(study, source, upstream):
    run = study.records["run"]
    if not run["audio_stream"]:
        study.cover(
            "sound",
            "No audio stream.",
            "Sound design has insufficient evidence.",
            "unavailable",
        )
        return
    try:
        db, peak = levels(
            source, float(study.pts[0] * Fraction(run["time_base"])), study.duration
        )
    except (subprocess.CalledProcessError, ValueError):
        study.cover(
            "sound",
            "Audio could not be decoded.",
            "Review the source stream.",
            "unavailable",
        )
        return
    events = [
        f["start_s"]
        for f in study.findings
        if f["area"] in {"transitions", "graphics", "typography"}
    ]
    events.extend(
        e["time_s"] for e in study.records["evidence"] if e["id"].endswith("-peak")
    )
    speech = list(_segments(upstream["voice"], study.duration))
    music = list(_segments(upstream["music"], study.duration))
    beats = [
        float(t)
        for t in upstream["beats"]
        if type(t) in (int, float) and 0 <= t < study.duration
    ]
    for kind, items in [("voice", speech), ("music", music)]:
        for a, b in items:
            study.add(
                "sound",
                kind + "_candidate",
                a,
                b,
                f"Likely {kind} passage",
                {"duration_s": round(b - a, 3)},
                track="audio",
                method="REA mix classification",
                status="inferred",
            )
    for (_, a), (b, _) in pairwise(speech):
        if b - a >= 0.15:
            study.add(
                "sound",
                "speech_gap",
                a,
                b,
                "Gap between likely speech passages",
                {"duration_s": round(b - a, 3)},
                track="audio",
                method="REA voice intervals",
                status="inferred",
            )
    for quiet, indices in groupby(range(len(db)), lambda i: db[i] < -48):
        if quiet:
            ids = list(indices)
            if len(ids) >= 10:
                study.add(
                    "sound",
                    "quiet_mix",
                    ids[0] * STEP,
                    (ids[-1] + 1) * STEP,
                    "Quiet mix below −48 dBFS",
                    {"duration_s": round(len(ids) * STEP, 3)},
                    track="audio",
                    method="20 ms mono RMS",
                )
    count = 0
    for i, level in transients(db):
        t = i * STEP
        if t >= study.duration:
            continue
        in_voice = any(a <= t < b for a, b in speech)
        values = {
            "peak_block_dbfs": round(level, 2),
            "voice_overlap": in_voice,
            "upstream_candidate": any(
                abs(x - t) < 0.1 for x in upstream["sfx"] if type(x) in (float, int)
            ),
        }
        label = "Transient during likely voice" if in_voice else "Short sound onset"
        if events:
            diff = round(1000 * (t - min(events, key=lambda e: abs(t - e))))
            values["visual_offset_ms"] = diff
            if abs(diff) <= 120:
                label += f" · {diff:+d} ms from a visual cue"
        study.add(
            "sound",
            "transient",
            t,
            t + STEP,
            label,
            values,
            track="audio",
            method="Rise and decay of mono RMS",
            review="Could this be a syllable or a recording noise instead of a designed effect?",
        )
        count += 1
    offsets = []
    if beats:
        for cut in [f for f in study.findings if f["kind"] == "cut_candidate"]:
            t = cut["start_s"]
            dt = round((t - min(beats, key=lambda beat: abs(t - beat))) * 1000)
            offsets.append(dt)
            study.add(
                "sound",
                "beat_proximity",
                t,
                cut["end_s"],
                f"Picture change {dt:+d} ms from estimated beat",
                {"beat_offset_ms": dt},
                track="audio",
                method="Nearest upstream beat",
                status="inferred",
            )
    study.metrics["sound"] = {
        "peak_dbfs": round(peak, 1),
        "rms_dbfs": round(float(10 * np.log10(np.mean(10 ** (db / 10)))), 1),
        "quiet_share": round(float(np.mean(db < -48)), 3),
        "beat_count": len(beats),
        "cut_beat_offsets_ms": offsets,
        "tempo_bpm": upstream["tempo"] if beats else None,
        "envelope_dbfs": [
            round(float(max(db[i : i + 5])), 1) for i in range(0, len(db), 5)
        ],
    }
    study.cover(
        "sound",
        f"{count} short onsets · peak {peak:.1f} dBFS · {len(speech)} possible voice passages.",
        "A nearby cue does not establish intentional sync. "
        + (
            "Beat timing is estimated."
            if beats
            else "Insufficient evidence for beat timing."
        ),
        "observed" if peak > -80 else "insufficient evidence",
    )
