"""Offline source-frame inspector. Only numeric detector output enters the script."""

import json
from html import escape
from pathlib import Path

import cv2
import numpy as np

from .detect import LABELS


def _previews(root, video, start, stop, marks):
    (root / "frames").mkdir()
    tiles = []
    for i, image in video.decode(start, stop):
        scale = min(1, 840 / max(image.shape[:2]))
        preview = cv2.resize(
            image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA
        )
        if not cv2.imwrite(str(root / f"frames/{i:08d}.jpg"), preview):
            raise OSError("could not write the preview frame")
        if i in marks.values():
            scale = 308 / max(preview.shape[:2])
            tile = cv2.resize(preview, None, fx=scale, fy=scale)
            tile = cv2.copyMakeBorder(
                tile, 0, 36, 0, 0, cv2.BORDER_CONSTANT, value=(38, 33, 27)
            )
            label = f"F{i}  {video.time(i):.3f}s"
            cv2.putText(
                tile,
                label,
                (8, tile.shape[0] - 12),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.43,
                (245, 245, 245),
                1,
                cv2.LINE_AA,
            )
            tiles.append(tile)
    if not cv2.imwrite(str(root / "strip.jpg"), np.hstack(tiles)):
        raise OSError("could not write the evidence strip")


def write_report(root, video, manifest, style, rows, item):
    start, stop = manifest["inspection_frames"]
    first, last = manifest["selection_frames"]
    marks = item.marks.copy() if item else {"selected": first}
    if item and item.kind == "title" and item.exit_seen:
        marks["gone"] = item.stop
    _previews(root, video, start, stop, marks)
    title = LABELS[item.kind] if item else "Insufficient evidence"
    path = f"skill/{style['skill']['name']}/SKILL.md"
    summary = f"Source frames {start}–{stop - 1} · {stop - start} inspected · selection {video.time(first):.3f}–{video.time(last):.3f} s"
    details = []
    for rule in style["rules"]:
        details.extend(
            (rule["trigger"], rule["action"], rule["timing"], rule["verify"])
        )
    notes = manifest["warnings"] + style["skill"]["limitations"]
    delta = manifest["max_landmark_delta_frames"]
    if delta is not None:
        notes.append(f"M1 timing comparison — maximum difference of {delta} frames.")
    options = [
        f"{LABELS[c['kind']]} · f{c['start']}–{c['stop'] - 1}"
        + (" · selected" if c["selected"] else "")
        for c in manifest["candidates"]
    ]
    summary_md = [
        "# " + title,
        "",
        summary,
        "",
        f"[Frame viewer](report.html) · [Skill]({path}) · [Measurements](frames.json)",
        "",
        *details,
        "",
        "## Key frames",
        "",
        *[f"- {role} · f{i} · {video.time(i):.6f} s" for role, i in marks.items()],
        "",
        "![Source landmarks](strip.jpg)",
        "",
        "## Review",
        "",
        *["- " + s for s in options + notes],
        "",
    ]
    (root / "EDITING.md").write_text("\n".join(summary_md), encoding="utf-8")
    buttons = "".join(
        f'<button data-frame="{i}"><img src="frames/{i:08d}.jpg" alt="{name}"><strong>{name.title()}</strong> · f{i}</button>'
        for name, i in marks.items()
    )
    data = [rows[i] for i in range(start, stop)]
    css = Path(__file__).parents[1].joinpath("report.css").read_text()
    page = f"""<!DOCTYPE html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>REA Editing · {title}</title><style>{css}
h1{{font-size:clamp(32px,5vw,52px)}} .eyebrow{{margin-top:26px}} .stats{{margin-bottom:18px}}
.viewer{{display:grid;grid-template-columns:1.8fr 1fr;gap:30px;align-items:center}}
#pic{{background:#172331;max-height:385px;object-fit:contain}}
.controls,.marks{{display:flex;align-items:center;gap:12px;margin-top:14px}}
input{{flex:1;min-width:0;accent-color:#006c5d}}
button{{font:inherit;font-size:14px;cursor:pointer;border:1px solid #c4ccca;background:white;color:#18252b;border-radius:8px;padding:6px 13px}}
button:hover,button:focus-visible,button.active{{border-color:#007565;background:#d7eee8}}
.marks button{{padding:5px;flex:1;min-width:0}} .marks img{{margin-bottom:4px}}
output{{display:block;font-size:28px;font-weight:650;letter-spacing:-.03em}}#readout{{font-variant-numeric:tabular-nums}}
#readout div{{display:flex;justify-content:space-between;border-top:1px solid #d5dad9;padding:9px 0;gap:8px}}
#chart{{width:100%;height:72px;margin-top:8px}}footer{{padding-top:20px}}
@media(max-width:720px){{.viewer{{grid-template-columns:1fr;gap:14px}}.marks{{display:grid;grid-template-columns:1fr 1fr}}}}
</style>
<header><b>REA <span>Editing</span></b><a href="{path}">Open skill ↗</a></header>
<main><div class="eyebrow">EFFECT STUDY &nbsp; / &nbsp; FRAME INSPECTION</div>
<h1>{title}</h1><div class="stats">{summary}</div>
<section><div class="viewer"><div><img id="pic" alt="Selected source frame" src="frames/{first:08d}.jpg">
<div class="controls"><button id="prev" aria-label="Previous frame">←</button>
<input type="range" aria-label="Source frame" min="{start}" max="{stop - 1}" value="{first}" id="slider">
<button id="next" aria-label="Next frame">→</button></div></div>
<div><output id="timestamp" for="slider"></output><div id="readout"></div>
<div class="eyebrow" id="metric"></div><svg id="chart" viewBox="0 0 320 72" preserveAspectRatio="none" aria-label="Measurement across frames"></svg></div></div>
<div class="marks">{buttons}</div></section>
<section><h2>Editing guidance</h2><p>{escape(" ".join(details))}</p><ul>{"".join("<li>" + escape(s) + "</li>" for s in notes)}</ul></section>
<section><h2>Detected candidates</h2><ul>{"".join("<li>" + escape(s) + "</li>" for s in options) or "<li>No supported candidate at this selection.</li>"}</ul></section>
<footer><a href="strip.jpg">Frame strip</a><a href="frames.json">Frame data</a><a href="timeline.json">Timeline</a><a href="EDITING.md">Agent summary</a></footer></main>
<script>const frames={json.dumps(data)},kind={json.dumps(item.kind if item else "unknown")};
"""
    page += Path(__file__).with_name("viewer.js").read_text() + "</script></html>"
    (root / "report.html").write_text(page, encoding="utf-8")
