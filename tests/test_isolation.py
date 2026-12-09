"""Runtime code must never read evaluation labels or expectations."""

from sentinel.config import ROOT

LABEL_MARKERS = (
    "data/evaluation",
    "evaluation/",
    "heldout_labels",
    "dev_expectations",
    "expected_alerts",
    "must_not_alert",
    "expected_episodes",
)


def test_runtime_modules_do_not_reference_labels():
    offenders = [
        (p.relative_to(ROOT).as_posix(), m)
        for p in (ROOT / "sentinel").rglob("*.py")
        for m in LABEL_MARKERS
        if m in p.read_text("utf-8")
    ]
    assert offenders == []


def test_scenario_files_contain_no_label_fields():
    for p in (ROOT / "data" / "scenarios").rglob("*.json"):
        text = p.read_text("utf-8")
        assert not any(m in text for m in LABEL_MARKERS[4:]), p.name
