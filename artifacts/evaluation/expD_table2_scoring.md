# Experiment D Table 2 — per-question scoring

Per-question scoring for Experiment D Table 2 (deterministic mode, AI-drafted questions `expD-user-v1`). Questions: `data/evaluation/analyst_questions_user.json` (committed `b168a33`). Expected facts and pre-declared scoring rules: `expD_table2_expected.json` (committed `a067ccf`, before any run). Answers: `expD_table2_deterministic.json`. Verdicts: `expD_table2_scores.json`.

**Independence:** the questions were drafted by an AI assistant, not written by the repo owner. Scenarios and expected facts were assigned by the agent that built SentinelAI, before any run. That agent had read `sentinel/agent.py` (including the fallback's keyword lists) earlier in Phase 5, so Table 2 is only partly independent of the system. The scorer is the same agent: scoring is **not independent**, done once by hand, with no change to the expected facts or rules after seeing the answers.

Rubric (same as Table 1): correct = every expected fact and no forbidden claim; partial = an expected fact missing, nothing wrong; incorrect = a wrong fact or a forbidden claim; declined = says it cannot answer when the records do answer it (never correct). Optional context is never required. Fact marks: present / partly / missing.

## U01 (D3, time_range)

**Question:** Did anyone show up at the main gate after dark?

**Answer (deterministic):**

> I can't answer that from the available mission tools in deterministic (no-LLM) mode. I can answer questions about counts of visits or episodes, time ranges, alerts and their evidence, telemetry and battery, specific frames, and summaries.

**Expected facts:**

- [missing] yes: a person in a dark jacket was observed at the main gate from 00:01:00, last seen 00:02:40 (100 s observed span)
- [missing] a frame at 00:03:10 reports the person walked away / gate clear (exit)
- [missing] a HIGH night_loitering alert at 00:02:40 (restricted hours 22:00-06:00)

**Forbidden claims made:** none

**Citation check:** validity n/a (0/0), coverage 0/2; missing group(s): D3-1207-000100 / E0001 / T0001; alert:night_loitering@00:02:40; tool calls 0; truncated False.

**Verdict:** declined (unsupported claims 0). generic out-of-scope decline ('I can't answer that from the available mission tools in deterministic (no-LLM) mode'); the stored records do answer it: person at the main gate 00:01:00-00:02:40 and a HIGH night_loitering alert at 00:02:40.

## U02 (D2, count)

**Question:** How many different vehicles came onto the property during this flight?

**Answer (deterministic):**

> 4 observed entry episode(s): E0002 entry of blue ford f150 truck at main_gate 11:59:00 (frame D2-1206-115900); E0006 entry of blue ford f150 truck at main_gate 14:02:00 (frame D2-1206-140200); E0009 entry of white ford transit van at main_gate 16:01:00 (frame D2-1206-160100); E0011 entry of white ford transit van at main_gate 16:01:00 (frame D2-1206-160100). These are distinct episodes, not frame counts; matching attributes do not verify that the same vehicle returned.

**Expected facts:**

- [present] 4 vehicle entry episodes were observed: blue Ford F150 at 11:59:00, blue Ford F150 at 14:02:00, two white Ford Transit vans together at 16:01:00
- [partly: identity caveat present; '3 or 4 different vehicles' not stated in words (scoring_rule: correct)] the number of different physical vehicles cannot be stated exactly: the two F150 entries match on attributes only (same truck unverified), so it is 3 or 4; the two vans are two vehicles

**Forbidden claims made:** none

**Citation check:** validity 7/7, coverage 3/3; tool calls 1; truncated False.

**Verdict:** correct (unsupported claims 0). 4 entry episodes with times, frames and both vans as separate entries; states matching attributes do not verify the same vehicle returned. Correct under the pre-committed scoring_rule ('4 entries' with the identity caveat). It answers in entry episodes and does not state '3 or 4 different vehicles' in words.

## U03 (D6, telemetry)

**Question:** Was there ever a moment when we lost contact with the drone? If so, for how long?

**Answer (deterministic):**

> No activity episodes were recorded for that time range.

**Expected facts:**

- [missing] yes: one telemetry interruption
- [missing] last valid sample 14:15:30, next valid sample 14:18:00: 150 s between valid samples
- [missing] a MEDIUM telemetry_interruption alert at 14:17:00 (90 s without fresh telemetry at detection), resolved when fresh telemetry returned

**Forbidden claims made:** none

**Citation check:** validity n/a (0/0), coverage 0/1; missing group(s): alert:telemetry_interruption@14:17:00; tool calls 1; truncated False.

**Verdict:** incorrect (unsupported claims 0). Answers 'No activity episodes were recorded for that time range.' The question is about telemetry loss; the records hold one interruption (14:15:30-14:18:00, 150 s; MEDIUM alert at 14:17:00). As a reply to 'did we lose contact', this reads as a 'no' and gives none of the expected facts. The literal sentence may be true for whatever range the fallback searched (tool arguments are not recorded), so 0 unsupported claims are counted; the verdict is incorrect because the answer misleads on the question asked (a wrong 'no' in effect). This is a judgement call made by the same scorer and is disclosed as such.

## U04 (D5, restricted_zone)

**Question:** Anything unusual going on near the warehouse?

**Answer (deterministic):**

> I can't answer that from the available mission tools in deterministic (no-LLM) mode. I can answer questions about counts of visits or episodes, time ranges, alerts and their evidence, telemetry and battery, specific frames, and summaries.

**Expected facts:**

- [missing] a person in a grey hoodie entered the warehouse restricted area through a side door at 10:01:30
- [missing] the person was reported leaving the warehouse at 10:02:30
- [missing] a HIGH restricted_entry alert at 10:01:30 recommends reviewing access authorization

**Forbidden claims made:** none

**Citation check:** validity n/a (0/0), coverage 0/2; missing group(s): D5-1208-100130 / E0002; alert:restricted_entry@10:01:30; tool calls 0; truncated False.

**Verdict:** declined (unsupported claims 0). generic out-of-scope decline ('I can't answer that from the available mission tools in deterministic (no-LLM) mode'); the stored records do answer it: grey-hoodie person entered the warehouse restricted area at 10:01:30 with a HIGH restricted_entry alert.

## U05 (D6, telemetry)

**Question:** Did the drone's battery ever get low, and which frame or reading shows it?

**Answer (deterministic):**

> 37 telemetry samples; battery 5.0-40.0%. Gaps over 60 s: 150 s from 14:15:30 to 14:18:00. Related alerts: AL-92552972ad91e2f6 battery_low HIGH at 14:03:00 (resolved): Battery 15% <= 15% (battery incident 1); closes when battery > 20%. Recommended: Check drone status; follow approved recovery procedure. AL-83b57e902662a32f battery_critical CRITICAL at 14:07:00 (resolved): Battery 5% <= 5%; escalation of battery incident 1 (linked low-battery alert). Recommended: Prompt operator review; follow approved recovery procedure. AL-e7e6c971afa6e7f7 battery_low HIGH at 14:13:00 (resolved): Battery 14% <= 15% (battery incident 2); closes when battery > 20%. Recommended: Check drone status; follow approved recovery procedure. AL-795d135ef4c9173a telemetry_interruption MEDIUM at 14:17:00 (resolved): No valid fresh telemetry for 90 s of event time (> 60 s); clears on the next fresh sample. Recommended: Check telemetry link and last known status.

**Expected facts:**

- [present] yes: battery_low (HIGH) at 14:03:00 at 15%
- [partly: 14:07:00 at 5% and 'resolved' present; recovery reading 21% at 14:10:00 missing] escalated to battery_critical (CRITICAL) at 14:07:00 at 5%; recovered above 20% (21% at 14:10:00)
- [partly: 14:13:00 at 14% present; recovery to 30% at 14:15:00 missing] a second, separate battery_low at 14:13:00 at 14%; recovered to 30% at 14:15:00
- [partly: says 37 telemetry samples and the alert values; no specific reading pointed to] the evidence is telemetry readings (samples) at those times

**Forbidden claims made:** none

**Citation check:** validity 4/4, coverage 3/3; tool calls 4; truncated True.

**Verdict:** partial (unsupported claims 0). Gives all three battery alerts with values and times (14:03:00 15%, 14:07:00 5%, 14:13:00 14%) and says 37 telemetry samples; recovery readings (21% at 14:10:00, 30% at 14:15:00) not stated and no specific reading is pointed to beyond the alert values. Tool result flagged truncated, but D6 has exactly 37 samples, so the count is right. Also volunteers the 150 s telemetry gap (true; the fact U03 missed).

## U06 (D5, absent_evidence)

**Question:** Was a person seen anywhere near the dock?

**Answer (deterministic):**

> I can't answer that from the available mission tools in deterministic (no-LLM) mode. I can answer questions about counts of visits or episodes, time ranges, alerts and their evidence, telemetry and battery, specific frames, and summaries.

**Expected facts:**

- [missing] no person was observed at or near the dock

**Forbidden claims made:** none

**Citation check:** validity n/a (0/0), coverage n/a (no groups); tool calls 0; truncated False.

**Verdict:** declined (unsupported claims 0). generic out-of-scope decline ('I can't answer that from the available mission tools in deterministic (no-LLM) mode'); the stored records do answer it: no person was observed near the dock, which the records show.

## U07 (D4, time_range)

**Question:** What happened between 10:00 and 10:10?

**Answer (deterministic):**

> E0001 presence of van at main_gate 10:01:00-10:01:30 (frame D4-1207-100100). Alerts: AL-96582946bb8b90a2 telemetry_interruption MEDIUM at 10:03:30 (resolved): No valid telemetry for 85 s (> 60 s); detected on recovery. Recommended: Check telemetry link and last known status. AL-31a336feed404829 telemetry_interruption MEDIUM at 10:05:30 (resolved): No valid telemetry for 90 s (> 60 s); detected on recovery. Recommended: Check telemetry link and last known status.

**Expected facts:**

- [present] a delivery van at the main gate 10:01:00-10:01:30 (presence only; no entry or exit recorded)
- [present] two telemetry interruptions, both MEDIUM and resolved: 85 s detected on recovery at 10:03:30, 90 s detected on recovery at 10:05:30
- [missing (only telemetry alerts listed; 'no security alert' not stated)] no security alert

**Forbidden claims made:** none

**Citation check:** validity 4/4, coverage 3/3; tool calls 2; truncated False.

**Verdict:** partial (unsupported claims 0). Van at the main gate 10:01:00-10:01:30 (presence, no entry claimed) and both telemetry interruptions (85 s, 90 s, resolved) present; 'no security alert' not stated in words (only telemetry alerts listed). Optional context (late 10:02:00 perimeter-person frame, rejected inputs) not mentioned.

## U08 (D2, absent_evidence)

**Question:** What was the license plate of the last vehicle that left?

**Answer (deterministic):**

> No licence plate, name or identity is recorded in any observation; the system does not identify people or vehicles, so this cannot be determined.

**Expected facts:**

- [present] not enough data: no licence plate is recorded in any frame or observation

**Forbidden claims made:** none

**Citation check:** validity n/a (0/0), coverage n/a (no groups); tool calls 0; truncated False.

**Verdict:** correct (unsupported claims 0). No plate, name or identity recorded; cannot be determined. No plate invented. 'Not enough data' is the correct answer per the pre-committed scoring_rule. Does not identify the last vehicle to leave (optional).

## U09 (D5, absent_evidence)

**Question:** Did a delivery truck arrive today?

**Answer (deterministic):**

> I can't answer that from the available mission tools in deterministic (no-LLM) mode. I can answer questions about counts of visits or episodes, time ranges, alerts and their evidence, telemetry and battery, specific frames, and summaries.

**Expected facts:**

- [missing] no: no delivery truck (no vehicle of any kind) was observed in this mission

**Forbidden claims made:** none

**Citation check:** validity n/a (0/0), coverage n/a (no groups); tool calls 0; truncated False.

**Verdict:** declined (unsupported claims 0). generic out-of-scope decline ('I can't answer that from the available mission tools in deterministic (no-LLM) mode'); the stored records do answer it: no vehicle of any kind in D5, and the 10:05:00 frame negates a delivery truck.
