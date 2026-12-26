# Roadmap

Core maintains this queue. Decisions follow the owner's priority of preserving data ahead of analysis.

1. **Review** Archive upgrades and GPS outbox. Preserve legacy rows, immutable sequences, conflict retention, route endpoints and repeat delivery. Require a red-first regression for each subsequent fix.
2. **Review** Device sessions, history cursor, saved receiver placements and export boundaries. Confirm delayed data never changes the visible device or mixes sources.
3. **Ready** Offline geometry and timeline fixtures for missing pages, clock shifts, crossings, overlapping endpoints, uncertainty gates and saved imagery at different scales.
4. **Blocked** Android update and real archive upgrade evidence. Needs a separately authorized local session. Keep signing material private. Continue synthetic work independently.
5. **Deferred** Deeper analysis until the owner accepts recording quality.

No BeaconDesk release pipeline or project-specific CI was found. Root CAP-3D viewer and geography pipeline work are outside this queue.
