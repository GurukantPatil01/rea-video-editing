"""Editor-neutral suggestions. Parameters are measured summaries, never defaults."""

from statistics import median


def recipe(kind, group, cue):
    def mid(values):
        return round(median(values), 6)

    def value(key):
        return mid(f["values"][key] for f in group)

    def params(*keys):
        return {k: value(k) for k in keys}

    duration = round(mid(f["end_s"] - f["start_s"] for f in group), 4)
    span = {"duration_s": duration}
    first = group[0]["values"]
    if kind == "shot_interval":
        lengths = [f["end_s"] - f["start_s"] for f in group]
        lo, hi = round(min(lengths), 6), round(max(lengths), 6)
        return (
            {**span, "min_s": lo, "max_s": hi},
            "When successive ideas or actions each have a clear visual beat,",
            "cut to a new view as the next beat begins.",
            f"Aim near {duration:g} s per view"
            + (f" (observed range {lo:g}–{hi:g} s)." if hi != lo else "."),
            "Let an unfinished action or readable line run longer. Do not cut just to meet the interval.",
            "Compare the median spacing in that passage and watch the cuts with the narration.",
        )
    if kind == "global_motion":
        p = params("scale_ratio", "shift_x", "shift_y", "roll_degrees")
        rotate = (
            f" Rotate by {p['roll_degrees']:+g}° (positive clockwise)."
            if abs(p["roll_degrees"]) >= 1.5
            else ""
        )
        return (
            {**p, **span},
            "When a stable shot needs a change of emphasis and has room to reframe,",
            f"move the image about its center to {p['scale_ratio']:g}× its starting scale and shift by {p['shift_x']:+.2%} of width and {p['shift_y']:+.2%} of height.{rotate}",
            f"Start on the new emphasis cue and reach the end framing over about {duration:g} s.",
            "Skip if subject motion already conveys the change or the move would expose borders.",
            "Compare initial and final framing. Check face clearance, edges and resolution.",
        )
    if kind == "title_geometry":
        p = params("initial_width", "initial_height")
        return (
            p,
            "For a new short title on a plain card,",
            f"center the title in the frame. At first visibility, the lettering measured {p['initial_width']:.2%} of frame width by {p['initial_height']:.2%} of frame height. Fit the width first and preserve proportions.",
            "If pairing with an entrance, divide the opening width by its starting scale ratio to get the settled width. Follow the script for the hold.",
            "Skip for captions or long headings. Preserve the new typeface and safe area.",
            "Check visible letters rather than the font size. A scale animation uses these opening bounds only once.",
        )
    if kind == "text_style":
        p = params("left", "top", "width", "height")
        for key in ("fill", "stroke"):
            if key in first:
                p[key] = first[key]
        cross = bool(first.get("cuts_crossed"))
        color = "".join(
            f" Try {label} {p[k]}."
            for k, label in [("fill", "fill"), ("stroke", "outline")]
            if k in p
        )
        return (
            {**p, "crosses_cut": cross},
            "For a short overlay that belongs to a phrase or label,",
            f"place its visible box near ({p['left']:.1%}, {p['top']:.1%}), about {p['width']:.1%} wide and {p['height']:.1%} high.{color}",
            "Follow the new phrase onset and end."
            + (
                " Keep the layer continuous across a picture cut within that phrase."
                if cross
                else ""
            ),
            "Skip scene text. Reflow long copy and protect faces and brand contrast.",
            "Check that the words belong to the new script and remain readable through every background change.",
        )
    if kind == "cut_candidate":
        return (
            {},
            "At a clear change of idea, action or viewpoint,",
            "switch directly to the next picture.",
            "End the outgoing shot at the incoming shot’s first frame, with no visual overlap.",
            "Skip if the action needs continuity or a motivated transition already occupies the boundary.",
            "Step across the join and check continuity and speech.",
        )
    if kind in ("fade_candidate", "wipe_candidate"):
        d = first["direction"]
        if kind == "fade_candidate":
            action = "fade " + (
                "the outgoing image to dark"
                if d == "out"
                else "the incoming image up from dark"
            )
            timing = "End at" if d == "out" else "Begin at"
            trigger = "When a section break warrants a pause,"
        else:
            action = f"reveal the new image with a mask moving {d}"
            timing = "Begin at"
            trigger = "When the next view follows a directional reveal,"
        return (
            {**span, "direction": d},
            trigger,
            action + ".",
            f"{timing} the break. Allow about {duration:g} s.",
            "Skip over continuous action, or if the change looks like natural camera exposure or occlusion.",
            "Scrub both endpoints and check that the intended layer fully resolves.",
        )
    if kind == "cutaway_candidate":
        return (
            span,
            "When a specific detail in the script has matching footage,",
            "cut away to that detail, then return to the established view.",
            f"Enter on the detail cue and allow about {duration:g} s before returning. Keep narration continuous where appropriate.",
            "Skip without a relevant asset or if the main action must stay visible.",
            "Confirm that the insert illustrates the words and the return preserves continuity.",
        )
    if kind == "panel_candidate":
        p = params("left", "top", "width", "height")
        return (
            {**p, **span},
            "When a secondary view must remain visible alongside the main action,",
            f"try an inset at ({p['left']:.1%}, {p['top']:.1%}), sized {p['width']:.1%} × {p['height']:.1%} of the canvas.",
            f"Show on the comparison cue for roughly {duration:g} s.",
            "Skip decorative stickers or any placement covering essential content.",
            "Check both views are legible and the inset preserves its aspect ratio.",
        )
    if kind == "graphic_translation":
        p = params("initial_x", "initial_y", "final_x", "final_y")
        dt = mid(f["values"]["arrival_s"] - f["start_s"] for f in group)
        return (
            {**p, "travel_s": dt},
            "When a standalone graphic guides attention to a new point,",
            f"move its center from ({p['initial_x']:.1%}, {p['initial_y']:.1%}) to ({p['final_x']:.1%}, {p['final_y']:.1%}).",
            f"Start at the cue and arrive after approximately {dt:g} s.",
            "Skip natural subject movement and avoid covering text along the path.",
            "Compare center positions at departure and arrival. Check the entire graphic stays visible.",
        )
    if kind == "rendered_look":
        p = params("luma", "saturation", "contrast_p95_p05")
        rgb = first["dominant_rgb"]
        cue = (
            "For flat graphic backgrounds with a similar palette,"
            if p["contrast_p95_p05"] < 10
            else "For shots with a similar subject and lighting,"
        )
        return (
            {**p, "example_rgb": rgb},
            cue,
            f"compare against a dominant tone such as {rgb}, mean luma {p['luma']:g}/255, saturation {p['saturation']:.1%} and 5th–95th percentile luma spread {p['contrast_p95_p05']:g}/255.",
            "Balance comparable shots together before fine-tuning each cut. Treat these as rendered appearance targets.",
            "Avoid a global tint. Protect skin tones, neutrals, brand colors and highlight detail.",
            "Compare representative frames and scopes. Never use saturation or brightness readings as filter percentages.",
        )
    if kind == "speech_gap":
        return (
            span,
            "Between distinct spoken thoughts,",
            "preserve a natural breath and room tone.",
            f"Use about {duration:g} s as a comparison for the pause.",
            "Skip if the delivery is continuous. A speech gap can contain other audio.",
            "Listen for chopped consonants and unnatural pauses.",
        )
    offset = mid(f["offset"] for f in group)
    relation = (
        "at"
        if not offset
        else f"{abs(offset):g} ms " + ("before" if offset < 0 else "after")
    )
    if kind == "beat_proximity":
        return (
            {"cut_minus_beat_ms": offset},
            "When the new edit has a clear beat and a motivated change of shot,",
            "try aligning that cut to the nearest beat.",
            f"Place the change {relation} the beat, allowing for beat estimation error.",
            "Skip uncertain beats and prioritize action or speech over musical alignment.",
            "Check the new waveform and audition the join.",
        )
    if kind != "transient":
        raise ValueError("unsupported technique")
    if abs(offset) < 20:
        relation = "at"
    return (
        {
            "onset_minus_cue_ms": offset,
            "suggested_offset_ms": 0 if abs(offset) < 20 else offset,
        },
        f"When a {cue} deserves a sound accent,",
        "try a short, original or cleared sound that suits the new material.",
        f"Place its onset approximately {relation} the {cue}. The detector uses 20 ms blocks. Treat smaller differences as simultaneous.",
        "Skip if it competes with speech, duplicates another hit or the cue is absent.",
        "Audition at normal speed and check the onset against the picture. Set gain by ear for this mix.",
    )
