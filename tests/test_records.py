import json
from pathlib import Path

import pytest

from rea_editing.records import VALIDATOR, validate


@pytest.fixture
def example():
    return json.loads(
        (Path(__file__).parents[1] / "examples/records-v1.json").read_text()
    )


def test_valid_records(example):
    VALIDATOR.check_schema(VALIDATOR.schema)
    validate(example)


@pytest.mark.parametrize(
    ("section", "patch"),
    [
        ("run", {"frames": 48}),
        ("run", {"duration_s": 3.0}),
        ("events", {"start_s": 2.0}),
        ("events", {"evidence_ids": ["missing"]}),
        ("rules", {"scope": "recurring"}),
        ("rules", {"event_ids": ["missing"]}),
        ("skill", {"rule_ids": ["missing"]}),
        ("evidence", {"frame": -1}),
        ("evidence", {"status": "insufficient evidence", "reason": "ambiguous"}),
        ("evidence", {"status": "insufficient evidence", "value": None}),
        ("evidence", {"time_s": float("nan")}),
        ("evidence", {"value": None}),
        ("evidence", {"id": "shot-2-start"}),
    ],
)
def test_invalid_records(example, section, patch):
    field = example[section]
    (field[0] if isinstance(field, list) else field).update(patch)
    with pytest.raises(ValueError):
        validate(example)


def test_unknown_version(example):
    example["version"] = 2
    with pytest.raises(ValueError):
        validate(example)


def test_no_rule_from_unsupported_evidence(example):
    for point in example["evidence"][1:]:
        point.update(status="insufficient evidence", value=None, reason="obscured")
    with pytest.raises(ValueError, match="unsupported event"):
        validate(example)
    example["rules"] = []
    example["skill"]["rule_ids"] = []
    validate(example)
