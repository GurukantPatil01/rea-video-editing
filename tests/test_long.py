"""Opt-in end-to-end verification against generated minute fixtures."""

import json
import os
from pathlib import Path

import pytest

from rea_editing.__main__ import analyze
from rea_editing.analysis import frames
from rea_editing.skill import check_skill


@pytest.mark.skipif(
    not os.environ.get("REA_LONG_INPUT"), reason="requires generated ten-minute fixture"
)
def test_ten_minute_resume(tmp_path, monkeypatch):
    source = Path(os.environ["REA_LONG_INPUT"])
    output = tmp_path / "restart"
    real = frames.save_window

    def interrupted(path, meta, thumbs, gray):
        real(path, meta, thumbs, gray)
        if meta["identity"]["stop"] == 7200:
            raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(frames, "save_window", interrupted)
        with pytest.raises(KeyboardInterrupt):
            analyze(source, output)
    assert len(list((output / "windows").glob("*.npz"))) == 10
    skill, manifest = analyze(source, output, resume=True)
    assert manifest["processing"]["reused"] == 10
    assert not list((output / "windows").glob("*.npz"))
    clean = (
        Path(os.environ["REA_LONG_CLEAN"])
        if "REA_LONG_CLEAN" in os.environ
        else tmp_path / "baseline"
    )
    if not clean.exists():
        analyze(source, clean)
    assert (clean / "timeline.json").read_bytes() == (
        output / "timeline.json"
    ).read_bytes()
    assert check_skill(skill) == check_skill(next((clean / "skill").iterdir()))
    study = json.loads((output / "analysis.json").read_text())
    assert len(study["seconds"]) == 600
    assert [
        f["start_s"] for f in study["findings"] if f["kind"] == "title_geometry"
    ] == [30 * i - 0.125 for i in range(1, 20)]
    assert not manifest["rule_counts"]["broll"]
