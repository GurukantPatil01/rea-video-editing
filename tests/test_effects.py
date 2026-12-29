import json
import shutil
import subprocess
import sys

import pytest
from PIL import Image, ImageDraw

from rea_editing.effects.pipeline import extract
from rea_editing.effects.source import Video, region_box, seconds
from rea_editing.skill import check_skill
from scripts.make_fixtures import generate, picture
from scripts.preview_title import preview


def render(path, images):
    payload = b"".join(frame.tobytes() for frame in images)
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-video_size",
            "640x360",
            "-framerate",
            "24",
            "-i",
            "-",
            "-g",
            "12",
            "-pix_fmt",
            "yuv420p",
            "-c:v",
            "libx264",
            path,
        ],
        input=payload,
        check=True,
    )


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    folder = tmp_path_factory.mktemp("effect demos")
    generate(folder, None)

    def scene(i):
        if i < 30:
            image = Image.new("RGB", (640, 360), "#242424")
            x = 80 + max(0, min(i - 5, 16)) * 16
            ImageDraw.Draw(image).rectangle((x, 135, x + 60, 195), fill="white")
            return image
        tone = max(0, min(200, (55 - i) * 10))
        return Image.new("RGB", (640, 360), (tone,) * 3)

    render(folder / "other.mp4", map(scene, range(70)))
    # The title remains visible and grows while the color of the entire background switches.
    render(
        folder / "mix.mp4", (picture(i if i < 10 else i + 48, True) for i in range(44))
    )
    render(folder / "trim.mp4", (picture(i, True) for i in range(27)))
    return folder


@pytest.mark.parametrize(
    ("text", "expected"), [("12.2", 12.2), ("02:34.001", 154.001), ("01:02:03", 3723)]
)
def test_seconds(text, expected):
    assert seconds(text) == pytest.approx(expected)


@pytest.mark.parametrize("text", ["-1", "1:61", "xx", "nan", "1:61:00", "0:0:0:0"])
def test_timestamp_errors(text):
    with pytest.raises(ValueError):
        seconds(text)


def test_invalid_bounds(media, tmp_path):
    video = Video.inspect(media / "silent.mp4")
    assert video.bounds("00:00", None)[:2] == (0, 1)
    assert video.bounds(None, ["3.99", "4"])[:2] == (95, 96)
    assert video.bounds(None, ["0.01", "0.25"])[:2] == (0, 6)
    for at, span in [
        ("4", None),
        (None, ["2", "2"]),
        (None, ["3", "5"]),
        (None, ["1", "0"]),
    ]:
        with pytest.raises(ValueError):
            video.bounds(at, span)
    with pytest.raises(ValueError):
        region_box([0.4, 0, 0.8, 1])
    with pytest.raises(ValueError):
        extract(
            media / "silent.mp4",
            tmp_path / "unused",
            at="1",
            region=[0, 0, 0.001, 0.01],
        )


def test_cli_and_range(media, tmp_path):
    out = tmp_path / "my result"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "rea_editing",
            "effect",
            media / "title.mp4",
            "--at",
            "00:02.42",
            "-o",
            out,
        ],
        check=True,
    )
    skill = next((out / "skill").iterdir())
    fresh = check_skill(skill)
    ranged, manifest = extract(
        media / "title.mp4",
        tmp_path / "range",
        span=["2.35", "2.5"],
        hint="title animation",
    )
    assert check_skill(ranged) == fresh
    assert fresh["rules"][0]["scope"] == "isolated"
    assert fresh["effect"]["marks"] == {"start": 54, "peak": 58, "settle": 60}
    assert fresh["effect"]["end_s"] == pytest.approx(88 / 24)
    assert len(fresh["effect"]["samples"]) == 34
    assert manifest["selection_frames"] == [56, 60]
    assert (out / "strip.jpg").stat().st_size > 100
    rows = json.loads((out / "frames.json").read_text())
    assert [r["frame"] for r in rows] == list(range(51, 91))
    assert all(r["time_s"] == pytest.approx(r["frame"] / 24) for r in rows)
    assert len(list((out / "frames").glob("*.jpg"))) == len(rows)
    assert (out / "report.html").exists()
    assert not (out / "upstream").exists()
    moved = shutil.copytree(skill, tmp_path / skill.name)
    assert check_skill(moved) == fresh
    data = json.loads((moved / "style.json").read_text())
    data["effect"]["samples"][0].append("sensitive")
    (moved / "style.json").write_text(json.dumps(data))
    with pytest.raises(ValueError):
        check_skill(moved)


def test_abstain_static_and_at_edges(media, tmp_path):
    for at in ["0", "0.82", "3.999"]:
        path, manifest = extract(media / "silent.mp4", tmp_path / at, at=at)
        assert manifest["status"] == "limited"
        assert check_skill(path)["rules"] == []
        assert not (path / "references").exists()
    path, manifest = extract(media / "trim.mp4", tmp_path / "trim", at="0.5")
    assert manifest["status"] == "review"
    assert not check_skill(path)["effect"]["exit_seen"]


def test_move_fade_and_cut(media, tmp_path):
    for at, kind in [("0.45", "move"), ("1.88", "fade"), ("1.25", "cut")]:
        path, manifest = extract(media / "other.mp4", tmp_path / kind, at=at)
        skill = check_skill(path)
        assert skill["effect"]["kind"] == kind
        assert (path / "references/editors.md").exists()
        assert manifest["selected"].startswith(kind)
        if kind == "move":
            assert skill["effect"]["marks"] == {"start": 5, "arrival": 21}
        if kind == "fade":
            assert skill["effect"]["marks"] == {"start": 35, "end": 55}


def test_overlapping_candidates_and_hint(media, tmp_path):
    source = media / "mix.mp4"
    skill, manifest = extract(source, tmp_path / "both", at="0.42")
    assert {c["kind"] for c in manifest["candidates"]} == {"title", "cut"}
    assert manifest["status"] == "limited" and not check_skill(skill)["rules"]
    for kind in ("title", "cut"):
        skill, manifest = extract(
            source, tmp_path / kind, at="0.42", hint=f"extract the {kind}"
        )
        assert len(check_skill(skill)["rules"]) == 1
        assert check_skill(skill)["effect"]["kind"] == kind
        assert len(manifest["candidates"]) == 2
    skill, manifest = extract(source, tmp_path / "wrong", at="0.42", hint="zoom")
    assert not check_skill(skill)["rules"] and manifest["status"] == "limited"


def test_multiple_appearances_are_not_one_effect(media, tmp_path):
    folder, manifest = extract(
        media / "title.mp4", tmp_path / "broad", span=["0", "4"], hint="title"
    )
    assert not check_skill(folder)["rules"]
    assert manifest["selected"] is None


def test_shifted_title_region(media, tmp_path):
    # Shift the band below the default center. User input isolates the lower card.
    shifted = tmp_path / "shifted.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            media / "title.mp4",
            "-vf",
            "pad=640:540:0:180:color=black",
            "-c:v",
            "libx264",
            shifted,
        ],
        check=True,
    )
    folder, info = extract(
        shifted, tmp_path / "lower", at="2.42", region=[0, 1 / 3, 1, 2 / 3], hint="text"
    )
    assert info["selected"] == "title-000054"
    assert check_skill(folder)["effect"]["marks"]["settle"] == 60
    rows = json.loads((tmp_path / "lower/frames.json").read_text())
    assert next(r for r in rows if r["frame"] == 58)["box"]["cy"] == pytest.approx(
        0.67, abs=0.02
    )


def test_variable_rate_seek_and_timestamp_mapping(media, tmp_path):
    vfr = tmp_path / "timed.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            media / "title.mp4",
            "-vf",
            "settb=1/24,setpts='if(lt(N,48),N,2*N-48)'",
            "-fps_mode",
            "vfr",
            "-g",
            "12",
            "-c:v",
            "libx264",
            vfr,
        ],
        check=True,
    )
    video = Video.inspect(vfr)
    assert video.times[58] == pytest.approx(2 + 10 / 12)
    folder, info = extract(vfr, tmp_path / "variable", at="2.84", hint="title")
    assert info["selection_frames"] == [58, 59]
    assert info["search_frames"][0] > 0
    assert "333.3 ms" in check_skill(folder)["rules"][0]["timing"]


def test_bad_mp4(tmp_path):
    source = tmp_path / "broken.mp4"
    source.write_bytes(b"broken")
    with pytest.raises(ValueError, match="packet index"):
        extract(source, tmp_path / "broken-run", at="0")
    assert not (tmp_path / "broken-run").exists()


def test_title_card_preview(media, tmp_path):
    import cv2

    skill, _ = extract(
        media / "title.mp4", tmp_path / "effect", at="2.42", hint="title"
    )
    output = tmp_path / "new title.mp4"
    preview(skill, "Seed Depth", output)
    with pytest.raises(ValueError, match="new"):
        preview(skill, "Overwrite", output)
    cap = cv2.VideoCapture(str(output))
    try:
        assert cap.get(cv2.CAP_PROP_FPS) == 30
        assert cap.get(cv2.CAP_PROP_FRAME_COUNT) == 60
        widths = []
        for _ in range(10):
            ok, frame = cap.read()
            assert ok
            widths.append(
                cv2.boundingRect(cv2.inRange(frame, (150, 150, 150), (255, 255, 255)))[
                    2
                ]
            )
        assert 0 < widths[0] < widths[8] < widths[5]
        assert widths[8] == widths[9]
    finally:
        cap.release()
