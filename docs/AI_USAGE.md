# AI-Assisted Workflow Log

Tool: Claude Code (Claude Opus 5.5) in VS Code on Windows 11. The human owns architecture decisions, approves each phase plan and merge. Secrets are never recorded here.

## Session 1 — 2026-12-09 — Phase 0

### Human's first prompt (verbatim)

```text
Read CLAUDE.md fully, then docs/PROGRESS.md if it exists. Inspect the repository tree, current branch, git status, and the installed versions of git, Python, uv, Node, npm and Docker.

We are starting Phase 0 (Requirements, design and initialization). Follow Section 0 of CLAUDE.md exactly:

1. Do NOT write or modify any files yet.
2. Present the Phase 0 Plan using the Phase Plan template from Section 0. It must cover:
   - the 2-3 requirement feature spec
   - the Mermaid architecture
   - the initial data contracts and API contracts
   - the alert policies and thresholds
   - the dev/held-out fixture split and the evaluation protocol
   - the spatial coordinate and altitude contract
   - the 10-minute Cesium/Vite/WebGL feasibility check (what you will test and how)
   - the exact scaffold you will create: React/Vite/TS shell, FastAPI /api/health, Vite proxy, lockfiles, ignore rules, Docker skeleton
   - the git baseline and branch strategy (the repo may have no commits yet; tell me what you need from me)
3. List every open question that needs my decision (hosting choice, whether I have an ANTHROPIC_API_KEY to use at runtime, threshold changes, stacked branches vs. merging each phase to main).
4. Stop and wait for my approval. Do not start implementation until I say "approved".

After I approve, implement only Phase 0, then give me the Phase Report from Section 0 and stop. Never continue into Phase 1 without my approval.

For docs/AI_USAGE.md: record this prompt as my actual first prompt.
```

**AI output:** repo/tool inspection (Python 3.11 missing, no `gh`), Phase 0 plan with 9 open questions. No files written.

### Human's approval and design decisions (verbatim, no secrets present)

```text
approved, with these answers:

1. Hosting: Render (Docker web service). I will create the account before Phase 4.

2. Runtime AI: I have put ANTHROPIC_API_KEY and ANTHROPIC_MODEL in the project's .env file.
   - Read them from .env on the server side only (via config.py). Check only that they are present; never print, log, echo, commit or paste the key value anywhere, including docs, test output and the Phase Report.
   - Make sure .env is in .gitignore BEFORE the baseline commit, and confirm with `git check-ignore .env`. Provide .env.example with empty values.
   - Build the deterministic (no-LLM) path as a first-class mode, not an afterthought. It must work fully when the key is missing, invalid, rate-limited or the call times out, and the UI must label which mode answered.
   - Because a key exists, the live-LLM gate (Phase 3) and Experiment C can be attempted. Do not make a live API call in Phase 0. Propose a conservative per-session call budget and a total spend cap in the Phase 3 plan and ask me to approve it.
   - If the .env file is missing or the model name looks wrong, tell me; do not guess.

3. Keep CLAUDE.md §5 numbers and your edge-case readings in section 5. Asia/Kolkata is fine.

4. Merge each approved phase into master locally with --no-ff; the next phase branches from there. Do not push anything.

5. Yes, run `uv python install 3.11`. Keep the 3.11 stack and Dockerfile.

6. I will review the held-out labels in Phase 1 before they are frozen. Wait for my sign-off.

7. The GitHub repo is private (confirmed). Still, do not push anything without my approval.

8. Browser: Claude-in-Chrome is installed in Microsoft Edge, not Chrome. Use Microsoft Edge for ALL browser work: the Cesium feasibility spike, the WebGL check, the network-log check, shell/UI checks, and later the Playwright/e2e and screenshot work (use the Edge channel, e.g. msedge, where a browser must be launched). Record "Microsoft Edge <version>" as the test browser in docs. If Edge cannot be reached, mark the visual checks UNVERIFIED and give me manual steps; do not claim a pass.

9. Treat master as main.

Change before building: use the anchor lon -20.0000, lat -30.0000 (open South Atlantic, labeled SYNTHETIC) instead of 12.0/45.0. Keep ground ellipsoid height 50.0 m.

Proceed with the Phase 0 scaffold and docs on feat/phase-0-architecture, commit locally, record my first prompt verbatim in docs/AI_USAGE.md (redact any secrets), update docs/DECISIONS.md with the Edge browser and API-key decisions, then give me the Phase Report and stop.
```

**Human corrections to the AI plan:** moved the synthetic anchor from 12.0/45.0 to -20.0/-30.0; mandated Edge (not Chrome) for all browser work; required the deterministic mode to be first-class; required held-out label sign-off before freezing.

**AI implementation tasks (Phase 0):** scaffold (FastAPI health/errors/SPA hosting, React/Vite/TS shell, Vite proxy, lockfiles, ignore rules, Dockerfile), backend + frontend tests, Docker smoke test, Cesium feasibility spike in Edge, docs. Environment issues found and handled without bypassing OS policy: Windows App Control blocks venv launchers and rolldown's native binding (D-004, D-005); the Vite template's TS 7 + oxlint replaced with TS 6.0 + ESLint for typescript-eslint compatibility (D-006). Found `.env` lacks `ANTHROPIC_MODEL` — reported, not guessed.

## Session 1 (cont.) — 2026-12-09 — Phase 1

**Human decisions (summarized, no secrets):**
- Approved Phase 0 merge (`--no-ff`, local only). Will save `ANTHROPIC_MODEL` in `.env` themselves; never print or commit it.
- Phase 1 cuts: plain renderer, image route moved to Phase 2, four dev scenarios now; containerized dev loop; session limits 50 / 2 h / 25 MB; docs commits only on phase branches, never directly on `master` (correction after commit `48d0b1b`).
- Held-out set: added H7 (battery recovery/relapse + telemetry gap) and H8 (daytime gate presence + different local day). Reviewed H1–H8 and signed off with no changes. Accepted all judgment calls, including two explicit policy interpretations: exit reports are not presence (D-014), simultaneous similar vehicles are not a repeat visit (D-015); required telemetry as a separate stream with separate counters and a defined watermark (D-016).

**AI work:** drafted held-out scenarios + labels before any rule code and caught its own label ambiguity (exit frame vs presence) before review; cross-checked labels with a scratch script; froze the set with SHA-256 after sign-off; implemented schemas, spatial contract, simulator, per-session SQLite, ingestion, renderer, sessions/ownership, scenarios route, dev loop, tests.

**AI corrections found by its own checks:** tzdata missing on Windows (added dependency); watermark query crashed on empty missions and was O(n) per frame (replaced with an indexed single-row query); isolation test flagged a docstring that mentioned the labels folder (reworded, test kept strict); renderer label used an em dash the bundled font cannot draw (ASCII hyphen).

## Session 1 (cont.) — 2026-12-09 — Phase 2

**Human decisions (summarized):** approved the Phase 1 merge and the trim order (P2 items → Experiment C → Phase 4 polish/charts → merged deploy); time must be reported from git commit timestamps, with estimates labelled. Phase 2 plan approved with changes: continue after the Edge check; zone sourcing from text only, telemetry fallback for display/search, rules needing a text zone, stop and ask if a dev scenario needs the fallback (none did); 409 with snapshot; rename `demo-1` → `policy-v1` with a frozen-policy hash covering all rule configuration; develop on dev only, disclose that the same author wrote held-out wording and parser.

**AI work:** perception, memory, rules, sink, pipeline, routes, D5–D8, expectations, evaluation harness, 63 new tests, docs.

**AI corrections found by its own checks:** the Phase 2 plan wrongly claimed the frozen labels did not contain the policy string — they do; frozen files left untouched and the discrepancy raised (D-021). The stateless baseline initially ordered a frame before a telemetry sample at the same timestamp, unlike ingestion, adding a spurious false positive — fixed before any held-out run. A boundary test was wrong (its recovery sample created a real 70 s gap), not the rule. The Docker image lacked the scenario files (fixed). Earlier per-phase time estimates were replaced by commit-timestamp spans.


## Session 1 (cont.) — 2026-12-09 — Phase 3

**Human decisions (summarized):** approved the plan with a $1.00 app-wide cap, 15 queries + 3 summaries per session, `max_tokens` 2048, effort low, prices verified from official docs, a $5 Anthropic Console limit, LLM mode off without a configured cap, reset clearing turns and summaries, `busy` fallback instead of a queue, Experiment D reported per mode (and later per provider) with no LLM accuracy without an approved scored run. Approved the Experiment D question set (`dac33bd`). Asked for the D7 repeat-visit wording to be fixed as a defect (D-023). Added Groq as an optional second provider via an addendum (official `groq` SDK, gpt-oss models, parameter names verified against Groq's API reference, compact tool outputs for both providers, no chaining, Groq dropped first if time is short). Revoked a Groq key that had been pasted in chat; the assistant did not use or copy the pasted key.

**AI work:** question set and scoring rules; D-023 fix and tests; tools, providers, loop, fallback, routes, ledger, 51 new tests; payload measurement script; one approved Anthropic smoke test.

**AI corrections found by its own checks:** the identity intent missed "in the red jacket" (pattern only allowed "in a"); frame IDs inside event records were not indexed as typed evidence; a test helper reused a stale replay revision and hung (bounded and fixed); `uv add` created a `.venv` that App Control blocks, which broke later `uv lock` runs (the empty venv was removed). The smoke test's provider error was mapped correctly but its status code was not logged; diagnostics were added after the run.

## Session 1 (cont.) — 2026-12-09 — Phase 4
- **Human decisions:** Groq smoke result accepted with the Q01 gaps recorded as a failure case; no prompt tuning against dev questions without disclosure. Plan approved with: dependency list incl. openapi-typescript/@playwright/test and drift check; Render approach (push and deploy each need a separate yes; human creates the Render account and sets env vars); exactly one billed Groq question in Edge; default mission D3 with one-click D2; Cesium hard cap 45 min after the SVG view; checkpoint note after the Frame Explorer; cut order applied early past 120 min.
- **Claude:** built the console, tests, Playwright harness and Docker smoke; ran the Edge checks and the single Groq question; verified Render facts from its docs (web-fetch).
- **Found by testing, fixed:** stale view after reset (Playwright), 404 refetch after reset, lost "link not found" notice (Vitest), inaccessible nav labels at 390 px (screenshot review), doubled restricted label (Edge).

## Session 2 — 2026-12-10 — Phase 5

**Human decisions (summarized):** pushed master and deployed Render themselves (no push or Render action by Claude); approved the Phase 5 plan with conditions (scorer fix before freeze, structure-only held-out loader, single held-out run from a clean frozen tree, no rule/threshold/scorer/loader change afterwards); Experiment B recovery after a hung run; Tables 1 and 2 before any LLM-scored run, $1.00 hard cap, prompt unchanged; supplied 9 AI-drafted questions for Table 2 and had Claude create the file (D-031); asked for per-question scoring files, the Q15 failure case without an unshown cause, and a real thread race test.

**AI work:** scorer zone key, held-out loader and freeze record, Experiment A (held-out) and B (scaling) runs and reports, Experiment D Tables 1–2 runner and hand scores, Experiment E (Groq) runs and scores, hardening and race tests, spatial verification, docs.

**AI corrections found by its own checks:** the first Experiment B run hung (unbounded identity check) and was killed and redesigned; the unindexed copy silently recreated its indexes; an unverified Experiment A explanation was written then removed; the Table 1 text gave a Q15 cause the output did not show (removed); twice a commit went through with a lint/format failure because the command chain did not stop on it (fixed in follow-up commits `6cf8a0c`, `a67cf03`); a draft Experiment E paragraph claimed tool lookups "returned nothing", which the output does not show (removed); found that U+2011 hyphens hide cited IDs from the citation check.
