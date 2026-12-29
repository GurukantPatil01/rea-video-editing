"""Coordinate whole-reference analysis while leaving the upstream files untouched."""

from ..titles import analyze_titles
from ..upstream.adapter import analysis_inputs
from .audio import sound
from .frames import inspect
from .overlay import graphics, layout, typography
from .picture import boundaries, camera, color, pace
from .study import Study


def analyze_edit(source, folder, clock, records):
    study = Study(records, clock)
    upstream = analysis_inputs(folder / "upstream")
    frames = inspect(source, study, folder)
    analyze_titles(source, clock, records, folder, lines=frames.lines)
    titles = [
        event for event in records["events"] if event["kind"] == "title_pop_candidate"
    ]
    bounds = boundaries(study, frames, upstream)
    pace(study, frames, bounds)
    camera(study, frames, bounds, upstream)
    color(study, frames, bounds)
    typography(study, frames, bounds, upstream, titles)
    graphics(study, frames, upstream, titles)
    layout(study, frames, bounds, upstream)
    sound(study, source, upstream)
    records["events"].sort(key=lambda event: event["start_s"])
    return study.finish()


def numeric_profile(study):
    """Small allowlist of reference observations. No media, captions or analyst prose."""
    items = study["findings"]

    def count(kind):
        return sum(item["kind"] == kind for item in items)

    def values(field):
        return [item["metrics"][field] for item in items if field in item["metrics"]]

    def average(field):
        raw = values(field)
        return round(sum(raw) / len(raw), 3) if raw else None

    return {
        "median_shot_s": study["metrics"]["pacing"]["median_s"],
        "camera_scale": average("scale_ratio"),
        "text_height_fraction": average("line_height"),
        "cuts": count("cut_candidate"),
        "fades": count("fade_candidate"),
        "wipes": count("wipe_candidate"),
        "cutaways": count("cutaway_candidate"),
        "translations": count("graphic_translation"),
        "luma": average("luma"),
        "saturation": average("saturation"),
        "transients": count("transient") if "sound" in study["metrics"] else None,
        "peak_dbfs": study["metrics"].get("sound", {}).get("peak_dbfs"),
    }
