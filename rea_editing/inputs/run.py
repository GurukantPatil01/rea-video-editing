"""Run identity, local input staging and resumable stage boundaries."""

import hashlib
import json
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

from ..media import timestamps
from ..upstream.adapter import read_package
from ..upstream.runner import decompose, installed_revision
from .links import download, link_id, remote, space


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def atomic_json(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    temp.replace(path)


def require_tools():
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            raise ValueError(f"install {tool} and put it on PATH")


@contextmanager
def resolve(source, folder, reuse=None):
    if not remote(source):
        path = Path(source)
        if not path.is_file() or path.suffix.lower() != ".mp4":
            raise ValueError("expected a local MP4 file or public HTTP(S) link")
        yield path, "local"
        return
    if reuse:
        root = reuse if reuse.is_dir() else reuse.parent
        state = json.loads((root / "checkpoint.json").read_text())
        path = root / "reference.mp4"
        if (
            state.get("link_id") != link_id(source)
            or path.is_symlink()
            or not path.is_file()
            or digest(path) != state.get("sha256")
        ):
            raise ValueError("link or cached reference does not match this run")
        yield path, state["input"]
        return
    folder.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder.parent) as temp:
        yield download(source, Path(temp))


def start(source, folder, ocr, resume):
    require_tools()
    if not resume and folder.exists():
        raise ValueError(
            "output already exists. Choose a new run directory or use --resume"
        )
    marker = folder / "checkpoint.json"
    if resume and (
        not marker.is_file()
        or folder.is_symlink()
        or any(p.is_symlink() for p in folder.rglob("*"))
    ):
        raise ValueError("resume requires a local M5 checkpoint without symlinks")
    config = {
        "format": 1,
        "revision": installed_revision(),
        "ocr": ocr,
        "link_id": link_id(source) if remote(source) else None,
    }
    if resume:
        state = json.loads(marker.read_text())
        if not isinstance(state, dict) or any(
            state.get(k) != v for k, v in config.items()
        ):
            raise ValueError(
                "checkpoint source or analyzer configuration changed. Choose a new directory"
            )
    with resolve(source, folder, folder if resume else None) as (path, kind):
        fingerprint = digest(path)
        if resume and (
            state.get("sha256") != fingerprint or state.get("input") != kind
        ):
            raise ValueError("source fingerprint changed. Choose a new run directory")
        try:
            clock = timestamps(path)
        except (subprocess.CalledProcessError, KeyError, IndexError, ValueError) as exc:
            raise ValueError("ffprobe could not read the MP4 frame timeline") from exc
        if not resume:
            folder.mkdir(parents=True)
            if remote(source):
                path = path.rename(folder / "reference.mp4")
            state = {**config, "input": kind, "sha256": fingerprint, "stage": "input"}
            atomic_json(marker, state)
    space(folder, len(clock[1]) * 8192)
    return path, clock, state


def upstream(path, folder, clock, state):
    if state["stage"] in ("upstream", "complete"):
        if (
            state.get("breakdown_sha256")
            and digest(folder / "upstream" / "breakdown.json")
            != state["breakdown_sha256"]
        ):
            raise ValueError(
                "checkpoint measurements changed. Choose a fresh run directory"
            )
        records = read_package(
            folder / "upstream", path, revision=state["revision"], clock=clock
        )
        if records != json.loads((folder / "records.json").read_text()):
            raise ValueError("checkpoint package changed. Choose a fresh run directory")
        return records
    if state["stage"] != "input":
        raise ValueError("unknown checkpoint stage")
    if (folder / "upstream").exists():
        old = Path(tempfile.mkdtemp(prefix="interrupted-", dir=folder))
        for name in ("upstream", "upstream.log", "records.json", "state"):
            if (folder / name).exists():
                (folder / name).rename(old / name)
    records = decompose(path, folder, ocr=state["ocr"], clock=clock, prepared=True)
    if records["run"]["sha256"] != state["sha256"]:
        raise ValueError("input changed during analysis")
    state["breakdown_sha256"] = digest(folder / "upstream" / "breakdown.json")
    state["stage"] = "upstream"
    atomic_json(folder / "checkpoint.json", state)
    return records
