"""Local, revision-checked REA Video CLI invocation."""

import json
import os
import subprocess
import sys
from importlib.metadata import distribution
from pathlib import Path

from .adapter import PackageError, read_package


def installed_revision():
    requirements = distribution("rea-editing").requires or []
    pinned = next(
        (
            dep.replace(" ", "")
            for dep in requirements
            if dep.replace(" ", "").startswith("rea-video@")
        ),
        None,
    )
    origin = json.loads(distribution("rea-video").read_text("direct_url.json") or "{}")
    rev = origin.get("vcs_info", {}).get("commit_id")
    if not rev or pinned != f"rea-video@git+{origin.get('url')}@{rev}":
        raise PackageError("unverified rea-video installation. Run uv sync --locked")
    return rev


def decompose(source: Path, output: Path, *, ocr=False, clock=None, prepared=False):
    revision = installed_revision()
    if not source.is_file():
        raise PackageError(f"input file missing: {source}")
    flags = ["--no-vlm", "--no-asr", "--no-speakers", "--no-stems", "--lang", "en"]
    if ocr:
        distribution("rapidocr-onnxruntime")
        flags.extend(["--ocr-lang", "zh"])  # bundled bilingual recognizer
    else:
        flags.append("--no-ocr")
    output.mkdir(parents=True, exist_ok=prepared)
    package = output / "upstream"
    command = [
        sys.executable,
        "-m",
        "rea_video",
        "decompose",
        str(source.resolve()),
        "-o",
        str(package.resolve()),
        *flags,
    ]
    with (output / "upstream.log").open("w") as log:
        process = subprocess.run(
            command,
            check=False,
            stdout=log,
            stderr=subprocess.STDOUT,
            env={**os.environ, "REA_VIDEO_HOME": str((output / "state").resolve())},
        )
    if process.returncode:
        raise PackageError(f"decomposition failed. See {output / 'upstream.log'}")
    records = read_package(package, source, revision=revision, clock=clock)
    (output / "records.json").write_text(json.dumps(records, indent=2) + "\n")
    return records
