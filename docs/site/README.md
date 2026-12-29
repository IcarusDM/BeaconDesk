# Website feed

The public Icarus website (`IcarusDM/WebSite`) reads this repository's default
branch and shows what [icarus.yml](icarus.yml) lists. A change appears on the
site a few minutes after it reaches `main`.

- `title`, `tagline`, `status`, `order`, `highlights`: the project card.
- `pages`: up to twenty Markdown files from this repository, as `title` and
  `file`. A missing file is skipped.
- `hidden: true` removes BeaconDesk from the site.

Everything listed is public. Never list or copy real readings, locations, device
labels, map tiles, logs or keys into these pages. When a feature changes, update
[overview.md](overview.md) in the same commit.
