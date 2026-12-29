"""Keep source evidence and reviewer notes local. Export only constrained decisions."""

import json
from bisect import bisect_left, bisect_right

from ..records import validate
from ..skill import check_skill, export_skill
from .facts import project
from .portable import build


def tasks(study, records, style, times):
    events = {e["id"]: e for e in records["events"]}
    eligible = {f["id"] for f in style["reference"]["facts"]}
    findings = study["findings"]
    result = []
    for f in findings:
        key = f["id"]
        question = f["review"]
        if f["kind"] == "title_geometry":
            question = "Is this a real centered title entrance with unchanged words?"
        if key not in eligible or not question:
            continue
        start, end = f["start_s"], f["end_s"]
        a = bisect_right(times, start) - 1
        b = bisect_left(times, end)
        # The before/inside/after frames also show an insert's return to the main view.
        middle = max(a, bisect_right(times, (start + end) / 2) - 1)
        frames = sorted({max(0, a - 1), a, middle, b - 1, min(len(times) - 1, b)})
        nearby = sorted(
            (
                n
                for n in findings
                if n["id"] != key
                and n["start_s"] < end + 0.25
                and start - 0.25 < n["end_s"]
            ),
            key=lambda n: abs(n["start_s"] - start),
        )

        def neighbors(sound, nearby=nearby):
            return [
                {
                    "id": n["id"],
                    "kind": n["kind"],
                    "start_s": n["start_s"],
                    "end_s": n["end_s"],
                    **({"metrics": n["metrics"]} if sound else {}),
                }
                for n in nearby
                if (n["area"] == "sound") == sound
            ][:4]

        result.append(
            {
                "id": key,
                "kind": f["kind"],
                "question": question,
                "start_s": start,
                "end_s": end,
                "evidence_ids": events[key]["evidence_ids"],
                "strip": [
                    {"frame": i, "time_s": times[i], "path": f"review/{i:08d}.jpg"}
                    for i in frames
                ],
                "nearby": neighbors(False),
                "audio": neighbors(True),
            }
        )
    return {"skill": style["skill"]["name"], "tasks": result}


def validate_links(records, style):
    evidence = {e["id"]: e for e in records["evidence"]}
    events = {e["id"]: e for e in records["events"]}
    for rule in style["rules"]:
        info = style["support"][rule["id"]]
        allowed = set()
        for key in rule["event_ids"] + info["anchor_ids"]:
            if key not in events:
                raise ValueError("unknown style event")
            allowed.update(events[key]["evidence_ids"])
        for ref in info["evidence_ids"]:
            if (
                ref not in allowed
                or ref not in evidence
                or evidence[ref]["status"] == "insufficient evidence"
            ):
                raise ValueError("missing or unsupported style evidence")
    for fact in style["reference"]["facts"]:
        for metric, value in fact["values"].items():
            key = f"{fact['id']}-{metric}"
            if key not in evidence or evidence[key]["value"] != value:
                raise ValueError("style measurement differs from timeline")


def prepare(source, folder, study, records, style, times):
    from ..titles import scan

    validate_links(records, style)
    review = tasks(study, records, style, times)
    wanted = {
        frame["frame"]: folder / frame["path"]
        for task in review["tasks"]
        for frame in task["strip"]
    }
    if wanted:
        (folder / "review").mkdir(exist_ok=True)
        list(scan(source, len(times), wanted))
    (folder / "review.json").write_text(
        json.dumps(review, indent=2, allow_nan=False) + "\n"
    )
    return review


def decisions(data, review):
    if (
        not isinstance(data, dict)
        or set(data) != {"skill", "answers"}
        or data["skill"] != review["skill"]
        or not isinstance(data["answers"], list)
        or not data["answers"]
    ):
        raise ValueError("expected a matching skill and nonempty review answers")
    by_id = {task["id"]: set(task["evidence_ids"]) for task in review["tasks"]}
    votes = {}
    for answer in data["answers"]:
        if not isinstance(answer, dict) or set(answer) - {
            "id",
            "evidence_ids",
            "decision",
            "note",
        }:
            raise ValueError("unexpected review answer")
        key = answer.get("id")
        refs = answer.get("evidence_ids")
        choice = answer.get("decision")
        if (
            not isinstance(key, str)
            or key not in by_id
            or not isinstance(refs, list)
            or not refs
            or not all(isinstance(i, str) and i in by_id[key] for i in refs)
            or choice not in ("confirm", "reject", "uncertain")
            or not isinstance(answer.get("note", ""), str)
        ):
            raise ValueError("unknown task, invalid decision or unrelated evidence")
        votes.setdefault(key, set()).add(choice)
    return {k: next(iter(v)) if len(v) == 1 else "conflict" for k, v in votes.items()}


def revise(folder, answers, output):
    if output.exists():
        raise ValueError("output already exists. Choose a new review directory")
    records = json.loads((folder / "timeline.json").read_text())
    validate(records)
    if "skill" not in records or records["run"]["scope"] != "whole":
        raise ValueError("expected a whole-video run")
    name = records["skill"]["name"]
    if not name.startswith("rea-edit-") or not name.removeprefix("rea-edit-").isalnum():
        raise ValueError("review needs an M4 whole-video run")
    old = check_skill(folder / "skill" / name)
    study = json.loads((folder / "analysis.json").read_text())
    source = project(study)
    if old.get("reference") != source or records["rules"] != old["rules"]:
        raise ValueError("analysis and exported skill disagree")
    review = json.loads((folder / "review.json").read_text())
    # Rebuild eligible task/evidence associations from the timeline, never trust
    # IDs added to a review file by an agent.
    events = {e["id"]: e for e in records["events"]}
    eligible = {f["id"] for f in source["facts"]}
    known = {
        f["id"]: events[f["id"]]["evidence_ids"]
        for f in study["findings"]
        if f["id"] in eligible
        and (f["review"] or f["kind"] == "title_geometry")
        and f["id"] in events
    }
    if (
        not isinstance(review, dict)
        or review.get("skill") != name
        or not isinstance(review.get("tasks"), list)
        or any(
            not isinstance(t, dict)
            or not isinstance(t.get("id"), str)
            or t["id"] not in known
            or t.get("evidence_ids") != known[t["id"]]
            for t in review["tasks"]
        )
    ):
        raise ValueError("review does not match timeline evidence")
    data = json.loads(answers.read_text(encoding="utf-8"))
    choices = decisions(data, review)
    for f in source["facts"]:
        f["decision"] = choices.get(f["id"], f["decision"])
    revised = build(old["observations"], old["reference_profile"], source)
    records.update(rules=revised["rules"], skill=revised["skill"])
    validate(records)
    validate_links(records, revised)
    skill = export_skill(output / "skill", revised)
    log = {
        "input": data,
        "decisions": choices,
        "skill": revised["skill"]["name"],
        "removed_rules": sorted(
            set(old["skill"]["rule_ids"]) - set(revised["skill"]["rule_ids"])
        ),
    }
    (output / "review-log.json").write_text(json.dumps(log, indent=2) + "\n")
    return skill
