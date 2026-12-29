"""Measure an end-to-end local run in a fresh process on macOS/Linux."""

import argparse
import json
import resource
import subprocess
import sys
import time
from pathlib import Path


def benchmark(source, folder):
    before = time.monotonic()
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "rea_editing",
            "analyze",
            str(source),
            "-o",
            str(folder),
        ],
        check=False,
    )
    elapsed = time.monotonic() - before
    if result.returncode:
        raise SystemExit(result.returncode)
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    manifest = json.loads((folder / "manifest.json").read_text())
    data = {
        "wall_s": round(elapsed, 2),
        "peak_process_mib": round(
            usage.ru_maxrss / (1024**2 if sys.platform == "darwin" else 1024), 2
        ),
        "run_mib": round(
            sum(p.stat().st_size for p in folder.rglob("*") if p.is_file()) / 1024**2, 2
        ),
        "frames": manifest["run"]["frames"],
        "review_items": manifest["review_items"],
        "rules": manifest["rule_counts"],
        "timings_s": manifest["timings_s"],
        "processing": manifest["processing"],
    }
    (folder / "benchmark.json").write_text(json.dumps(data, indent=2) + "\n")
    print(json.dumps(data))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    benchmark(args.source, args.folder)
