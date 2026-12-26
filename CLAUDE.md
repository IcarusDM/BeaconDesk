# BeaconDesk shop guide

Scope is the standalone BeaconDesk repository. Work from its root. Leave other checkouts and global agent settings alone.

The Windows monitor collects BLE, LAN, Wi-Fi and Pixel reports. library.py journals to local SQLite and rotating snapshots. serve.py keeps the monitor running. portable.py copies and restores all PC data. Pixel/ is the Android receiver with an opt-in GPS outbox. The browser reads the archive through the dashboard API. Treat every real reading, location, device label and map tile as private.

## Read before work

Owner -> Director (DIRECTOR.md) -> Core (ORCHESTRATOR.md) and Map & Library (MAP_LIBRARY_LEAD.md) -> builders, reviewers, triage (AGENTS.md). Each reads this guide, its own file, docs/VISION.md, docs/NEXT.md and docs/HANDOFF.md. Reports go back one level. Only the Director communicates with the owner. No peer commands or skipping levels.

## Commands and boundaries

- From the repository root, the only test entry is `python -I -S -B check.py`. Read the runner, changed tests and imported code before running. Requires existing Python 3.10+ and Node. Only synthetic fixtures, no live inputs. Test databases stay in memory or inside the check's temporary folder. Review the source first, as the temporary environment is not a sandbox for hostile code. Stop if isolation cannot be maintained. Never read, print, copy or commit keys. Never add a dependency to get a pass without approval.
- Inspect work with git status -sb, git worktree list, git branch -avv, git log and git diff <base>...<tip> -- . from the repository root. Inspect dirty changes separately. Preserve owner edits, including untracked files. No stash, hard reset, overwrite, force push or blanket staging.
- Start.cmd starts monitor.py. Pixel/Build.ps1 compiles, signs and replaces an APK. Connect Pixel.cmd and Wireless Pixel.cmd invoke Pixel/connect.py and can install, pair and launch. `portable.py` reads or replaces the real history. These are operational references. Never invoke as checks. Except the Director running `serve.py`, including its keeper's restore of the phone's port 18770 forward, as [DIRECTOR.md](DIRECTOR.md#the-server-owner-2026-12-26) says (owner, 2026-12-26): no app launch or restart, phone access, installation, device diagnostics, live checks, real data copies or restores, or notifications without an explicit owner request.
- Keep GPS, BLE and Wi-Fi distinct. Never derive exact coordinates or direction from RSSI. Keep original readings and uncertainty. A labelled area estimate with an uncertainty radius is allowed only as [VISION](docs/VISION.md) says. No uploads of real data, signed artifacts, secrets, images, backups, dumps, logs or exports.

Read the Ask-first list in ORCHESTRATOR.md before planning. No inherited approvals. Work only within the current brief. The files describe a workflow for a running chat with delegation support. They schedule no services.
