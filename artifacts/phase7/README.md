# Phase 7 UI artifacts

All screenshots here are from **headless Chromium** (Playwright 1.65.2 container), not Edge or a human browser.

- `audit/`: the **before** set, taken of the Phase 6 UI (`7ec10c8`) before any redesign. `shot.cjs` made it; `notes.json` holds tab-order and overflow notes. `insecure/` is the same app opened from a non-localhost `http://` origin, where `crypto.randomUUID` was missing.
- `slice1/`: the slice 1 build (local image `sentinelai:p7s1`), dark and light themes at 1440, 1280, 768 and 390 px: `<theme>-<width>-1-welcome.png`, `-2-after-run-demo.png`, `-3-overview-after-demo.png`. `slice1.cjs` made them and wrote `checks.json` (overflow, fonts, tabular figures, keyboard path, blocked fonts, insecure origin, external requests). `smoke-local-image.json` is the smoke-suite transcript against the same image.
