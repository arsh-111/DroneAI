# Phase 7 UI artifacts

All screenshots here are from **headless Chromium** (Playwright 1.65.2 container), not Edge or a human browser.

- `audit/`: the **before** set, taken of the Phase 6 UI (`7ec10c8`) before any redesign. `shot.cjs` made it; `notes.json` holds tab-order and overflow notes. `insecure/` is the same app opened from a non-localhost `http://` origin, where `crypto.randomUUID` was missing.
- `slice1/`: the slice 1 build (`f94df4c`). Dark and light themes at 1440, 1280, 768 and 390 px; `checks.json` and `smoke-local-image.json`.
- `final/`: the finished Phase 7 UI, from the local image built from the committed source:
  - `<theme>-<width>-1-welcome.png`, `-2-after-run-demo.png` (inline panel from 1280 px, sheet below), `-3-overview.png`, and at 1440 and 390 px `-4-incidents.png`, `-4-frames.png` (Search), `-4-analyst.png`.
  - `dark-1440-5-truck-visits-search.png`, `dark-1440-6-run-demo-focused.png`, `dark-1440-7-fonts-blocked.png`.
  - `checks.json`: page overflow per view, console errors, fonts and content type, tabular figures, keyboard path, blocked fonts, non-secure origin, reduced motion, external requests.
  - `axe.json`: axe-core results (WCAG 2.1 A/AA) for 20 page states.
  - `e2e.json`: Playwright JSON report of the operator flow and the click-count test, with click counts as annotations.
  - `smoke-local-image.json`: the smoke-suite transcript.
  - `final.cjs`: the script that made all of the above.
