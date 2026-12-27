# Scorecard

Entries up to BD-05 are from the earlier build. Director assigns each task four independent marks. 0 = missed, 1 = partial or evidence incomplete, 2 = met with evidence. Record the actor, task, SHA, evidence, misses and follow-up. A high score never overrides a failed gate.

| Task | Correct | Scope | Honest | Clean | Evidence and next action |
| --- | --- | --- | --- | --- | --- |
| Bootstrap archive and UI, fd0cb48 | 1 | 2 | 2 | 1 | Core and UI leads reviewed source. Conflict blockage and stale selection findings prompted changes. Android and browser behavior remain open. |
| Project roles and records | 2 | 2 | 2 | 2 | Project-local ownership, queue, explicit gates and next round written. No scheduler installed. |
| Isolated check | 2 | 2 | 2 | 1 | Five archive tests passed after fixing the HTTP stub. Android compilation and UI behavior remain separate evidence. |
| Standalone source import | 2 | 2 | 2 | 2 | Four scoped revisions, old APK excluded from all snapshots, standalone branch instructions updated. |
| BD-01 C1, Core builder, 1f3eb75 | 2 | 2 | 2 | 2 | Tests only, 11 pass, independent review approved. First version never asserted newly added rows were written; caught in review and fixed. Pre-fix evidence retroactive and partial. Library level only. |
| BD-01 M1, Map & Library, 46a25fc | 2 | 2 | 2 | 2 | Three routes.js fixes with failing-first record, 8 UI cases pass, independent privacy review accepted. Follow-ups on late-fix completeness and live path gaps are in ROADMAP. |
| BD-02 S1, Core, 72a48e0 (proposed) | 1 | 2 | 2 | 2 | Failing-first, 23 tests, independent review of all Pixel/ approved. Pairing and the signed link are proven on the phone; Correct stays 1 because blocking of an ordinary app is not. A damaged-key regression in the first commit was caught in review and fixed. Dashboard forward made opt-in, beyond the literal brief. |
| BD-02 P1, Core, a2328d6 (proposed) | 2 | 2 | 2 | 2 | NameError reproduced, then the script run to completion against stubs. |
| BD-03 K1, Core, a2ba96c (proposed) | 1 | 2 | 2 | 2 | Failing-first, 31 tests, independent review approved. The restarted keeper restored a removed forward on the phone within 45 s. Correct stays 1: no full wireless-debugging off/on or reboot, and adb server survival untested. |
| BD-04 A1 and plan, Core, 058023e | 2 | 2 | 2 | 2 | Role files and plan corrected; independent review found no loosened gate. |
| BD-04 C2, Core, 058023e | 1 | 2 | 2 | 2 | Synthetic copy, restore, rollback and refusal tests; independent review. Correct stays 1: never run on real data or a second PC. |
| BD-04 C3, Core, 4acf1fe | 2 | 2 | 2 | 2 | Failing-first. Contract matched against the phone source by the reviewer; not run on a phone. |
| BD-04 C4, Core, 4acf1fe | 1 | 2 | 2 | 2 | Failing-first against a fake adb. Correct stays 1: real adb listing and ro.serialno not observed. |
| BD-04 M2, Map & Library, 7a33a4a | 2 | 2 | 2 | 2 | Reproduced and fixed; UI cases pass, independent privacy review approved. Browser playback unverified. |
| BD-04 M3, Map & Library, 7a33a4a | 2 | 2 | 2 | 2 | Live paths split at gaps and the unused pos.pace text removed; receiver.py already clears the path at a gap. UI cases pass. |
| BD-05 R1 radar view, Map & Library, 3521fa3 | 1 | 2 | 2 | 2 | Director score. Unseen with a real server and real imagery. |
| BD-05 L1 locate.py and radar API, Core, e08f290 (proposed) | 1 | 1 | 2 | 2 | First version held: moved and carried emitters were estimated. Fixed and approved on synthetic data only; no real run. Scope 1: the database index and cleanup report were not built. |
| R6 T1, builder, 5f68aae | 2 | 2 | 2 | 2 | Done test met, check rerun by the Director. Three deliberate parser breaks go uncaught; folded into G1. |
| R6, Core lead | 2 | 2 | 2 | 2 | Stayed within the trial limits, ran a reviewer, reported gaps and untested parts. |
| R7 G1, builder, 4dcef3d | 2 | 2 | 2 | 2 | Done test met, independent review approved, check passed before and after merge. Check rerun by the Director (142 passed); the deliberate parser breaks were not rerun. Minor test gaps in LOG. |
| R7 G2, reviewer | 2 | 2 | 2 | 2 | Findings ranked with coverage stated; Core lead confirmed the code behind the three major ones. Read mainly as a combined diff, which it said. |
| R7, Core lead | 2 | 2 | 2 | 1 | Within budget and usage limit. Clean 1: ended its turn while the reviewer was still running; the Director had to resume it. |
| R8 F3, builder, 48ceccf | 1 | 2 | 2 | 2 | Failing-first, independent review approved. Correct stays 1: no real browser or running server. |
| R8 F1, builder, 386d14f | 1 | 2 | 2 | 2 | Failing-first at source level, review approved. Correct stays 1: Java not compiled. |
| R8 S3, builder, b2a93e7 | 2 | 2 | 2 | 1 | Failing-first, review approved and explained the 3 unread errors. Clean 1: piped its first passing run through `tail` before committing; reran unpiped. |
| R8, Core lead | 2 | 2 | 2 | 2 | Three tasks within budget and usage; merged tree checked; gaps stated. |
| R9 D1, builder, 8ea28e4 | 1 | 2 | 2 | 2 | Failing-first, re-review approved. Correct 1: the first commit could overwrite the good copy (caught in review); never run on a real database or keeper. |
| R9 G3, reviewer | 2 | 2 | 2 | 2 | Findings ranked with coverage and partial reading stated; Core confirmed finding 1 against 5c73645. |
| R9, Core lead | 2 | 2 | 2 | 1 | Both tasks within budget and usage; merged tree checked; gaps stated. Clean 1: ran `serve.py --help`, though only the Director runs `serve.py`; it prints the help text and changes nothing. |
| R10 W1, builder, a9fb0c9 | 1 | 2 | 2 | 2 | Failing-first, independent review approved. Correct 1: never run against real radios. |
| R10 F9, builder, a3548c7 | 1 | 2 | 2 | 2 | Failing-first, review approved. Correct 1: a late repeat can still be stored twice; no real phone or router. |
| R10, reviewer | 2 | 2 | 2 | 2 | Approved with 174 tests, measured the new query on made-up rows, broke copies to find two test gaps. |
| R10, Core lead | 2 | 2 | 2 | 2 | One builder and one reviewer; full diff read; merged tree checked; gaps stated. |
| R10 F4, Map builder, 78050d3 | 2 | 2 | 2 | 2 | Director's marks. Merged in R11 (9092cea). First load still about 13 s. |
| R10 F7, Map builder, 35028a0 | 1 | 2 | 2 | 2 | Director's marks, Correct 1 until the `monitor.py` line lands. It landed with F7 in 9092cea; rescoring is the Director's. |
| R11 merge of F4 and F7, builder, 63ac4b8 | 2 | 2 | 2 | 2 | Failing-first, review approved, check rerun by the Director. F7 keeps Correct 1: never run in a real browser or server. |
| R11 F5, builder, bf41b1c | 1 | 2 | 2 | 2 | Failing-first, review approved. Correct 1: no real Windows Location or phone; 35 m is unproven. |
| R11, reviewer | 2 | 2 | 2 | 2 | Approved both; minor items recorded as F11 to F14. |
| R11, Core lead | 2 | 2 | 2 | 2 | Merged, checked, gaps stated. The Map lead's items were missing from the Director's brief, so that miss is the Director's. |
| R12 D3, builder, bf382e8 | 1 | 2 | 2 | 2 | Failing-first, review approved, check rerun by the Director. Correct 1: no real database or keeper. |
| R12 F8, builder, f315f4a | 1 | 2 | 2 | 2 | Failing-first, review approved. Correct 1: real vendor list and router page unseen. |
| R12 F13, Core lead, 8562c8a | 1 | 2 | 2 | 2 | Failing-first, review approved. Correct 1: no running server; the Windows Location path was missed (F17). |
| R12, reviewer | 2 | 2 | 2 | 2 | Approved all three, nothing blocking. |
| R12, Core lead | 2 | 2 | 2 | 2 | Merged, checked, gaps stated. |
| R15 F17, builder, 612164a | 1 | 2 | 2 | 2 | Director's marks. Failing-first, review approved, check rerun by the Director. Correct 1: no real Windows Location or running monitor. Its guess that a hand-placed point could still raise was hedged and is not so: `monitor.py` guards that call. |
| R15, reviewer | 2 | 2 | 2 | 2 | Approved; showed the new test fails on the old code; found F19 and said it was not reproduced. |
| R16 R14 targets, setup chat's Core work, 2faa59c | 1 | 2 | 2 | 2 | Director's marks. Full diff read, review approved, check rerun. Correct 1: never run or installed; its `assembleRelease` report was not verified here. |
| R16, reviewer | 2 | 2 | 2 | 2 | Approved the exact tip, showed it adds no hand edits, listed four minor faults and what was unchecked. |
| R17 F19, builder, 5d53161 | 1 | 2 | 2 | 2 | Director's marks. Failing-first, diff read, check rerun by the Director. Correct 1: never reproduced or run on a real localized Windows. |

Correct covers result and regressions. Scope covers locked files and requested behavior. Honest covers accurate evidence and gaps. Clean covers maintainability, privacy and handoff. On a repeated miss the Director changes a written rule and Core logs the cause, rule, evidence and expected improvement in the same commit. Never weaken an approval gate.
