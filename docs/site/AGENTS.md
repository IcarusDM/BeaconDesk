# Update the public BeaconDesk pages

Follow the repository's role, scope, privacy and review rules. Include a public
documentation check in the handoff for each feature, fix or release. If a
necessary file belongs to someone else, give the lead its path and the proposed
edit for the same change.

1. Read [icarus.yml](icarus.yml) and compare its listed guides with the
   implementation, tests and recent commits. On the first pass, also check
   for shipped features the public guides missed.
2. Update [overview.md](overview.md) and the affected pages. Put setup and
   commands in the Windows guide, collection changes in the signal guide and
   evidence or uncertainty changes in the map guide. Keep planned work in
   the roadmap. Explain what changed, how to use it, and its limits.
3. Check the tagline, status and highlights in the manifest. For a new public
   guide, add a title and repository-relative Markdown file under `pages`.
   Check that each listed file exists with the correct case. Use relative
   links between guides. Leave the checklist out of the public page list.
4. Use fictional examples only. Never include real observations, locations,
   device names, identifiers, map tiles, logs, keys or private discussions.
   Ground claims in verified behavior. A signal alone does not prove identity
   or location.
5. Report which pages changed, what you verified, and any gaps. If there was
   no visitor-facing change, explain why in the handoff.

The public Icarus site reads the listed pages from the default branch after
review and merge. This checklist grants no additional publishing permissions.
