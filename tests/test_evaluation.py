import json
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from sentinel import evaluation
from sentinel.config import policy_hash
from sentinel.evaluation import Pred, score

T = datetime.fromisoformat("2026-12-07T00:02:40+05:30")


def test_scoring_one_to_one_with_tolerance_and_duplicates():
    truths = [Pred("D3", "night_loitering", T)]
    preds = [
        Pred("D3", "night_loitering", T.replace(second=10)),  # 30 s early: within tolerance
        Pred("D3", "night_loitering", T),  # duplicate of the same incident
        Pred("D3", "fire_smoke", T),
    ]
    s = score(preds, truths)
    assert (s["tp"], s["fp"], s["fn"], s["duplicates"]) == (1, 2, 0, 1)
    assert score([], [])["precision"] == "n/a"


def test_zone_is_part_of_the_matching_key():
    truths = [Pred("D5", "restricted_entry", T, zone="warehouse"), Pred("D6", "battery_low", T)]
    preds = [
        Pred("D5", "restricted_entry", T, zone="garage"),  # right rule and time, wrong zone
        Pred("D6", "battery_low", T),  # health rules: zone None on both sides
    ]
    s = score(preds, truths)
    assert (s["tp"], s["fp"], s["fn"], s["duplicates"]) == (1, 1, 1, 0)
    assert s["per_rule"]["restricted_entry"] == {
        "tp": 0,
        "fp": 1,
        "fn": 1,
        "precision": 0.0,
        "recall": 0.0,
        "f1": "n/a",
    }
    assert s["per_rule"]["battery_low"]["f1"] == 1.0
    assert "D5 restricted_entry garage" in s["false_positives"][0]


def test_dev_run_stateful_beats_stateless_on_identical_perception():
    r = evaluation.run("dev")
    assert r["stateful"]["fp"] == 0 and r["stateful"]["fn"] == 0
    assert (
        r["stateless"]["fn"] == 0 and r["stateless"]["fp"] > 0
    )  # duplicates and simultaneous vans
    assert any("D2 repeat_vehicle_visit" in x for x in r["stateless"]["false_positives"])
    assert r["policy_hash"] == policy_hash()


def test_heldout_gate_refuses_without_frozen_policy_hash(capsys):
    assert evaluation.main(["--split", "heldout"]) == 2
    assert evaluation.main(["--split", "heldout", "--frozen-policy", "0" * 64]) == 2
    assert "refused" in capsys.readouterr().err


def test_policy_hash_covers_thresholds_and_rule_table(monkeypatch):
    from dataclasses import replace

    from sentinel import rules
    from sentinel.config import POLICY

    base = policy_hash()
    assert policy_hash(replace(POLICY, loiter_min_span_s=89)) != base
    assert policy_hash(replace(POLICY, text_zone_rules=())) != base
    monkeypatch.setitem(
        rules.RULES, "fire_smoke", replace(rules.RULES["fire_smoke"], severity="HIGH")
    )
    assert policy_hash() != base


# ---- held-out loader and run guard (synthetic fixture only; never the real labels) -------------


FIXTURE = Path(__file__).parent / "fixtures" / "heldout_labels_synthetic.json"
IST = datetime.fromisoformat("2027-01-01T10:00:00+05:30").tzinfo


def _fixture(tmp_path, change=None) -> Path:
    lab = json.loads(FIXTURE.read_text("utf-8"))
    if change:
        change(lab)
    p = tmp_path / "labels.json"
    p.write_text(json.dumps(lab), "utf-8")
    return p


def test_loader_reads_zone_window_and_visits_from_the_label_format():
    truths, visits = evaluation.load_heldout_truths(FIXTURE, {"X1", "X2"})
    assert visits == {"X1": 0, "X2": 3}
    r, b = truths
    assert (r.scenario_id, r.rule_id, r.zone, r.ref) == (
        "X1",
        "restricted_entry",
        "warehouse",
        "X1-0101-100030",
    )
    assert r.window[1] - r.window[0] == (r.at - r.window[0]) * 2  # at = window centre
    assert b.zone is None and b.window[0].utcoffset() == IST.utcoffset(None)  # naive -> label tz


def test_window_matching_is_inclusive_and_zone_keyed():
    truths, _ = evaluation.load_heldout_truths(FIXTURE)
    r = truths[0]
    edge = Pred("X1", "restricted_entry", r.window[1], zone="warehouse")
    late = Pred("X1", "restricted_entry", r.window[1].replace(second=1), zone="warehouse")
    assert score([edge], [r])["tp"] == 1
    assert score([late], [r])["fp"] == 1


@pytest.mark.parametrize(
    "change",
    [
        lambda lab: lab["scenarios"]["X1"]["expected_alerts"][0].update(zone=None),
        lambda lab: lab.update(policy_version="other"),
        lambda lab: lab["matching"].update(key=["scenario", "rule_id"]),
        lambda lab: lab["scenarios"]["X1"]["expected_alerts"][0].update(
            fire_window=["2027-01-01T10:01:00+05:30", "2027-01-01T10:00:00+05:30"]
        ),
    ],
)
def test_loader_refuses_invalid_labels_without_echoing_values(tmp_path, change):
    with pytest.raises(evaluation.LabelError) as e:
        evaluation.load_heldout_truths(_fixture(tmp_path, change))
    assert "warehouse" not in str(e.value) and "X1" not in str(e.value)


def test_loader_refuses_scenario_mismatch():
    with pytest.raises(evaluation.LabelError):
        evaluation.load_heldout_truths(FIXTURE, {"X1"})


@pytest.fixture
def frozen(tmp_path, monkeypatch):
    """A fake repo root with a committed freeze.json; git and the manifest check are stubbed."""
    monkeypatch.setattr(evaluation, "ROOT", tmp_path)
    f = tmp_path / "artifacts" / "evaluation" / "freeze.json"
    f.parent.mkdir(parents=True)
    f.write_text(json.dumps({"sentinel_tree": "t1", "policy_hash": policy_hash()}), "utf-8")
    state = {"tracked": True, "status": "", "tree": "t1"}

    def git(*args):
        if args[0] == "ls-files":
            if not state["tracked"]:
                raise subprocess.CalledProcessError(1, "git")
            return args[-1]
        return {"status": state["status"], "rev-parse": state["tree"]}[args[0]]

    monkeypatch.setattr(evaluation, "_git", git)
    monkeypatch.setattr(evaluation, "manifest_ok", lambda: True)
    return f, state


def test_guard_passes_when_everything_matches(frozen):
    assert evaluation.heldout_refusal(policy_hash(), frozen[0]) is None


def test_guard_refuses_missing_freeze(frozen):
    frozen[0].unlink()
    assert "does not exist" in evaluation.heldout_refusal(policy_hash(), frozen[0])


def test_guard_refuses_uncommitted_freeze(frozen):
    frozen[1]["tracked"] = False
    assert "not committed" in evaluation.heldout_refusal(policy_hash(), frozen[0])


def test_guard_refuses_dirty_tree(frozen):
    frozen[1]["status"] = " M sentinel/rules.py"
    assert "not clean" in evaluation.heldout_refusal(policy_hash(), frozen[0])


def test_guard_refuses_changed_sentinel_tree(frozen):
    frozen[1]["tree"] = "t2"
    assert "tree hash" in evaluation.heldout_refusal(policy_hash(), frozen[0])


def test_guard_refuses_policy_mismatch(frozen):
    assert "policy hash" in evaluation.heldout_refusal("0" * 64, frozen[0])


def test_guard_refuses_failed_manifest(frozen, monkeypatch):
    monkeypatch.setattr(evaluation, "manifest_ok", lambda: False)
    assert "MANIFEST" in evaluation.heldout_refusal(policy_hash(), frozen[0])


def test_manifest_check_detects_a_changed_file(tmp_path, monkeypatch):
    monkeypatch.setattr(evaluation, "ROOT", tmp_path)
    (tmp_path / "a.json").write_text("x", "utf-8")
    m = tmp_path / "M"
    m.write_text("2d711642b726b04401627ca9fbac32f5c8530fb1903cc4db02258717921a4881 *a.json\n")
    assert evaluation.manifest_ok(m)
    (tmp_path / "a.json").write_text("y", "utf-8")
    assert not evaluation.manifest_ok(m)
