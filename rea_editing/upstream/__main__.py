"""M0 diagnostic. Run the pinned dependency or validate an existing directory."""

import argparse
import json
from importlib.metadata import PackageNotFoundError
from pathlib import Path

from .adapter import PackageError, read_package
from .runner import decompose


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run", type=Path, help="New diagnostic output folder")
    mode.add_argument("--read", type=Path, help="Existing REA Video package folder")
    parser.add_argument(
        "--ocr", action="store_true", help="Enable bundled OCR during a run"
    )
    args = parser.parse_args()
    if args.read and args.ocr:
        parser.error("--ocr requires --run")
    try:
        if args.run:
            result = decompose(args.source, args.run, ocr=args.ocr)
        else:
            result = read_package(args.read, args.source)
    except (PackageError, OSError, PackageNotFoundError) as exc:
        parser.exit(1, f"REA Editing: {exc}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
