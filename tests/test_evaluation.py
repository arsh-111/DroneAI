from datetime import datetime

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
