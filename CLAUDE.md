# BeaconDesk

BeaconDesk records what radios this PC and the owner's Pixel hear (Bluetooth, Wi-Fi, LAN, GPS), keeps the history in local SQLite and shows it on a loopback dashboard with a map. Work only in this repository, its worktrees under `../bd-work/` and scratch folders under `../bd-scratch/`. Leave other checkouts and global settings alone. Treat every real reading, location, device label and map tile as private.

For changes visitors will see, follow the [public docs checklist](docs/site/AGENTS.md) within your assigned scope. Flag any missing page updates in your handoff.

## Who may change BeaconDesk

Only the **Director**, started by the owner (or by the owner's front-door chat) in the main checkout `C:\Users\devin\Projects\BeaconDesk` on the owner's PC, merges or pushes to `main`. Its leads and builders work in `../bd-work/` and never touch `main`.

Everything else (another app such as ChatGPT or Codex, a cloud session, another clone or folder) is **User-Dev**: work on a `user-dev/<name>` branch, label the pull request `User-Dev`, and never merge or push to `main`. User-Dev work is never merged automatically; the Director reviews or rebuilds what the owner wants kept. The owner may merge by hand.

Only the Director edits files in the main checkout: dashboard files are live as soon as they are saved. Git blocks for `main` are in `KeysAndMovingPs/HQ` (MIGRATION.md, "Git blocks"); they catch mistakes only, so follow this rule whether or not they are installed.

## Who reads what

`Owner -> Board Chair -> Director -> Core lead and Map & dashboard lead -> builders, reviewers, triage`. Orders go down one level and reports come up one level. Only the Director and the Board Chair talk to the owner. Company-wide rules are in `KeysAndMovingPs/HQ`; the rules in this file apply even when HQ is not available, and HQ never loosens them.

| You are | Read |
| --- | --- |
| Any chat the owner opened | [CHAIR.md](CHAIR.md) |
| Director | [DIRECTOR.md](DIRECTOR.md) |
| Core lead | [ORCHESTRATOR.md](ORCHESTRATOR.md) |
| Map & dashboard lead | [MAP_DASHBOARD_LEAD.md](MAP_DASHBOARD_LEAD.md) |
| Builder, reviewer or triage | [AGENTS.md](AGENTS.md) |

Product facts are in [docs/VISION.md](docs/VISION.md) and [docs/README.md](docs/README.md). Current goals are in [docs/NEXT.md](docs/NEXT.md).

## Map of the code

| Area | Files |
| --- | --- |
| Server and storage | `monitor.py`, `serve.py`, `server.py`, `library.py`, `inventory.py`, `portable.py` |
| Receivers and radios | `receiver.py`, `collectors.py`, `airwaves.py`, `gateway.py`, `identity.py`, `wifi_info.py` |
| Map analysis and screens | `atlas.py`, `positioning.py`, `patterns.py`, `atlas.js`, `atlas.css`, `dashboard.js`, `dashboard.css`, `index.html` |
| Phone app | `Pixel/` |

## Commands

The only test command, from the root of the tree being tested:

```powershell
python -I -S -B check.py
```

It needs Python 3.12 or later and Node 22.13 or later. It runs `tests/ui/*.test.js`, copied flat into its scratch root. Never run tests any other way (the one exception: `tests\smoke.py`, by the Director after the owner's yes), and never pipe it before a commit: a pipe hides its failure. It does not compile Java, run `tests/smoke.py`, or exercise the code it does not list in `check.py`.

`python serve.py status` shows whether the server is up. Only the Director runs `serve.py` (see DIRECTOR.md). Its `--restore-link` option uses `adb` to restore the paired phone's port mapping; that one use is approved (owner, 2026-12-26).

Never run as a check, and never without the owner's yes: `Start.cmd`, `python monitor.py`, `Connect Pixel.cmd`, `Wireless Pixel.cmd`, `Pixel\connect.py`, `Pixel\Build.ps1`, `python portable.py export` or `restore`, `tests\smoke.py`, `adb`.

## Rules for every agent

- Tests run only through `check.py`. No agent reads, prints, copies or commits a key: `pixel.key`, `*.jks`, tokens or environment secrets.
- `%LOCALAPPDATA%\BeaconDesk`, `%LOCALAPPDATA%\BeaconDesk-dev`, `logs/` and `backups/` are real data. Do not open them. Use made-up fixtures.
- The main checkout `C:\Users\devin\Projects\BeaconDesk` is what the running server serves. Dashboard files are read on every request, so a merged screen change is live at the next page load. Merged Python applies at the next monitor start, which includes an automatic restart. Only the Director merges or commits there. Never switch its branch. Running `git worktree add` from it is fine. The owner's merge and push approval covers that merged code goes live; it is not a separate deploy.
- Never discard, stash, reset or overwrite the owner's uncommitted changes. No force push, no blanket `git add`.
- Each builder gets one small task, its own branch, worktree and scratch folder. No two work on the same file.
- Nothing merges until someone has read the whole diff and the check passes. A bug fix gets a test that failed first.
- A reviewer reads anything touching security, privacy, networking, payments, pairing, the phone app, `check.py` or releases.
- Tasks are scored 0 to 2 on Correct, Scope, Honest and Clean (defined in DIRECTOR.md).
- Do not take a report's word: read the commit. Say plainly what was not tested.
- Keep GPS, Bluetooth and Wi-Fi evidence distinct. Never derive exact coordinates or direction from signal strength. Keep original readings and uncertainty.
- No uploads of real data, images, backups, logs or signed builds.
- Normal work is allowed up to 95% of any plan window; above 95% nothing (owner, 2026-12-26). Never buy extra usage. Check with `get_usage`; if you cannot, use your superior's figure.

## Ask the owner first

Money; new accounts or permissions; weakening security or privacy; deleting the owner's data; keys or pairing; installing outside software; production deploys; anything Git cannot undo. Here that also means: building or installing the phone app, any `adb` or phone access, stopping or restarting the server, reading or copying the real database or logs, live checks, and publishing a GitHub release.

A yes passed from one agent to another is not the owner's approval. Only the Director carries out these actions, after the owner says yes in its chat. Waiting on the owner never stops other work: record the question, what it blocks and a recommendation.
