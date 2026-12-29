"""Study a local MP4 or public video link and export reusable editing skills."""

import argparse
import json
import time
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from .skill import check_skill


def analyze(source, folder, *, ocr=False, resume=False):
    from .analysis.pipeline import analyze_edit, numeric_profile
    from .inputs.run import atomic_json, digest, start, upstream
    from .records import validate
    from .report import report
    from .skill import examples, export_skill
    from .style.facts import project
    from .style.portable import build
    from .style.review import prepare

    started = time.monotonic()
    source, clock, state = start(source, folder, ocr, resume)
    records = upstream(source, folder, clock, state)
    if state["stage"] == "complete":
        manifest = json.loads((folder / "manifest.json").read_text())
        if manifest["run"] != records["run"]:
            raise ValueError("completed run does not match this input")
        skill = next((folder / "skill").glob("rea-edit-*"), None)
        if skill is None or check_skill(skill)["skill"]["name"] != state["skill"]:
            raise ValueError("completed skill is missing or changed")
        return skill, manifest
    upstream_end = time.monotonic()
    run = records["run"]
    warnings = []
    if ocr and not run["ocr"]:
        warnings.append(
            "OCR was unavailable. The title detector used image geometry only."
        )
    log = (folder / "upstream.log").read_text(errors="replace").splitlines()
    upstream_warnings = [
        line for line in log if " WARNING " in line or " ERROR " in line
    ]
    if any("face landmark model download failed" in line for line in upstream_warnings):
        warnings.append(
            "Optional face landmarks unavailable. The editing measurements do not require them."
        )
    if any(
        "face landmark model download failed" not in line for line in upstream_warnings
    ):
        warnings.append(
            "REA Video reported additional issues. Review upstream.log for details."
        )
    study = analyze_edit(source, folder, clock, records)
    if digest(source) != state["sha256"]:
        raise ValueError("input changed during processing")
    style = build(examples(records), numeric_profile(study), project(study))
    records["rules"] = style["rules"]
    records["skill"] = style["skill"]
    validate(records)
    review = prepare(source, folder, study, records, style, clock[2])
    manifest = {
        "version": 1,
        "run": run,
        "ocr_requested": ocr,
        "input": state["input"],
        "resumed": resume,
        "processing": study["metrics"]["processing"],
        "unexamined_ranges": [],
        "timings_s": {
            "input_and_upstream": round(upstream_end - started, 3),
            "measure_and_review": round(time.monotonic() - upstream_end, 3),
        },
        "warnings": warnings,
        "coverage": {k: v["status"] for k, v in study["areas"].items()},
        "review_items": len(review["tasks"]),
        "rule_counts": {
            key: sum(info["area"] == key for info in style["support"].values())
            for key in study["areas"]
        },
        "analysis_status": "complete"
        if all(v["status"] == "observed" for v in study["areas"].values())
        else "partial",
        "status": "limited"
        if not style["rules"]
        else "review"
        if warnings or review["tasks"]
        else "ready",
    }
    for name, data in (
        ("timeline", records),
        ("manifest", manifest),
        ("analysis", study),
    ):
        (folder / f"{name}.json").write_text(
            json.dumps(data, indent=2, allow_nan=False) + "\n"
        )
    report(folder, records, style, warnings, study, review)
    parent = folder / "skill"
    if resume and parent.exists():
        import tempfile

        parent.rename(
            Path(tempfile.mkdtemp(dir=folder, prefix="interrupted-")) / "skill"
        )
    skill = export_skill(parent, style)
    state.update(stage="complete", skill=skill.name)
    atomic_json(folder / "checkpoint.json", state)
    # Only intermediate windows created by this run are disposable. The original
    # media, upstream evidence, selected stills and final reports remain intact.
    for start_frame, _ in manifest["processing"]["frame_ranges"]:
        (folder / "windows" / f"{start_frame:08d}.npz").unlink(missing_ok=True)
    return skill, manifest


def main():
    parser = argparse.ArgumentParser(prog="rea-editing", description=__doc__)
    parser.add_argument(
        "--version", action="version", version="%(prog)s " + version("rea-editing")
    )
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser(
        "analyze",
        help="Analyze all eight editing areas and export supported style rules",
    )
    run.add_argument("source", help="Local MP4 or public HTTP(S) media or video page")
    run.add_argument(
        "--resume", action="store_true", help="Continue a matching analysis"
    )
    run.add_argument(
        "-o", "--output", required=True, type=Path, help="New run directory"
    )
    run.add_argument("--ocr", action="store_true", help="Add upstream text candidates")
    effect = commands.add_parser(
        "effect", help="Inspect one effect at a timestamp or in a time range"
    )
    effect.add_argument("source", help="Local MP4 or public video link")
    effect.add_argument(
        "-o", "--output", required=True, type=Path, help="New run folder"
    )
    when = effect.add_mutually_exclusive_group(required=True)
    when.add_argument(
        "--at", help="Source time in seconds, MM:SS or HH:MM:SS with optional fractions"
    )
    when.add_argument(
        "--range",
        dest="span",
        nargs=2,
        metavar=("START", "END"),
        help="End-exclusive source interval",
    )
    effect.add_argument("--hint", help="Disambiguate title, cut, fade or move")
    effect.add_argument(
        "--region",
        nargs=4,
        type=float,
        metavar=("X", "Y", "WIDTH", "HEIGHT"),
        help="Normalized region for title or graphic motion",
    )
    effect.add_argument(
        "--reuse",
        type=Path,
        help="Whole-video run folder or timeline.json for the same source",
    )
    review = commands.add_parser(
        "review", help="Validate local answers and export a revised whole-video skill"
    )
    review.add_argument("run", type=Path)
    review.add_argument("answers", type=Path)
    review.add_argument("-o", "--output", required=True, type=Path)
    check = commands.add_parser("check", help="Validate a standalone skill")
    check.add_argument("folder", type=Path)
    evaluation = commands.add_parser(
        "evaluate", help="Check a whole-video skill and score labeled event times"
    )
    evaluation.add_argument("run", type=Path)
    evaluation.add_argument("labels", type=Path)
    evaluation.add_argument(
        "-o", "--output", type=Path, help="Save results to a new JSON file"
    )
    args = parser.parse_args()
    try:
        if args.command == "evaluate":
            from .evaluate import evaluate

            results = evaluate(args.run, args.labels)
            data = json.dumps(results, indent=2, allow_nan=False)
            if args.output:
                with args.output.open("x") as f:
                    print(data, file=f)
            print(data)
            if not results["passed"]:
                parser.exit(1)
        elif args.command == "review":
            from .style.review import revise

            skill = revise(args.run, args.answers, args.output)
            print(
                f"Reviewed skill: {skill}\nReview decisions: {args.output / 'review-log.json'}"
            )
        elif args.command == "check":
            style = check_skill(args.folder)
            print(f"Verified {style['skill']['name']} ({len(style['rules'])} rules)")
        else:
            if args.command == "effect":
                from .effects.pipeline import extract
                from .inputs.run import require_tools, resolve

                require_tools()
                if args.output.exists():
                    raise ValueError("output already exists. Choose a new directory")
                with resolve(args.source, args.output, args.reuse) as (path, _):
                    skill, manifest = extract(
                        path,
                        args.output,
                        at=args.at,
                        span=args.span,
                        hint=args.hint,
                        region=args.region,
                        reuse=args.reuse,
                    )
            else:
                skill, manifest = analyze(
                    args.source, args.output, ocr=args.ocr, resume=args.resume
                )
            if "analysis_status" in manifest:
                print(f"Editing coverage: {manifest['analysis_status']}")
            print(
                f"Skill status: {manifest['status']}\nReport: {args.output / 'report.html'}\nSkill: {skill}"
            )
            if "rule_counts" in manifest:
                print(
                    f"Rules: {sum(manifest['rule_counts'].values())}\nPrompt: {skill / 'prompt.md'}"
                )
            for note in manifest["warnings"]:
                print(f"Warning: {note}")
    except PackageNotFoundError as exc:
        parser.exit(1, f"Missing {exc.name}. Run uv sync --locked --all-extras\n")
    except (ValueError, OSError) as exc:
        parser.exit(1, f"REA Editing: {exc}\n")


if __name__ == "__main__":
    main()
