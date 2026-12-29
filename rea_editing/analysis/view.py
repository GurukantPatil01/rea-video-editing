"""Render analysis findings and an offline one-second navigator."""

import json
from html import escape
from pathlib import Path

from .study import AREAS


def study_view(study):
    cards = []
    md = [
        "## Evidence by category",
        "",
        "[All findings](analysis.json) · [One-second timeline](report.html#explore)",
        "",
    ]
    findings = study["findings"]
    for area, info in study["areas"].items():
        items = [item for item in findings if item["area"] == area]
        md.extend([f"### {info['name']}", "", info["summary"], "", info["limit"], ""])
        evidence = []
        for item in items:
            key = item["id"]
            interval = f"{item['start_s']:.3f}–{item['end_s']:.3f} s"
            text = escape(item["label"])
            review = (
                f'<p class="review">{escape(item["review"])}</p>'
                if item["review"]
                else ""
            )
            metrics = " · ".join(
                f"{k.replace('_', ' ')} {v}" for k, v in item["metrics"].items()
            )
            evidence.append(f"""<article id="{key}">
            <a href="#explore" data-jump="{int(item["start_s"])}">{interval}</a>
            <div><b>{text}</b><small>{item["status"]} · {escape(item["method"])}</small>
            <small>{escape(metrics)}</small>{review}</div></article>""")
            if len(items) <= 10 or item is items[0]:
                md.append(
                    f"- [{interval}](report.html#{key}) {item['label']} ({item['status']})"
                )
        if len(items) > 10:
            md.append(f"- [View all {len(items)} findings](report.html#area-{area})")
        md.append("")
        extra = ""
        if area == "color":
            extra = (
                '<div class="swatches">'
                + "".join(
                    f'<a href="#{p["id"]}" title="{p["colors"][0]}" style="background:{p["colors"][0]}"></a>'
                    for p in study["metrics"]["palette"]
                )
                + "</div>"
            )
        if area == "sound" and "sound" in study["metrics"]:
            audio = study["metrics"]["sound"]
            extra = f"<p>Mix RMS {audio['rms_dbfs']} dBFS · quiet {audio['quiet_share']:.0%} · {audio['beat_count']} estimated beats</p>"
        cards.append(f"""<details id="area-{area}"><summary><b>{info["name"]}</b>
        <span>{escape(info["summary"])}</span><em>{info["status"]}</em></summary>
        <p class="review">{escape(info["limit"])}</p>{extra}{"".join(evidence)}</details>""")
    timeline = {
        "names": AREAS,
        "seconds": study["seconds"],
        "findings": findings,
        "levels": study["metrics"].get("sound", {}).get("envelope_dbfs", []),
    }
    # Data comes from the fixed detector vocabulary. Escape script terminators defensively.
    payload = json.dumps(timeline, allow_nan=False, separators=(",", ":")).replace(
        "<", "\\u003c"
    )
    script = Path(__file__).with_name("explore.js").read_text()
    css = Path(__file__).with_name("explore.css").read_text()
    html = f"""<section id="explore">
    <div class="explorer">
    <div><img id="still" src="seconds/0.jpg" alt="Midpoint preview of selected second">
    <div class="transport"><button id="back" aria-label="Previous second">←</button>
    <output id="interval" for="scrub"></output><button id="forward" aria-label="Next second">→</button></div></div>
    <div class="lanes"><div id="tracks"></div><input id="scrub" type="range" min="0" max="{len(study["seconds"]) - 1}" value="0" aria-label="Selected second"></div>
    </div>
    <div class="eyebrow">ACTIVE IN THIS SECOND</div><div id="hits"></div>
    <p class="hint">Use the slider or click any track. Times link to the supporting measurements.</p>
    </section><section id="findings"><h2>Evidence by category</h2>{"".join(cards)}</section>
    <script>const study={payload};{script}</script>"""
    return html, css, md
