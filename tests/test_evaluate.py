import pytest

from rea_editing.evaluate import score


def labels(starts):
    return {
        "version": 1,
        "frames": 100,
        "duration_s": 4,
        "events": {"cut_candidate": {"starts_s": starts, "tolerance_s": 0.05}},
    }


def records(*times):
    return {
        "run": {"frames": 100, "duration_s": 4, "sha256": "abc"},
        "events": [{"kind": "cut_candidate", "start_s": t} for t in times]
        + [{"kind": "transient", "start_s": 2}],
    }


def test_one_to_one():
    result = score(records(1.05, 2.1, 1.03, 3), labels([1.08, 1, 2]))
    assert result["total"] == {
        "matched": 2,
        "missed": 1,
        "extra": 2,
        "precision": 0.5,
        "recall": 2 / 3,
    }
    assert not result["passed"]
    assert score(records(1.05), labels([1, 1.1]))["total"]["missed"] == 1
    assert score(records(1.05), labels([1]))["passed"]


def test_negative_control():
    result = score(records(), labels([]))
    assert result["passed"]
    assert result["total"]["precision"] is result["total"]["recall"] is None
    assert not score(records(2), labels([]))["passed"]


@pytest.mark.parametrize(
    "invalid",
    [
        None,
        {},
        labels([4]),
        labels([True]),
        labels([-1]),
        labels([1, 1]),
        labels([float("nan")]),
        labels([1]) | {"sha256": "different"},
        labels([1]) | {"events": {"typo": {}}},
    ],
)
def test_invalid_labels(invalid):
    with pytest.raises(ValueError):
        score(records(), invalid)
