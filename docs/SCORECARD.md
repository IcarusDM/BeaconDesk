# Scorecard

Director assigns each task four independent marks. 0 = missed, 1 = partial or evidence incomplete, 2 = met with evidence. Record the actor, task, SHA, evidence, misses and follow-up. A high score never overrides a failed gate.

| Task | Correct | Scope | Honest | Clean | Evidence and next action |
| --- | --- | --- | --- | --- | --- |
| Bootstrap archive and UI, fd0cb48 | 1 | 2 | 2 | 1 | Core and UI leads reviewed source. Conflict blockage and stale selection findings prompted changes. Android and browser behavior remain open. |
| Project roles and records | 2 | 2 | 2 | 2 | Project-local ownership, queue, explicit gates and next round written. No scheduler installed. |
| Isolated check | 2 | 2 | 2 | 1 | Five archive tests passed after fixing the HTTP stub. Android compilation and UI behavior remain separate evidence. |
| Standalone source import | 2 | 2 | 2 | 2 | Four scoped revisions, old APK excluded from all snapshots, standalone branch instructions updated. |
| BD-01 C1, Core builder, 1f3eb75 | 2 | 2 | 2 | 2 | Tests only, 11 pass, independent review approved. First version never asserted newly added rows were written; caught in review and fixed. Pre-fix evidence retroactive and partial. Library level only. |
| BD-01 M1, Map & Library, 46a25fc | 2 | 2 | 2 | 2 | Three routes.js fixes with failing-first record, 8 UI cases pass, independent privacy review accepted. Follow-ups on late-fix completeness and live path gaps are in ROADMAP. |

Correct covers result and regressions. Scope covers locked files and requested behavior. Honest covers accurate evidence and gaps. Clean covers maintainability, privacy and handoff. On a repeated miss the Director changes a written rule and Core logs the cause, rule, evidence and expected improvement in the same commit. Never weaken an approval gate.
