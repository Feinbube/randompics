# randompics.de

Source for [randompics.de](https://www.randompics.de/) — a small stereoscopic photo book.
The public page shows depth-mapped SBS (side-by-side) photos: the large view is a 2.5D
WebGL mesh, while gallery thumbnails and album covers use the same depth mesh in a small
hover preview driven by pointer movement. Static covers use the left eye.

This repository is a **code snapshot**. It contains no private photo collections, no
original Valencia source frames, no admin credentials and no share tokens. The twelve
photo folders and the figures under [`examples/`](examples/) are public photos, included so
the rendering pipeline can be inspected and its known defects reproduced without the private
archive — see [`examples/feedback.md`](examples/feedback.md) for what each one demonstrates.

## Layout

- `pipeline/` — build, render, depth, score, publish, share and deploy scripts.
- `admin/` — Flask admin UI (login, one-click visibility, cover picker, bulk album move,
  depth worklist and album tools).
- `web/` — static gallery, shared 2.5D mesh viewer (`viewer.js`) and the small hover previews.
- `tests/` — unit tests for stereo policy, visibility, cover/move routes and grouping.
- `web/covers.json` — public album-to-cover-photo mapping, generated on build/deploy.
- `examples/` — twelve public Valencia photos with their scenes, depths, mattes, plates and
  `meta.json`, plus the figures used in the review notes.

## Where the data lives

The clone holds **code only**. Everything generated or operator-entered lives under `RP_ROOT`
(default `/srv/randompics`), resolved in one place by [`pipeline/paths.py`](pipeline/paths.py):

- `RP_ROOT/build`, `RP_ROOT/build-private` — the rendered galleries (about 3.4 GB)
- `RP_ROOT/source/Valencia` — the SBS originals
- `RP_ROOT/{album_overrides,exclude,non_sbs,private_albums}.txt` — the production lists; the
  `*.example` files in `pipeline/` document their format
- `RP_ROOT/admin.json`, `shares/`, `covers.json` … — admin state written by the app

That split is deliberate: the four lists used to be *tracked* files that were edited on the server,
so the production clone could never be pulled or reset without clobbering real data. With the split,
`git status` is clean, a re-clone is safe, and `git clean -xdf` cannot touch the photos.

## Deploying

```bash
./deploy.sh                # pull main, run the unit tests, deploy, record the commit
./deploy.sh --no-pull      # deploy exactly what is checked out (rollback: git checkout <sha>)
```

The script refuses a dirty tree or a non-`main` branch, fails on a red test run, and writes
`/var/www/randompics.de/deployed.json` with the commit, timestamp, photo and album counts — so
"what is live?" is one `curl`, not a memory question.

## How a photo is rendered

1. `pipeline/build.py` scans an SBS source frame (positive camera signature, not aspect
   ratio alone), splits the eyes, rectifies the pair and renders a left-eye scene.
2. `pipeline/render.py` writes `scene.jpg` (1888×1408), `scene-r.jpg` (the right eye), the
   full `sbs.jpg`, a small `thumb_sbs.jpg`, and `depth.jpg` — Depth Anything V2, or SGBM
   locally as a fallback, then dilated 9 px and blurred so it leans towards the foreground.
3. Per object: a binary matte from the depth map, a learned alpha (ViTMatte) written as
   `maskN.png`, and a LaMa plate (`scene-bg.jpg` / `depth-bg.jpg`) with the objects removed
   and inpainted, so there is something to show behind them when they move.
4. `pipeline/qa.py` gates the result (interior holes, clustered folds, matte-edge strength);
   `repair_depth.py` and `repair_mattes.py` are the targeted repairs it drives.
5. `pipeline/deploy.py` publishes only the allowed rows, stamps every asset URL with a
   content hash and deletes stale public photos.

### How the viewer draws it

`web/viewer.js` is a single-pass 2.5D mesh: every vertex is displaced horizontally by its
depth, so the photo behaves like a rubber sheet. Two draw paths exist:

- **renderer 2 (default)** — the plate as an underlay, then the photo warped by a depth map
  snapped to the photo's colour edges at load, with a depth test and back-face culling (folded
  triangles vanish instead of painting black) and a discard for texture stretched more than
  2.6× (the plate shows through instead), then the real right eye cross-faded in at the far
  end. Three draws per frame.
- **renderer 1 (fallback)** — the original layered path, used automatically if the v2 programs
  fail to compile and for the depth-map view.

`REVIEW.md` documents both in detail, the defect classes that keep coming back, and every
approach that was measured and rejected.

## Quality score

`pipeline/score.py` writes a deterministic 0–5 score per photo to `scores.json`. It is a
technical triage signal, **not** an artistic judgement:

- **Sharpness (50%)** — variance of the Laplacian on the 960×720 scene, then a
  percentile rank *within the photo’s album*. High means sharp relative to its album,
  not an absolute sharpness threshold.
- **Exposure (15%)** — `5 × max(0, 1 − clipped_fraction / 0.08)`, where clipped pixels
  are below 6 or above 249. High means almost no blown highlights or crushed blacks.
- **Depth (20%)** — standard deviation of the depth map, percentile-ranked within the
  album. High means a strong near/far separation; a missing depth map scores 0.
- **Duplicate separation (15%)** — nearest-thumbnail normalised cross-correlation:
  5 if similarity < 0.90, 3 if 0.90–<0.95, 1 if ≥ 0.95. High means “not a near-duplicate”.

Composite = `0.50 × sharp + 0.15 × exposure + 0.20 × depth + 0.15 × duplicate`.

A very high score means technically clean, sharp, deep and distinct within its album.
A very low score means at least one of those failed — commonly blur, clipping, a flat or
missing depth map, or a near-duplicate. Because sharpness and depth are album-relative,
a uniformly soft album can still produce high scores; use the score to sort a worklist,
not to reject a photo on its own.

## Notes

- `web/albums.json` contains only the public album labels; the live deployment holds the
  full private data outside Git.
- Admin credentials, the admin cover pins (`/srv/randompics/covers.json`), `shares.json`,
  `scores.json` and `source/` are intentionally excluded; `web/covers.json` is only the
  public mapping.
- The favicon is `web/favicon.svg`; the small 2.5D previews use the same `RPViewer` mesh as
  the large view and only run while the pointer is over a tile/card.
