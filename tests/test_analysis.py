import json
from importlib.util import find_spec
from pathlib import Path

import cv2
import numpy as np
import pytest

from rea_editing.__main__ import analyze
from rea_editing.analysis import audio
from rea_editing.analysis.frames import Frames, transform
from rea_editing.analysis.picture import boundaries, inserts, wipes
from rea_editing.analysis.study import AREAS, Study
from rea_editing.evaluate import evaluate
from rea_editing.records import validate
from rea_editing.skill import check_skill
from scripts.make_study import generate


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    work = tmp_path_factory.mktemp("m3 study")
    source = work / "study.mp4"
    generate(source)
    root = work / "review"
    skill, manifest = analyze(
        source, root, ocr=find_spec("rapidocr_onnxruntime") is not None
    )
    timeline = json.loads((root / "timeline.json").read_text())
    validate(timeline)
    return (
        root,
        skill,
        manifest,
        timeline,
        json.loads((root / "analysis.json").read_text()),
    )


def test_complete_navigation_and_evidence(sample):
    root, _, manifest, timeline, data = sample
    assert set(manifest["coverage"]) == set(data["areas"]) == set(AREAS)
    assert all(v["status"] == "observed" for v in data["areas"].values())
    assert len(data["seconds"]) == 13
    assert data["seconds"][-1]["end_s"] == 12.375
    assert len(list((root / "seconds").glob("*.jpg"))) == 13
    assert len({e["id"] for e in timeline["events"]}) == len(timeline["events"])
    for slot in data["seconds"]:
        expected = {
            x["id"]
            for x in timeline["events"]
            if x["start_s"] < slot["end_s"] and slot["start_s"] < x["end_s"]
        }
        assert set(slot["event_ids"]) == expected
    report = (root / "report.html").read_text()
    for finding in data["findings"]:
        assert f'id="{finding["id"]}"' in report
    for point in timeline["evidence"]:
        if point["source"].startswith("analysis.json"):
            _, idx, _, key = point["source"].split("/")[1:]
            assert data["findings"][int(idx)]["metrics"][key] == point["value"]


def test_controlled_visual_edit(sample):
    *_, data = sample

    def items(kind):
        return [x for x in data["findings"] if x["kind"] == kind]

    assert [round(x["start_s"] * 24) for x in items("cut_candidate")] == [
        48,
        96,
        126,
        166,
        210,
        258,
    ]
    assert data["metrics"]["pacing"]["median_s"] == pytest.approx(44 / 24, abs=0.001)
    assert len(items("fade_candidate")) == 1
    assert len(items("global_motion")) == 1
    assert items("global_motion")[0]["metrics"]["scale_ratio"] == pytest.approx(
        4 / 3, abs=0.05
    )
    assert len(items("cutaway_candidate")) == 1
    candidate = items("cutaway_candidate")[0]
    assert candidate["status"] == "inferred" and candidate["review"]
    assert candidate["start_s"] == 4 and candidate["end_s"] == 5.25
    assert len(items("graphic_translation")) == 1
    assert len(items("title_animation")) == 2
    assert len(data["metrics"]["palette"]) == 7
    assert len(items("rendered_look")) == 7


def test_overlay_and_sound_overlap(sample):
    _, _, manifest, _, data = sample
    findings = data["findings"]
    if manifest["run"]["ocr"]:
        assert any(
            f["kind"] == "text_style" and f["metrics"]["cuts_crossed"] == 1
            for f in findings
        )
    hits = [x for x in findings if x["kind"] == "transient"]
    assert [x["start_s"] for x in hits] == pytest.approx(
        [i / 24 for i in (9, 48, 96, 126, 171, 210, 267)], abs=0.021
    )
    assert data["metrics"]["sound"]["beat_count"] == 0
    assert (
        len(
            {
                x["area"]
                for x in findings
                if x["id"] in data["seconds"][4]["finding_ids"]
            }
        )
        >= 5
    )


def test_numeric_skill_only(sample):
    _, skill, _, _, _ = sample
    style = check_skill(skill)
    assert style["reference_profile"]["transients"] == 7
    for p in skill.rglob("*"):
        if p.is_file():
            assert "FIELD NOTES" not in p.read_text()
            assert "THE RIDGE" not in p.read_text()


def _scene(images):
    times = [i / 24 for i in range(len(images))]
    rows = {
        i: {
            "luma": float(x.mean()),
            "change": float((cv2.absdiff(images[i - 1], x) > 45).mean()) if i else 0,
        }
        for i, x in enumerate(images)
    }
    records = {"run": {"duration_s": len(images) / 24}, "events": [], "evidence": []}
    return Study(records, (None, list(range(len(images))), times)), Frames(
        rows, [], images, [], []
    )


def test_flash_and_fast_change_not_counted_as_cuts():
    dark = np.zeros((18, 32, 3), dtype=np.uint8)
    light = dark + 245
    s, f = _scene([dark] * 6 + [light] + [dark] * 7)
    assert boundaries(s, f, {"shots": []}) == [0, 14]
    assert s.findings[0]["kind"] == "flash_candidate"
    rng = np.random.default_rng(12)
    s, f = _scene(
        [rng.integers(0, 255, (18, 32, 3), dtype=np.uint8) for _ in range(12)]
    )
    assert boundaries(s, f, {"shots": []}) == [0, 12]


def test_grade_change_does_not_prove_broll():
    image = np.random.default_rng(4).integers(0, 140, (18, 32, 3), dtype=np.uint8)
    s, f = _scene([image] * 10 + [image + 80] * 10 + [image] * 10)
    assert inserts(s, f, [0, 10, 20, 30]) == 0


def test_wipe_and_static_negative():
    images = []
    for x in range(0, 33, 4):
        image = np.zeros((18, 32, 3), dtype=np.uint8)
        image[:, :x] = 210
        images.append(image)
    assert list(wipes(images)) == [(1, 9, "right")]
    assert not list(wipes([images[0]] * 10))


def test_foreground_motion_is_not_global():
    gray = np.zeros((160, 280), dtype=np.uint8)
    gray[50:100, 100:160] = np.random.default_rng(0).integers(
        0, 255, (50, 60), dtype=np.uint8
    )
    assert transform(gray, np.roll(gray, 6, axis=1)) is None


def test_voice_overlap_and_beat_uncertainty(monkeypatch):
    study, _ = _scene([np.zeros((18, 32, 3), dtype=np.uint8)] * 48)
    study.records["run"].update(audio_stream=True, time_base="1/24")
    study.add(
        "transitions",
        "cut_candidate",
        0.5,
        0.55,
        "candidate",
        {"frame": 12},
        method="test",
    )
    levels = np.full(100, -60.0)
    levels[25:27] = -9
    monkeypatch.setattr(audio, "levels", lambda *_: (levels, -7.0))
    audio.sound(
        study,
        None,
        {
            "beats": [0.49],
            "tempo": None,
            "voice": [[0, 0.6], [1.1, 1.9]],
            "sfx": [],
            "music": [],
        },
    )
    hits = {f["kind"]: f for f in study.findings}
    assert hits["transient"]["metrics"]["voice_overlap"]
    assert hits["transient"]["review"]
    assert hits["speech_gap"]["metrics"]["duration_s"] == 0.5
    assert hits["beat_proximity"]["metrics"]["beat_offset_ms"] == 10
    assert not list(audio.transients(np.full(100, -55.0)))


def test_persistent_panel_and_small_sticker():
    from rea_editing.analysis.overlay import layout

    study, frames = _scene([np.zeros((18, 32, 3), dtype=np.uint8)] * 48)
    layout(
        study,
        frames,
        [0, 24, 48],
        {
            "stickers": [
                {"t0": 0.2, "t1": 1.8, "bbox": [0.6, 0.25, 0.3, 0.2]},
                {"t0": 0.5, "t1": 1.5, "bbox": [0.1, 0.25, 0.1, 0.1]},
            ]
        },
    )
    assert [x["kind"] for x in study.findings] == [
        "panel_candidate",
        "sticker_candidate",
    ]
    assert all(x["status"] == "inferred" and x["review"] for x in study.findings)


def test_eight_area_export_and_prompt(sample):
    root, folder, manifest, timeline, study = sample
    style = check_skill(folder)
    assert style["version"] == 2
    assert style["rules"] == timeline["rules"]
    assert all(manifest["rule_counts"].values())
    assert {s["area"] for s in style["support"].values()} == set(AREAS)
    events = {e["id"]: e for e in timeline["events"]}
    facts = {f["id"]: f for f in style["reference"]["facts"]}
    findings = {f["id"]: f for f in study["findings"]}
    for key, f in facts.items():
        assert f["start_s"] == events[key]["start_s"]
        assert f["end_s"] == events[key]["end_s"]
        assert f["values"].items() <= findings[key]["metrics"].items()
    report = (root / "report.html").read_text()
    for rule in style["rules"]:
        info = style["support"][rule["id"]]
        assert f'id="{rule["id"]}"' in report
        assert set(info["evidence_ids"]) <= {e["id"] for e in timeline["evidence"]}
        assert info["occurrences"] == len(rule["event_ids"])
        assert info["opportunities"] == info["occurrences"] + len(
            info["counterexample_ids"]
        )
        assert (info["occurrences"] == 1) == (rule["scope"] == "isolated")
        for key in rule["event_ids"] + info["anchor_ids"] + info["counterexample_ids"]:
            assert key in events and (key in facts or key.startswith("title-"))
        for path in ("prompt.md", "SKILL.md"):
            text = (folder / path).read_text()
            for value in [
                rule["id"],
                rule["trigger"],
                rule["timing"],
                rule["action"],
                *rule["exceptions"],
                rule["verify"],
            ]:
                assert value in text
    by_kind = {s["technique"]: s for s in style["support"].values()}
    assert by_kind["cutaway_candidate"]["parameters"]["duration_s"] == 1.25
    assert by_kind["graphic_translation"]["parameters"]["travel_s"] == 1.25
    assert by_kind["title_geometry"]["parameters"]["initial_width"] == pytest.approx(
        264 / 640
    )
    (hits,) = [s for s in style["support"].values() if s["context"] == "hard cut"]
    assert (hits["occurrences"], hits["opportunities"]) == (4, 6)
    assert by_kind["title_pop"]["parameters"]["peak_s"] == pytest.approx(
        1 / 6, abs=1e-6
    )


def test_review_rebuild_preserves_conflicts_and_notes_locally(sample, tmp_path):
    from rea_editing.style.review import revise

    root, folder, _, timeline, _ = sample
    review = json.loads((root / "review.json").read_text())
    evidence = {e["id"] for e in timeline["evidence"]}
    for task in review["tasks"]:
        assert set(task["evidence_ids"]) <= evidence
        assert task["strip"] and all(
            (root / p["path"]).is_file() for p in task["strip"]
        )
    task = next(t for t in review["tasks"] if t["kind"] == "cutaway_candidate")
    assert task["nearby"] and task["audio"]
    answer = {
        "id": task["id"],
        "evidence_ids": task["evidence_ids"][:1],
        "decision": "confirm",
        "note": "PRIVATE /tmp/input.mp4",
    }
    data = {"skill": folder.name, "answers": [answer, {**answer, "decision": "reject"}]}
    path = tmp_path / "answers.json"
    path.write_text(json.dumps(data))
    output = tmp_path / "revised"
    new = revise(root, path, output)
    log = json.loads((output / "review-log.json").read_text())
    assert log["input"] == data and log["decisions"][task["id"]] == "conflict"
    assert new.name != folder.name
    assert not any(s["area"] == "broll" for s in check_skill(new)["support"].values())
    assert any(s["area"] == "broll" for s in check_skill(folder)["support"].values())
    assert all("PRIVATE" not in p.read_text() for p in new.rglob("*") if p.is_file())
    data["answers"][0]["evidence_ids"] = review["tasks"][0]["evidence_ids"]
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="evidence"):
        revise(root, path, tmp_path / "bad")
    assert not (tmp_path / "bad").exists()


def test_study_labels_and_report_filters(sample):
    root = sample[0]
    result = evaluate(root, Path(__file__).parents[1] / "eval/study.json")
    assert result["passed"] and result["total"]["matched"] == 35
    page = (root / "report.html").read_text()
    assert 'id="filters"' in page and 'id="match-count"' in page
    assert page.count(" data-scope=") == len(sample[3]["rules"])
