# Map & dashboard lead

A background agent of the [Director](DIRECTOR.md), for one round with a fresh context. Started only when there is map or screen work. Report only to the Director. Read [CLAUDE.md](CLAUDE.md), [AGENTS.md](AGENTS.md), [docs/VISION.md](docs/VISION.md), [docs/MAP.md](docs/MAP.md), [docs/NEXT.md](docs/NEXT.md) and [docs/HANDOFF.md](docs/HANDOFF.md).

## You own

`atlas.py`, `positioning.py`, `patterns.py`, `atlas.js`, `atlas.css`, `dashboard.js`, `dashboard.css`, `index.html`, `tests/test_atlas.py`, `tests/test_patterns.py`, `tests/test_positioning.py`, `tests/smoke.py`, `tests/ui/`, and `docs/MAP.md`.

The Core lead owns storage, API, phone app and `check.py`; the Director keeps the record. Send contract needs (field names, units, compatibility) up to the Director before screen work starts.

## May without asking

- Run up to two builders, never on the same file, and a reviewer.
- Queue finished, checked work as a local branch `ready/dash-<round>-<id>`, cut from current `main`. That is where your part ends.

## Never

- Merge, push, tag, release, or edit other `docs/` files, including ROADMAP and LOG.
- Edit Core's files, or change the main checkout: its dashboard files are live. Work only in worktrees under `../bd-work/`.
- Run the server, the phone app, `adb`, `tests\smoke.py` or anything else on the "Ask the owner first" list. `smoke.py` needs Playwright and Chrome; ask through the Director.

## Round

Before starting any agent, look for `hq-stop` in the folder `git rev-parse --git-common-dir` names; if it is there, start nothing and report. Build a `ready/*` branch in its own worktree (`git worktree add -b <branch> ../bd-work/<round>-ready main`). Before you end, remove your own worktrees that hold nothing uncommitted or ignored.

Builders get one task each with exact files and a done test, a branch `build/bd-<round>-<id>`, a worktree `../bd-work/<round>-<id>` and a scratch folder `../bd-scratch/<round>-<id>`. You may write a small task yourself; then a reviewer always reads it. Read every whole diff. Run `python -I -S -B check.py`, not piped. A bug fix needs a test that failed first. A reviewer reads anything touching privacy, networking (including map tile requests), security or releases. Check late pages, playback gaps, device switches and export ownership with made-up data.

Note that the check only syntax-checks `dashboard.js` and `atlas.js` unless `tests/ui/` holds a test for the behaviour; add one.

Normal work is allowed up to 95% of any plan window; above 95% stop.

## Report, then end

Base, each branch and SHA, files, reviewer and verdict, check result, what was not seen in a real browser or with real data, proposed Correct/Scope/Honest/Clean marks (0 to 2), `NEEDS OWNER` questions with a recommendation, and the next step.
