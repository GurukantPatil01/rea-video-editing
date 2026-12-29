"""Verify the release in disposable environments outside the source tree."""

import argparse
import hashlib
import os
import re
import subprocess
import tarfile
import tempfile
from pathlib import Path
from zipfile import ZipFile


def smoke(dist):
    (source,) = dist.glob("*.tar.gz")
    (wheel,) = dist.glob("*.whl")
    (sample,) = dist.glob("*-skill.zip")
    (report,) = dist.glob("*-report.zip")
    pending = {p.name for p in (source, wheel, sample, report)}
    for row in (dist / "SHA256SUMS").read_text().splitlines():
        expected, name = row.split("  ")
        if name not in pending:
            raise ValueError("Unexpected or duplicate checksum entry")
        pending.remove(name)
        with (dist / name).open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != expected:
                raise ValueError("Failed checksum")
    if pending:
        raise ValueError("Missing release checksum")
    with ZipFile(report) as z:
        page = z.read("report.html").decode()
        targets = set(z.namelist()) | {
            "#" + key for key in re.findall(r' id="([^"]+)"', page)
        }
        if missing := set(re.findall(r'(?:href|src)="([^"]+)"', page)) - targets:
            raise ValueError(f"Unresolved report targets {missing}")
        for index in range(13):
            z.getinfo(f"seconds/{index}.jpg")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        with tarfile.open(source) as tar:
            tar.extractall(work, filter="data")
        root = work / source.name.removesuffix(".tar.gz")
        subprocess.run(["uv", "sync", "--locked", "--all-extras"], cwd=root, check=True)
        subprocess.run(
            [root / ".venv/bin/rea-editing", "--version"], cwd=work, check=True
        )
        subprocess.run(
            [root / ".venv/bin/python", root / "scripts/make_study.py", "study.mp4"],
            cwd=work,
            check=True,
        )
        env = work / "wheel"
        subprocess.run(
            ["uv", "sync", "--locked", "--no-install-project", "--no-dev"],
            cwd=root,
            env={**os.environ, "UV_PROJECT_ENVIRONMENT": str(env)},
            check=True,
        )
        subprocess.run(
            [
                "uv",
                "pip",
                "install",
                "--no-deps",
                "--python",
                env / "bin/python",
                wheel,
            ],
            cwd=work,
            check=True,
        )

        subprocess.run(
            ["uv", "pip", "check", "--python", env / "bin/python"], cwd=work, check=True
        )

        def cli(*args):
            subprocess.run([env / "bin/rea-editing", *args], cwd=work, check=True)

        cli("--version")
        cli("analyze", "study.mp4", "-o", "study")
        cli("evaluate", "study", root / "eval/study.json")
        cli("effect", "study.mp4", "--at", "0.35", "--hint", "title", "-o", "effect")
        cli("check", next((work / "effect/skill").iterdir()))
        for host in (".agents", ".claude"):
            dest = work / host / "skills"
            with ZipFile(sample) as z:
                z.extractall(dest)
            (skill,) = dest.iterdir()
            cli("check", skill)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path)
    smoke(parser.parse_args().dist.resolve())
