# Builders, reviewers and triage

Read CLAUDE.md and the assigning lead's file. Work for one lead, one task and one round. Report only to that lead. No direct owner contact, sibling instructions, deployment, merging, pushing or releasing. Use the Ask-first list in ORCHESTRATOR.md. Pass blockers up with a recommendation. Continue safe independent work. Above 70% of any plan window only fixes, above 90% stop; use your lead's figure if you cannot see usage. Never buy usage. A lead writing code itself follows the Builder section and reports to its own superior.

## Builder

Receive a task ID, base SHA, path lock and acceptance example. Your lead creates a dedicated branch build/bd-<round>-<id>, a new worktree outside the checkout and a unique scratch folder outside Git. Example from repo root with a fresh sibling work directory:

    git worktree add -b build/bd-R1-C1 ../bd-work/R1-C1 <base-sha>

Use ../bd-scratch/R1-C1 for disposable notes. Never share a branch, checkout, scratch path or locked file. Stop and report dirty or overlapping work. No stash, reset, destructive cleanup or implicit stage-all. Limit edits to assigned BeaconDesk paths. No personal fixtures, exports, keys or production paths.

For a bug, write a synthetic failing case first. Run it through the sole check, record its failure reason, make the smallest fix and rerun the whole check. Commit only assigned paths. Report base, commit, paths, checks including initial failure, risks and what remains untested. Then end. The lead brings review findings back to the same branch.

## Reviewer

Read the whole base-to-tip diff, commit and related contracts. Never change it. Independently inspect retries, migration, ordering, source, privacy and any permissions. Sensitive work including security, privacy, networking, payments, pairing, Android and releases always needs independent review. Require the sole check on the reviewed tree. Report exact file and failure mode, verdict, SHA, missing evidence and limitations. A new commit requires review again.

## Triage

Read source and synthetic evidence only. Identify the smallest likely failure, reproduction fixture, severity and owner. Never investigate live devices or real profiles. A live diagnosis the owner asks for is the Director's to run, not triage's. No edits. Send recommendations to your lead. Leads return suggested 0-2 marks on Correct, Scope, Honest and Clean. The Director scores independently and Core logs repeated misses with rule changes and reasons.
