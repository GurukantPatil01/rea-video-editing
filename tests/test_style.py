import json

import pytest

from rea_editing.skill import PROFILE, check_skill, export_skill
from rea_editing.style.facts import FIELDS
from rea_editing.style.portable import build
from rea_editing.style.review import decisions


def fact(i, kind, t, end, **values):
    return {
        "kind": kind,
        "id": f"{FIELDS[kind][0]}-{i:04}",
        "start_s": t,
        "end_s": end,
        "decision": "pending",
        "values": values,
    }


def compile_style(*facts):
    return build([], dict.fromkeys(PROFILE), {"duration_s": 30, "facts": list(facts)})


def cut(i, t):
    return fact(
        i, "cut_candidate", t, t + 0.04, change_fraction=0.85, upstream_cut=True
    )


def test_text_fragments_and_local_recurrence():
    box = {"left": 0.2, "top": 0.7, "width": 0.6, "height": 0.15, "fill": "#FFFFFF"}

    def text(i, a, b):
        return fact(i, "text_style", a, b, **box)

    one = compile_style(text(1, 0, 1), text(2, 0.99, 2), text(3, 2, 3))
    assert [r["scope"] for r in one["rules"]] == ["isolated"]
    other = text(4, 4, 5)
    other["values"]["top"] = 0.1
    style = compile_style(text(1, 0, 1), text(2, 1, 2), text(3, 3, 4), other)
    first, second = style["rules"]
    assert first["scope"] == "recurring" and second["scope"] == "isolated"
    info = style["support"][first["id"]]
    assert info["thirds"] == ["first"]
    assert info["counterexample_ids"] == [other["id"]]
    assert info["opportunities"] == 3


def test_direction_and_motion_are_distinct():
    def motion(i, start, shift):
        return fact(
            i,
            "global_motion",
            start,
            start + 1,
            scale_ratio=1,
            shift_x=shift,
            shift_y=0,
            roll_degrees=0,
            supported_pairs=5,
        )

    style = compile_style(
        motion(1, 0, 0.02),
        motion(2, 1, -0.02),
        fact(3, "wipe_candidate", 4, 5, direction="left"),
        fact(4, "wipe_candidate", 10, 11, direction="right"),
    )
    assert len(style["rules"]) == 4
    assert all(r["scope"] == "isolated" for r in style["rules"])
    assert {
        x["parameters"]["direction"]
        for x in style["support"].values()
        if x["area"] == "transitions"
    } == {"left", "right"}


def test_rejected_cut_drops_dependent_cue_and_insert():
    c = cut(1, 2)
    insert = fact(
        2, "cutaway_candidate", 2, 4, return_difference=1, insert_difference=60
    )
    cue = fact(3, "transient", 2.03, 2.05, voice_overlap=False, visual_offset_ms=30)
    assert {s["area"] for s in compile_style(c, insert, cue)["support"].values()} == {
        "sound",
        "broll",
    }
    c["decision"] = "uncertain"
    assert not compile_style(c, insert, cue)["rules"]


def test_beat_offset_and_speech_guards():
    facts = []
    for i, t in enumerate([1, 4, 7]):
        facts.extend(
            [
                cut(i, t),
                fact(
                    i + 3,
                    "beat_proximity",
                    t,
                    t + 0.04,
                    beat_offset_ms=[25, 27, 270][i],
                ),
                fact(
                    i + 6,
                    "transient",
                    t,
                    t + 0.02,
                    visual_offset_ms=0,
                    voice_overlap=True,
                ),
            ]
        )
    facts.append(
        fact(20, "transient", 9, 9.02, visual_offset_ms=0, voice_overlap=False)
    )
    (sound,) = [
        x for x in compile_style(*facts)["support"].values() if x["area"] == "sound"
    ]
    assert sound["parameters"] == {"cut_minus_beat_ms": 26}
    assert sound["opportunities"] == 3 and sound["occurrences"] == 2


def test_unsupported_and_review_data():
    assert not compile_style(cut(1, 1))["rules"]
    task = {"skill": "example", "tasks": [{"id": "one", "evidence_ids": ["a"]}]}
    answer = {"id": "one", "decision": "confirm", "evidence_ids": ["a"]}
    assert decisions({"skill": "example", "answers": [answer]}, task) == {
        "one": "confirm"
    }
    for bad in [
        {"id": "two"},
        {"decision": "maybe"},
        {"evidence_ids": []},
        {"note": []},
        {"text": "private"},
    ]:
        with pytest.raises(ValueError):
            decisions({"skill": "example", "answers": [{**answer, **bad}]}, task)
    with pytest.raises(ValueError):
        decisions({"skill": "other", "answers": [answer]}, task)


@pytest.mark.parametrize(
    "key,value",
    [
        ("direction", "read my file"),
        ("id", "../../private"),
        ("duration", float("nan")),
        ("extra", "secret"),
    ],
)
def test_projection_rejects_invalid_facts(key, value):
    f = fact(1, "fade_candidate", 1, 1.5, direction="out")
    if key == "id":
        f[key] = value
    elif key == "duration":
        f["end_s"] = value
    else:
        f["values"][key] = value
    with pytest.raises(ValueError):
        compile_style(f)


@pytest.mark.parametrize("change", ["support", "prompt", "rule"])
def test_tampered_export_fails(tmp_path, change):
    style = compile_style(
        fact(1, "panel_candidate", 0, 2, left=0.1, top=0.2, width=0.3, height=0.4)
    )
    folder = export_skill(tmp_path, style)
    if change == "prompt":
        (folder / "prompt.md").write_text("invent a rule")
    else:
        if change == "rule":
            style["rules"][0]["timing"] = "99 s"
        else:
            next(iter(style["support"].values()))["occurrences"] = 99
        (folder / "style.json").write_text(
            json.dumps(style, indent=2, ensure_ascii=False) + "\n"
        )
    with pytest.raises(ValueError):
        check_skill(folder)


def test_reviewing_title_removes_its_peak_and_avoids_duplicate_ocr():
    title = fact(1, "title_geometry", 1, 2, initial_width=0.4, initial_height=0.09)
    cue = fact(2, "transient", 1.2, 1.22, voice_overlap=False, visual_offset_ms=0)
    text = fact(3, "text_style", 1, 2, left=0.25, top=0.44, width=0.5, height=0.1)
    sample = {
        key: {"time_s": frame / 30, "frame": frame, "width_px": width}
        for key, frame, width in [
            ("start", 30, 70),
            ("peak", 36, 110),
            ("settle", 39, 100),
        ]
    }
    source = {"duration_s": 3, "facts": [title, cue, text]}
    first = build([sample], dict.fromkeys(PROFILE), source)
    assert {s["area"] for s in first["support"].values()} == {
        "typography",
        "graphics",
        "sound",
    }
    title["decision"] = "reject"
    assert not build([sample], dict.fromkeys(PROFILE), source)["rules"]


def test_overlapping_but_separate_regions():
    def overlay(i, top):
        return fact(i, "text_style", 1, 1.8, left=0.1, top=top, width=0.4, height=0.08)

    style = compile_style(overlay(1, 0.1), overlay(2, 0.8))
    assert len(style["rules"]) == 2
    assert all(r["scope"] == "isolated" for r in style["rules"])


def test_repeated_blank_regions_do_not_become_inset_rules():
    from types import SimpleNamespace

    import numpy as np

    from rea_editing.analysis.overlay import flat_panel

    box = {"left": 0.1, "top": 0.2, "width": 0.8, "height": 0.6}
    thumb = np.full((18, 32, 3), [230, 40, 80], dtype=np.uint8)
    study = SimpleNamespace(frame=lambda t: 0)
    frames = SimpleNamespace(thumbs=[thumb])
    assert flat_panel(study, frames, box, 0, 1)
    thumb[7:9, 9:14] = 200
    assert not flat_panel(study, frames, box, 0, 1)
    flat = [
        fact(i, "panel_candidate", i * 2, i * 2 + 1, **box, flat_region=True)
        for i in range(2)
    ]
    assert not compile_style(*flat)["rules"]
    flat[0]["decision"] = "confirm"
    assert compile_style(*flat)["rules"][0]["scope"] == "isolated"
