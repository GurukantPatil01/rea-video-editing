"""Build a local candidate from the checkout and original synthetic study only."""

import argparse
import hashlib
import re
import shutil
import subprocess
import tarfile
import tempfile
import tomllib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from make_study import generate

from rea_editing.__main__ import analyze
from rea_editing.evaluate import evaluate
from rea_editing.skill import check_skill

ROOT = Path(__file__).resolve().parents[1]
ASSETS = {
    "rea_editing/schemas/records-v1.schema.json",
    "rea_editing/report.css",
    "rea_editing/analysis/explore.css",
    "rea_editing/analysis/explore.js",
    "rea_editing/effects/viewer.js",
}
SOURCE = {
    "README.md",
    "LICENSE",
    "NOTICE",
    "CHANGELOG.md",
    "SECURITY.md",
    "CONTRIBUTING.md",
    "BUILD_PLAN.md",
    "ARCHITECTURE.md",
    "pyproject.toml",
    "uv.lock",
    ".gitignore",
    ".github/workflows/ci.yml",
    "eval/study.json",
    "docs/EDITING.md",
    "scripts/preview_title.py",
    "examples/records-v1.json",
    "skills/rea-editing/SKILL.md",
    "PKG-INFO",
}


def audit(files, *, wheel):
    required = ASSETS | {"rea_editing/__main__.py", "rea_editing/inputs/youtube.py"}
    if not wheel:
        required |= SOURCE | {
            "docs/M6.md",
            "scripts/release.py",
            "tests/test_youtube.py",
        }
    if missing := required - files:
        raise ValueError(f"Missing package files {sorted(missing)}")
    for name in files:
        if name in ASSETS or re.fullmatch(
            r"rea_editing/(?:[a-z_]+/)*[a-z_0-9]+\.py", name
        ):
            continue
        if wheel:
            if re.fullmatch(
                r"rea_editing-[\w.]+\.dist-info/(?:WHEEL|METADATA|RECORD|entry_points\.txt|licenses/(?:LICENSE|NOTICE))",
                name,
            ):
                continue
        elif name in SOURCE | {"pyproject.toml.orig"} or re.fullmatch(
            r"(?:scripts/[a-z_]+\.py|tests/test_[a-z_0-9]+\.py|docs/M\d+\.md)", name
        ):
            continue
        raise ValueError(f"Unexpected package member {name}")


def packages(stage, stem):
    subprocess.run(["uv", "build", "--out-dir", stage], cwd=ROOT, check=True)
    wheel = stage / f"{stem}-py3-none-any.whl"
    source = stage / f"{stem}.tar.gz"
    with ZipFile(wheel) as z:
        audit({n for n in z.namelist() if not n.endswith("/")}, wheel=True)
    with tarfile.open(source) as tar:
        names = set()
        for item in tar:
            if item.isdir():
                continue
            if not item.isfile() or not item.name.startswith(stem + "/"):
                raise ValueError("Invalid source archive entry")
            names.add(item.name.removeprefix(stem + "/"))
        audit(names, wheel=False)
    return [wheel, source]


def samples(stage, stem):
    # Never accept an existing run or URL as release input.
    video, run = stage / "study.mp4", stage / "study"
    generate(video)
    skill, _ = analyze(video, run, ocr=True)
    results = evaluate(run, ROOT / "eval/study.json")
    if not results["passed"]:
        raise ValueError(f"Study regression {results}")
    print("Fixture", results["total"])
    report_zip = stage / f"{stem}-report.zip"
    skill_zip = stage / f"{stem}-skill.zip"
    check_skill(skill)
    with (
        ZipFile(report_zip, "x", ZIP_DEFLATED) as report,
        ZipFile(skill_zip, "x", ZIP_DEFLATED) as portable,
    ):
        for item in sorted(skill.rglob("*")):
            if item.is_file():
                portable.write(item, item.relative_to(skill.parent))
                report.write(item, item.relative_to(run))
        for name in (
            "report.html",
            "EDITING.md",
            "analysis.json",
            "timeline.json",
            "manifest.json",
            "review.json",
        ):
            text = (
                (run / name)
                .read_text()
                .replace('<a href="upstream/report.html">Upstream report</a>', "")
                .replace("[Source analysis](upstream/VIDEO.md) · ", "")
            )
            if any(str(p) in text for p in (stage, ROOT, Path.home())):
                raise ValueError("Unexpected local path in sample")
            report.writestr(name, text)
        for directory in ("seconds", "evidence", "review"):
            for still in sorted((run / directory).glob("*.jpg")):
                report.write(still, still.relative_to(run))
        for name in ("NOTICE", "LICENSE"):
            report.write(ROOT / name, name)
    return [report_zip, skill_zip]


def build(output):
    if output.exists() and any(output.iterdir()):
        raise ValueError("Choose an empty output directory")
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    stem = "rea_editing-" + version
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        artifacts = packages(stage, stem) + samples(stage, stem)
        output.mkdir(parents=True, exist_ok=True)
        with (output / "SHA256SUMS").open("x") as hashes:
            for artifact in artifacts:
                target = shutil.copyfile(artifact, output / artifact.name)
                with target.open("rb") as file:
                    print(
                        hashlib.file_digest(file, "sha256").hexdigest(),
                        "  ",
                        target.name,
                        sep="",
                        file=hashes,
                    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-o", "--output", type=Path, default=ROOT / "dist")
    build(parser.parse_args().output)
