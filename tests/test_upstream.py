import json
import shutil
import subprocess

import pytest

from rea_editing.upstream import PackageError, read_package
from rea_editing.upstream.runner import decompose
from scripts.make_fixtures import generate


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    work = tmp_path_factory.mktemp("rea calibration")
    generate(work, None)
    records = decompose(work / "silent.mp4", work / "run")
    return work, records


def test_round_trip_and_pixel_boundary(sample):
    work, records = sample
    video = work / "silent.mp4"
    package = work / "run/upstream"
    assert records["run"]["revision"]
    assert records["run"]["audio_stream"] is False
    assert records["run"]["ocr"] is False
    imported = read_package(package, video)
    assert imported["run"]["revision"] is None
    assert imported["events"] == records["events"]
    assert imported["evidence"] == records["evidence"]
    boundary = next(p for p in records["evidence"] if p["id"] == "shot-2-start")
    assert (boundary["frame"], boundary["time_s"]) == (48, 2)
    assert records["rules"] == []
    # Independently read one background pixel per decoded frame. A single
    # brightness step in the source must align with the detected boundary.
    raw = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            video,
            "-vf",
            "format=gray,crop=1:1:0:0",
            "-f",
            "rawvideo",
            "-",
        ]
    )
    assert len(raw) == 96
    assert [i for i in range(1, len(raw)) if abs(raw[i] - raw[i - 1]) > 100] == [
        boundary["frame"]
    ]


def test_different_media_and_missing_package(sample, tmp_path):
    work, _ = sample
    with pytest.raises(PackageError, match="hash mismatch"):
        read_package(work / "run/upstream", work / "title.mp4")
    with pytest.raises(PackageError, match="VIDEO.md missing"):
        read_package(tmp_path, work / "silent.mp4")


@pytest.fixture
def editable(sample, tmp_path):
    work, _ = sample
    folder = shutil.copytree(work / "run/upstream", tmp_path / "copy")
    path = folder / "breakdown.json"
    return path, json.loads(path.read_text()), work / "silent.mp4"


@pytest.mark.parametrize(
    "damage", ["version", "frame", "schema", "count", "timing", "markdown", "hash"]
)
def test_reject_damaged_package(editable, damage):
    path, data, video = editable
    if damage == "version":
        data["schema"] = "rea_video.breakdown.v2"
    elif damage == "frame":
        data["shots"][1]["start_frame"] = 47
    elif damage == "schema":
        del data["source"]["has_audio"]
    elif damage == "count":
        data["shots"].pop()
    elif damage == "timing":
        data["shots"][1]["start"] = 2.02
    elif damage == "markdown":
        (path.parent / "VIDEO.md").write_text("invalid")
    elif damage == "hash":
        data["source"]["sha256"] = "f" * 64
    path.write_text(json.dumps(data))
    with pytest.raises(PackageError):
        read_package(path.parent, video)


def test_optional_fields_and_unknown_label(editable):
    path, data, video = editable
    del data["packaging"], data["analysis"], data["shots"][1]["transition_in"]
    path.write_text(json.dumps(data))
    records = read_package(path.parent, video)
    assert records["run"]["ocr"] is None
    assert records["run"]["packaging"] is False
    assert records["evidence"][-1]["status"] == "insufficient evidence"
    assert records["evidence"][-1]["value"] is None


def test_overlay_crossing_cut(editable):
    path, data, video = editable
    data["analysis"]["ocr"] = True
    data["packaging"]["text_cues"] = [{"t0": 0.4, "t1": 3.7, "text": "private text"}]
    path.write_text(json.dumps(data))
    records = read_package(path.parent, video)
    assert records["events"][-1]["kind"] == "text_candidate"
    assert records["evidence"][-1]["status"] == "inferred"
    assert "private text" not in json.dumps(records)


def test_real_ocr_when_installed(sample):
    pytest.importorskip("rapidocr_onnxruntime")
    work, _ = sample
    result = decompose(work / "title.mp4", work / "title-run", ocr=True)
    assert result["run"]["ocr"] is True
    assert result["rules"] == []
    assert any(e["kind"] == "text_candidate" for e in result["events"])
    assert all(
        p["status"] == "inferred" for p in result["evidence"] if p["unit"] == "label"
    )
