import json
from datetime import datetime

from sentinel.simulator import deliveries, expand, list_scenarios, load_scenario

ALLOWED = {
    "frame": {"frame_id", "captured_at", "raw_description"},
    "telemetry": {
        "observed_at",
        "lat",
        "lon",
        "altitude_m",
        "heading_deg",
        "battery_percent",
        "zone",
        "drone_state",
    },
}


def _stream(sid, split="dev"):
    return [json.loads(r) for r in deliveries(sid, split)]


def test_expansion_is_byte_identical_for_same_spec():
    for split in ("dev", "heldout"):
        for spec in list_scenarios(split):
            assert json.dumps(expand(spec)) == json.dumps(expand(spec))


def test_records_carry_only_runtime_fields():
    for split in ("dev", "heldout"):
        for spec in list_scenarios(split):
            for rec in _stream(spec.scenario_id, split):
                assert set(rec) == {"kind", "payload"}
                assert set(rec["payload"]) == ALLOWED[rec["kind"]]


def test_heldout_frame_counts_match_reviewed_sheet():
    counts = {
        s.scenario_id: sum(r["kind"] == "frame" for r in _stream(s.scenario_id, "heldout"))
        for s in list_scenarios("heldout")
    }
    assert counts == {
        "H1": 40,
        "H2": 42,
        "H3": 27,
        "H4": 21,
        "H5": 21,
        "H6": 21,
        "H7": 46,
        "H8": 93,
    }


def test_off_grid_key_frame_replaces_grid_frame():
    ids = {r["payload"]["frame_id"] for r in _stream("H2", "heldout") if r["kind"] == "frame"}
    assert "H2-1201-231129" in ids and "H2-1201-231130" not in ids


def test_telemetry_continues_while_docked_and_respects_missing_ranges():
    tel = [r["payload"] for r in _stream("H7", "heldout") if r["kind"] == "telemetry"]
    by_time = {t["observed_at"][11:19]: t for t in tel}
    assert by_time["09:15:00"]["drone_state"] == "docked"
    assert by_time["09:15:00"]["zone"] == "dock" and by_time["09:15:00"]["altitude_m"] == 0.0
    assert by_time["09:11:30"]["battery_percent"] == 22
    assert not any("09:24:00" <= k <= "09:26:00" for k in by_time)
    assert by_time["09:26:30"]["battery_percent"] == 13


def test_delivery_is_time_ordered_except_late_frames():
    stream = _stream("D4")
    frames = [r["payload"] for r in stream if r["kind"] == "frame"]
    ids = [f["frame_id"] for f in frames]
    assert ids.count("D4-1207-100100") == 2  # exact duplicate delivered right after the original
    assert ids.index("D4-1207-100200") > ids.index(
        "D4-1207-100300"
    )  # late frame delivered after 10:03:00
    conflict = [f for f in frames if f["frame_id"] == "D4-1207-100130"]
    assert len(conflict) == 2 and conflict[0]["raw_description"] != conflict[1]["raw_description"]
    naive = next(f for f in frames if f["frame_id"] == "D4-1207-100330")
    assert datetime.fromisoformat(naive["captured_at"]).tzinfo is None


def test_dev_scenarios_are_listed_and_valid():
    assert [s.scenario_id for s in list_scenarios("dev")] == [
        "D1",
        "D2",
        "D3",
        "D4",
        "D5",
        "D6",
        "D7",
        "D8",
        "D9",
    ]
    assert load_scenario("D2").split == "dev"
