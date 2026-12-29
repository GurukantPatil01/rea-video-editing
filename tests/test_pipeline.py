import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from rea_editing.__main__ import analyze
from rea_editing.records import validate
from rea_editing.skill import build_style, check_skill, export_skill
from rea_editing.titles import Line, landmarks
from scripts.make_fixtures import add_cue, generate


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    folder = tmp_path_factory.mktemp("private inputs")
    generate(folder, None)
    add_cue(folder)
    return folder


@pytest.fixture(scope="module")
def result(sample):
    path = sample / "analysis"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "rea_editing",
            "analyze",
            str(sample / "title-cue.mp4"),
            "-o",
            str(path),
        ],
        check=True,
    )
    return path


def test_title_pipeline(result):
    records = json.loads((result / "timeline.json").read_text())
    validate(records)
    assert records["run"]["audio_stream"] is True
    assert (
        records["run"]["sha256"]
        == json.loads((result / "manifest.json").read_text())["run"]["sha256"]
    )
    assert records["run"]["ocr"] is False
    (rule,) = [r for r in records["rules"] if r["id"].startswith("pop-title-")]
    assert rule["scope"] == "recurring"
    assert rule["event_ids"] == ["title-000006", "title-000054"]
    points = [p for p in records["evidence"] if p["unit"] == "px"]
    assert [p["frame"] for p in points] == [6, 10, 12, 54, 58, 60]
    assert all(p["time_s"] == pytest.approx(p["frame"] / 24) for p in points)
    report = (result / "report.html").read_text()
    for p in points:
        assert (result / p["source"]).is_file()
        assert p["source"] in report
    assert "insufficient evidence" in report and "166.7 ms" in report
    assert "250.0 ms" in (result / "EDITING.md").read_text()
    assert (result / "upstream/VIDEO.md").is_file()


def test_portability_without_checkout_or_media(result, tmp_path):
    source = next((result / "skill").iterdir())
    folder = shutil.copytree(source, tmp_path / source.name)
    assert {p.name for p in folder.rglob("*") if p.is_file()} == {
        "SKILL.md",
        "style.json",
        "editors.md",
        "prompt.md",
    }
    # The clean interpreter can check the copied skill from its own working
    # directory without importing project modules or accessing the original run.
    package = tmp_path / "rea_editing"
    package.mkdir()
    src = Path(__file__).parents[1] / "rea_editing"
    shutil.copyfile(src / "skill.py", package / "skill.py")
    shutil.copytree(
        src / "style",
        package / "style",
        ignore=shutil.ignore_patterns("__pycache__", "review.py"),
    )
    script = """import pathlib,sys
sys.path.insert(0,str(pathlib.Path.cwd()))
from rea_editing.skill import check_skill
folder=pathlib.Path(sys.argv[1])
style=check_skill(folder)
print(next(r for r in style['rules'] if r['id'].startswith('pop-title-'))['trigger'])
print((folder/'SKILL.md').read_text())
"""
    text = subprocess.check_output(
        [sys.executable, "-I", "-S", "-c", script, folder.name], cwd=tmp_path, text=True
    )
    for phrase in (
        "centered title",
        "166.7 ms",
        "250.0 ms",
        "insufficient evidence",
        "Skip continuous subtitles",
    ):
        assert phrase in text
    for path in folder.rglob("*"):
        if path.is_file():
            data = path.read_text()
            assert (
                str(result.parent) not in data
                and "EDIT TEST" not in data
                and ".mp4" not in data
            )


@pytest.mark.parametrize("damage", ["extra", "text", "link", "json"])
def test_check_rejects_unexpected_content(result, tmp_path, damage):
    src = next((result / "skill").iterdir())
    folder = shutil.copytree(src, tmp_path / src.name)
    if damage == "extra":
        (folder / "source.jpg").write_bytes(b"media")
    elif damage == "text":
        (folder / "SKILL.md").write_text("arbitrary text")
    elif damage == "link":
        (folder / "link").symlink_to(result / "upstream")
    else:
        path = folder / "style.json"
        data = json.loads(path.read_text())
        data["observations"][0]["peak"]["time_s"] = "malformed"
        path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        check_skill(folder)


def test_empty_result_and_existing_folder(sample, tmp_path):
    folder = tmp_path / "silent"
    skill, manifest = analyze(sample / "silent.mp4", folder)
    assert manifest["status"] == "limited"
    assert manifest["coverage"]["sound"] == "unavailable"
    assert manifest["coverage"]["typography"] == "insufficient evidence"
    assert manifest["coverage"]["camera"] == "insufficient evidence"
    study = json.loads((folder / "analysis.json").read_text())
    assert not any(
        f["area"] in {"camera", "typography", "sound", "broll"}
        for f in study["findings"]
    )
    assert check_skill(skill)["rules"] == []
    assert "insufficient evidence" in (skill / "SKILL.md").read_text()
    assert not (skill / "references").exists()
    with pytest.raises(ValueError, match="already exists"):
        analyze(sample / "silent.mp4", folder)


def test_nonmatching_and_isolated_techniques(tmp_path):
    def entrance(offset, width):
        return {
            role: {"frame": offset + i, "time_s": (offset + i) / 30, "width_px": v}
            for role, i, v in [
                ("start", 0, width),
                ("peak", 5, 110),
                ("settle", 9, 100),
            ]
        }

    style = build_style([entrance(8, 60), entrance(80, 82)])
    assert [rule["scope"] for rule in style["rules"]] == ["isolated", "isolated"]
    assert "300.0 ms" in style["rules"][0]["timing"]
    assert check_skill(export_skill(tmp_path, style)) == style


def test_landmarks_vary_with_image_data():
    widths = [160, 170, 180, 195, 219, 209, 200, 200, 199, 200]
    lines = [None] * 11 + [Line(w, round(w / 6), 7) for w in widths]
    times = [i / 30 for i in range(len(lines))]
    assert landmarks(lines, times, 11, len(lines)) == (11, 15, 17)
    assert landmarks(lines, times, 11, 18) is None
    flat = [Line(200, 32, 7)] * len(lines)
    assert landmarks(flat, times, 11, len(lines)) is None


def test_broken_input_creates_no_run(tmp_path):
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="ffprobe"):
        analyze(bad, tmp_path / "run")
    assert not (tmp_path / "run").exists()


def test_m1_to_m2_equivalence(result, sample, tmp_path):
    from rea_editing.effects.pipeline import extract

    source = sample / "title-cue.mp4"
    fresh, _ = extract(source, tmp_path / "fresh", at="2.42")
    reused, info = extract(source, tmp_path / "reuse", at="2.42", reuse=result)
    assert info["max_landmark_delta_frames"] == 0
    assert check_skill(fresh) == check_skill(reused)
    with pytest.raises(ValueError, match="does not match"):
        extract(sample / "silent.mp4", tmp_path / "mismatch", at="1", reuse=result)


def test_link_parity_interrupt_and_resume(result, sample, tmp_path, monkeypatch):
    import io
    from contextlib import contextmanager

    from rea_editing.analysis import frames
    from rea_editing.effects.pipeline import extract
    from rea_editing.inputs import links, run

    url = "https://demo.invalid/reference?token=PRIVATE"
    path = tmp_path / "linked"
    requests = []

    @contextmanager
    def serve(url, deadline):
        requests.append(url)
        response = io.BytesIO((sample / "title-cue.mp4").read_bytes())
        response.status = 200
        response.getheader = {"Content-Type": "video/mp4"}.get
        yield response

    monkeypatch.setattr(links, "request", serve)
    monkeypatch.setattr(frames, "WINDOW_SECONDS", 0.375)
    save = frames.save_window

    def interrupt(target, meta, *data):
        if meta["identity"]["start"] >= 9:
            raise KeyboardInterrupt
        save(target, meta, *data)

    monkeypatch.setattr(frames, "save_window", interrupt)
    with pytest.raises(KeyboardInterrupt):
        analyze(url, path)
    assert len(list((path / "windows").glob("*.npz"))) == 1
    monkeypatch.setattr(frames, "save_window", save)
    monkeypatch.setattr(
        run, "decompose", lambda *a, **kw: pytest.fail("upstream repeated")
    )
    folder, manifest = analyze(url, path, resume=True)
    assert manifest["processing"]["reused"] == 1
    assert manifest["input"] == "direct-mp4"
    assert check_skill(folder) == check_skill(next((result / "skill").iterdir()))
    assert (path / "timeline.json").read_bytes() == (
        result / "timeline.json"
    ).read_bytes()
    assert analyze(url, path, resume=True)[0] == folder
    with run.resolve(url, tmp_path / "effect", path) as (cached, _):
        effect, _ = extract(cached, tmp_path / "effect", at="2.42", reuse=path)
        assert check_skill(effect)["rules"]
    assert requests == [url]
    for file in path.rglob("*"):
        if file.is_file() and file.suffix in (".md", ".json", ".log", ".html"):
            assert "PRIVATE" not in file.read_text()
    for new_url, ocr in ((url, True), (url + "2", False)):
        with pytest.raises(ValueError, match="configuration"):
            analyze(new_url, path, resume=True, ocr=ocr)
    (path / "reference.mp4").write_bytes(b"changed")
    with pytest.raises(ValueError, match="cached"):
        analyze(url, path, resume=True)


def test_resume_changed_local_source_and_corrupt_window(result, sample, tmp_path):
    from rea_editing.analysis import frames
    from rea_editing.analysis.study import Study
    from rea_editing.media import timestamps

    with pytest.raises(ValueError, match="fingerprint"):
        analyze(sample / "silent.mp4", result, resume=True)
    data = json.loads((result / "records.json").read_text())
    path = sample / "title-cue.mp4"
    study = Study(data, timestamps(path))
    clean = frames.inspect(path, study, tmp_path)
    assert study.metrics["processing"]["reused"] == 0
    replay = frames.inspect(path, study, tmp_path)
    assert study.metrics["processing"]["reused"] == 1
    assert clean.rows == replay.rows and clean.lines == replay.lines
    next((tmp_path / "windows").glob("*.npz")).write_bytes(b"broken")
    rebuilt = frames.inspect(path, study, tmp_path)
    assert study.metrics["processing"]["reused"] == 0
    assert rebuilt.rows == clean.rows
