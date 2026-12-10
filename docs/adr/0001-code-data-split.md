# ADR 001 — Code and data are separated; deploys pull from `main`

- **Status:** accepted, implemented 2026-12-11
- **Deciders:** operator (Frank), GAIA

## Context

The production clone at `/home/hermes/projects/randompics` was both the source of truth for code
and the working directory for the site: rendered galleries (`build/`, `build-private/`, 3.4 GB),
the SBS originals and four production lists (`album_overrides.txt`, `exclude.txt`, `non_sbs.txt`,
`private_albums.txt`) all lived inside it. The lists were **tracked by Git** while being edited on
the server, so:

- `git status` was permanently dirty and could not be read;
- `git pull`/`git reset` would have silently destroyed production data;
- every deploy needed a manual copy of each changed file (`viewer.js` on 2026-12-11 was copied by
  hand for exactly this reason);
- `git clean -xdf` would have deleted every rendered photo.

The debt compounds: each hand copy is an unreviewed divergence between what Git says and what runs.

## Decision

1. **`pipeline/paths.py` is the only place that knows where data lives.** `RP_ROOT` (default
   `/srv/randompics`) resolves `BUILD`, `BUILD_PRIVATE`, `SOURCE` and `STATE`; while a path has not
   been migrated yet, the module falls back to the old in-repo location, so the code is safe before
   and after the move. Every module that hardcoded `REPO / "build"`, `REPO / "build-private"`,
   `REPO / "source"` or `pipeline/*.txt` now goes through it.
2. **The four lists are production state, not code.** They live in `RP_ROOT`, are untracked and
   gitignored; `*.example` files in `pipeline/` document the format. All readers already treat a
   missing file as empty, so a fresh clone works.
3. **The clone never holds production data and is never edited by hand.** Deploy with
   `./deploy.sh`: it refuses a dirty tree or a non-`main` branch, fast-forwards `main`, runs the
   unit tests, deploys, and writes `/var/www/randompics.de/deployed.json` with the commit, time,
   photo and album counts. Rollback is `git checkout <sha> && ./deploy.sh --no-pull`.
4. **One venv.** `/srv/randompics/.venv` from `requirements.txt` runs the pipeline, the admin app
   and the test suite (Jinja2 was missing, which is why three admin test modules could not import).

## Consequences

- `git status` is clean in the production clone; it is 124 MB instead of 3.4 GB.
- "What is live?" is `curl https://www.randompics.de/deployed.json`.
- Deleting or re-cloning the production tree is now safe; the data is elsewhere.
- The admin app and any build script must respect `RP_ROOT` — the fallback keeps old invocations
  working but new code must use `paths.py`.
- Remaining operational gap (not addressed here): the admin Flask app has no service unit, so it
  does not come back after a reboot. It was started by hand before this change and still is.

## Alternatives rejected

- **Keep the layout, move only the lists** (less work): leaves 3.4 GB of generated data inside the
  clone, so `git clean -xdf` and slow `git status` remain hazards.
- **Status quo plus discipline:** this is how the debt was created.
- **Containerised deploy:** more reproducible still, but a second runtime to maintain for a single
  static site and one Flask app.
