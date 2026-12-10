# Deployment record — 2026-12-11 (renderer 2)

`main` at `6ed8325` (PR #1 `renderer-v2`, reviewed in `review/RENDERER-V2-REVIEW.md`) was shipped to
https://www.randompics.de by the operator (GAIA), on the operator's explicit go-ahead.

## Result

- `pipeline/deploy.py`: **OK: 357/357 photos in 10 albums live** (357 = the 359 of the previous
  record minus `20250427-150057` and `20250427-150053`, deleted at the operator's request)
- `index.html` re-stamped from content: **`viewer.js?v=311cd603b2`** (was `e5d72a25f1`)
- served `viewer.js` sha1 `311cd603b25b…` — byte-identical to `main` and to the pre-ship copy of the
  reviewed branch
- **live renderer is v2**: `render2`/`setRenderer` present in the served file; a live capture at
  960×640, strength 2, hard-left cursor is pixel-identical to the staged v2 (`0.00 %` of pixels
  differ by >8) and differs from v1 by `7.8 %`
- `albums.json` 10 public albums, `photos/manifest.json` rows unchanged (no asset was rebuilt)

## Rollback

Pre-ship copies: `~/artifacts/rp-ship-v2-20261210T070340Z/` — `viewer.js` (v1, sha1 `e5d72a25f1…`),
`viewer.js.live`, `index.html.live`. Rollback = copy those two files back into
`/var/www/randompics.de/` (the stamp in `index.html.live` already points at the v1 hash) — no
pipeline run needed, nothing else changed in this deployment.

## Not verified at ship time

- **No phone, no headset.** Phone/weak-GPU performance of the v2 depth bake (1888×1408 × 81 taps ≈
  215 M fetches once per photo load) is unmeasured; the reviewed mitigation (bake at the mesh's
  960×720) is not implemented.
- Safari/iOS behaviour is reasoned about, not run: the viewer needs WebGL2 and falls back to v1 if the
  v2 programs fail to compile.
- The `152626` frame-edge "grey cuts on the right" is **not** fixed by v2 (recorded in the review).

## Carried over from 2026-12-10

The mammoth's `mask5.png` and `depth.jpg` remain patched outside Git (sha256 in the previous record);
`tests/test_asset_stamp.py::test_stamp_moves_when_a_matte_or_the_right_eye_changes` still fails for
its mtime construction, not the product.

`web/test3d/` was **removed** on 2026-12-11 (`6f26aa0`, deployed): the three Xreal test pages and
their 15 MB of test JPEGs are gone from the repo, the build tree and the docroot (`/test3d/` → 404).
`web/designs/` is still published.
