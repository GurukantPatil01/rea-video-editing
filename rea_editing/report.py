"""Human and agent views of the same validated timeline."""

from html import escape
from pathlib import Path

from .analysis.view import study_view
from .skill import ROLES
from .style.facts import AREAS
from .style.rules import summary as support_summary


def _strip(example):
    key = f"title-{example['start']['frame']:06d}"
    frames = []
    for role in ROLES:
        p = example[role]
        src = f"evidence/{key}-{role}.jpg"
        frames.append(f"""<figure>
        <a href="{src}"><img src="{src}" alt="{role} at frame {p["frame"]}"></a>
        <figcaption><strong>{role.title()} · {p["width_px"]} px</strong>
        <span>f{p["frame"]} &nbsp; {p["time_s"]:.3f} s</span></figcaption></figure>""")
    return f'<div id="{key}" class="strip">{"".join(frames)}</div>'


def report(folder, records, style, warnings, study, review):
    explorer, extra_css, analysis_md = study_view(study)
    run = records["run"]
    name = style["skill"]["name"]
    path = f"skill/{name}/SKILL.md"
    events = records["events"]
    samples = style["observations"]
    n = len(samples)
    title = "Editing analysis"
    summary = f"{run['duration_s']:.3f} s · {run['frames']} frames · {study['metrics']['pacing']['intervals']} picture intervals · {n} title entrances"
    notes = style["skill"]["limitations"] + warnings
    md = [
        "# " + title,
        "",
        summary,
        "",
        f"[Standalone skill]({path}) · [Timeline](timeline.json) · [Report](report.html)",
        "",
    ]
    prompt = f"skill/{name}/prompt.md"
    md.extend([f"[Paste-ready prompt]({prompt}) · [Review tasks](review.json)", ""])
    md.extend(analysis_md)
    sections = []
    sections.append(
        f'<section id="rules"><h2>Reusable techniques · {len(style["rules"])}</h2><p><a href="{prompt}">Open prompt</a> · <a href="review.json">Review tasks</a></p><p class="hint">Choose by content cue. Single examples are optional. Counts describe comparable detections. Source thirds refer to the start of each occurrence.</p>'
    )
    if style["rules"]:
        options = "".join(
            f'<option value="{key}">{label}</option>' for key, label in AREAS.items()
        )
        sections.append(f"""<form id="filters" hidden>
        <select aria-label="Editing category" id="category"><option value="">All categories</option>{options}</select>
        <select aria-label="Recurrence" id="scope"><option value="">All techniques</option>
        <option value="recurring">Recurring</option><option value="isolated">Optional one-off</option></select>
        <button type="reset">Clear filters</button><output id="match-count" aria-live="polite"></output></form>""")
    for rule in style["rules"]:
        info = style["support"][rule["id"]]
        scope = "optional one-off" if rule["scope"] == "isolated" else "recurring"
        label = (
            f"{AREAS[info['area']]} · {info['technique'].replace('_', ' ')} · {scope}"
        )
        counts = support_summary(info)
        text = [
            rule["trigger"],
            rule["action"],
            rule["timing"],
            *rule["exceptions"],
            rule["verify"],
        ]
        md.extend(
            [
                "## " + label,
                "",
                counts,
                "",
                *text,
                "",
                " · ".join(
                    f"[{key}](report.html#{key})" for key in rule["event_ids"][:8]
                ),
                "",
            ]
        )
        strips = []
        for sample in samples:
            key = f"title-{sample['start']['frame']:06d}"
            if key in rule["event_ids"]:
                strips.append(_strip(sample))
                md.append(
                    f"- [{key}](report.html#{key}) — "
                    + ", ".join(
                        f"{r} f{sample[r]['frame']} ({sample[r]['width_px']} px)"
                        for r in ROLES
                    )
                )
        md.append("")
        links = []
        for heading, ids in [
            ("Examples", rule["event_ids"]),
            ("Cue anchors", info["anchor_ids"]),
            ("Other candidates", info["counterexample_ids"]),
        ]:
            if ids:
                anchors = " · ".join(f'<a href="#{k}">{k}</a>' for k in ids[:8])
                links.append(f"<small>{heading} · {anchors}</small>")
        sections.append(
            f'<details id="{rule["id"]}" data-area="{info["area"]}" data-scope="{rule["scope"]}"><summary><b>{AREAS[info["area"]]}</b><span>{info["technique"].replace("_", " ")} · {counts}</span><em>{scope}</em></summary><p>{" ".join(map(escape, text))}</p>{"".join(links)}{"".join(strips)}</details>'
        )
    sections.append("</section>")
    if review["tasks"]:
        sections.append(
            '<section id="review"><h2>Review the evidence</h2><p class="hint">These questions apply to candidate techniques. Decisions can be submitted separately with the review command.</p>'
        )
        for task in review["tasks"]:
            key = task["id"]
            images = "".join(
                f'<a href="{p["path"]}"><img loading="lazy" src="{p["path"]}" alt="Frame {p["frame"]}"><small>{p["time_s"]:.3f} s</small></a>'
                for p in task["strip"]
            )
            related = " · ".join(
                f'<a href="#{x["id"]}">{x["id"]}</a>'
                for x in task["nearby"] + task["audio"]
            )
            sections.append(
                f'<details><summary><b>{key}</b><span>{escape(task["question"])}</span></summary><div class="review-strip">{images}</div><small><a href="#{key}">Measurement</a> · {related}</small></details>'
            )
        sections.append("</section>")
    md.extend(
        [
            "## Limits and warnings",
            "",
            *["- " + note for note in notes],
            "",
            "## Evidence",
            "",
            "Frame indices start at zero. Widths measure the visible glyph band. Text cues from upstream may span multiple appearances.",
            "",
            "[Source analysis](upstream/VIDEO.md) · [Run metadata](manifest.json)",
            "",
        ]
    )
    (folder / "EDITING.md").write_text("\n".join(md), encoding="utf-8")
    rows = []
    finding_ids = {f["id"] for f in study["findings"]}
    for event in events:
        key = event["id"]
        if event["kind"] == "title_pop_candidate" or key in finding_ids:
            key = f'<a href="#{key}">{key}</a>'
        rows.append(f"""<tr><td>{event["start_s"]:.3f} – {event["end_s"]:.3f}</td>
        <td>{event["kind"].replace("_", " ")}</td><td>{key}</td></tr>""")
    css = Path(__file__).with_name("report.css").read_text()
    page = f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>REA Editing · {title}</title><style>{css}{extra_css}</style>
<header><b>REA <span>Editing</span></b><a href="{path}">Open skill ↗</a></header>
<main>
<div class="eyebrow">REFERENCE STUDY &nbsp; / &nbsp; WHOLE VIDEO</div>
<h1>{title}</h1><div class="stats">{summary}<br><a href="#rules">{len(style["rules"])} reusable techniques</a> · <a href="{prompt}">Open prompt ↗</a></div>
<nav aria-label="Report sections"><a href="#explore">Timeline preview</a><a href="#findings">Evidence</a>
<a href="#rules">Techniques</a>{'<a href="#review">Review</a>' if review["tasks"] else ""}<a href="#timeline">Event list</a></nav>
{explorer}
{"".join(sections)}
<section><h2>Limits and warnings</h2><ul>{"".join("<li>" + escape(note) + "</li>" for note in notes)}</ul></section>
<section id="timeline"><h2>Event timeline</h2><p>Seconds from the first frame. Frame indices start at zero.
Shot rows preserve the upstream split. Pacing intervals use local checks. Upstream text candidates may span separate entrances.</p>
<table><thead><tr><th>Interval (s)</th><th>Event</th><th>Evidence ID</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table></section>
<footer><a href="analysis.json">Analysis JSON</a><a href="timeline.json">Timeline JSON</a> <a href="EDITING.md">Agent summary</a>
<a href="upstream/report.html">Upstream report</a> <a href="manifest.json">Run metadata</a></footer>
</main></html>"""
    (folder / "report.html").write_text(page, encoding="utf-8")
