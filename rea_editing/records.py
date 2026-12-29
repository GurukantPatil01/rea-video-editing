"""Validate the versioned data contract and relationships JSON Schema cannot express."""

import json
from pathlib import Path

from jsonschema import Draft202012Validator

SCHEMA = json.loads(
    (Path(__file__).parent / "schemas/records-v1.schema.json").read_text()
)
VALIDATOR = Draft202012Validator(SCHEMA)


def validate(records: dict) -> None:
    json.dumps(records, allow_nan=False)
    error = next(VALIDATOR.iter_errors(records), None)
    if error:
        raise ValueError(f"{error.json_path}: {error.message}")

    def index(key):
        items = {item["id"]: item for item in records[key]}
        if len(items) != len(records[key]):
            raise ValueError(f"duplicate id in {key}")
        return items

    run = records["run"]
    evidence, events, rules = map(index, ("evidence", "events", "rules"))
    for key, point in evidence.items():
        if point["frame"] >= run["frames"] or point["time_s"] >= run["duration_s"]:
            raise ValueError(f"{key}: evidence outside source")
    supported = set()
    for key, event in events.items():
        if not event["start_s"] < event["end_s"] <= run["duration_s"]:
            raise ValueError(f"{key}: invalid event interval")
        if set(event["evidence_ids"]) - evidence.keys():
            raise ValueError(f"{key}: unknown evidence")
        for ref in event["evidence_ids"]:
            point = evidence[ref]
            if not event["start_s"] <= point["time_s"] < event["end_s"]:
                raise ValueError(f"{ref}: evidence outside event")
            if point["status"] != "insufficient evidence":
                supported.add(key)
    for key, rule in rules.items():
        if set(rule["event_ids"]) - supported:
            raise ValueError(f"{key}: missing or unsupported event")
    if set(records.get("skill", {}).get("rule_ids", [])) - rules.keys():
        raise ValueError("skill references unknown rule")
