# Renderer 2 — independent review (GAIA, 2026-12-11)

Review of PR #1 (`renderer-v2`, commit `99b0693`) by the server-side session, on the real photos
in `build/photos/` (the deployed, repaired assets), not on `examples/`.

## Verdict

**Merge to main: yes.** **Deploy to the live site: not yet** — one phone check and one human look at
the A/B sheets are still missing, and those are the only two things I could not do from this box.

## 1. Code review (5 files, +347/−2; `web/viewer.js` +260)

* v2 is reachable only through `state.renderer === 2` and falls back to v1 whenever `state.prog2` or
  `state.textures.depth2` is missing; `setRenderer(1)` forces v1, and the depth-map view stays on v1.
* **WebGL1 derivative item is moot.** The viewer has always created its context with
  `getContext("webgl2")` and returns `false` without it, so there is no WebGL1 path to protect: a
  browser without WebGL2 gets no viewer at all (unchanged by this PR). Every browser that runs the
  current viewer has `dFdx` built in.
* Failure handling is correct: `createProgram` throws on link failure, the caller catches, `prog2`
  stays null, render falls through to v1. The bake checks `FRAMEBUFFER_COMPLETE`, restores the
  viewport and the program, deletes the texture on error and on eviction.
* No rejected workaround came back. Grep over the v2 diff for clamp/median/erode/dilate/slope/
  sharpen/resize hits only v1's existing `u_cap` disparity clamp.

Nits (not blockers):

* `tune.refine` is set and never read.
* `setTune` rebakes the depth even when only `stretch` changed — a full 215 M-sample bake in the lab.
* The bake runs at scene resolution (1888×1408) while the mesh is 960×720. Sampling only happens at
  vertices, so a bake at grid resolution cuts the one-off cost 3.8× with nothing the mesh can show.
  Worth doing before phones, not worth blocking the merge.

## 2. Sweep: 10 live photos × 3 cursor positions × 2 renderers

960×640, strength 2, sway off, 18 s settle, headless Chrome. Captures in
`~/artifacts/rp-v2/`, sheets in `~/artifacts/rp-v2/sheets/`.

| photo | pixels changed >8 (left / right) | flat-black areas v1→v2 | background motion | console |
|---|---|---|---|---|
| 20250427-134006 | 7.75 % / 1.69 % | 70.1k → 70.3k | unchanged | none |
| 20250427-125441 | 5.72 % / 1.35 % | 47.8k → 47.9k | unchanged | none |
| 20260611-152457 | 14.98 % / 3.09 % | 64.4k → 64.4k | unchanged | none |
| 20260611-152507 | 14.23 % / 3.08 % | 61.8k → 61.8k | unchanged | none |
| 20260611-152626 | 15.93 % / 4.04 % | 47.3k → 47.5k | unchanged | none |
| 20260611-152612 | 6.08 % / 1.29 % | 43.6k → 43.7k | unchanged | none |
| 20261101-142955 | 8.48 % / 1.29 % | 43.9k → 43.9k | unchanged | none |
| 20240907-133127 | 3.31 % / 0.54 % | 45.7k → 45.7k | unchanged | none |
| 20261101-121758 | 2.56 % / 0.31 % | 39.4k → 39.4k | unchanged | none |
| 20261101-164119 | 1.12 % / 0.10 % | 44.1k → 44.1k | unchanged | none |

No new flat-black area anywhere (that is the "black cuts" class: v2 removes the tears it creates
instead of adding new ones), no increase in background motion, no console error in 60 runs.
Frame rate is 60.0–60.4 fps for both renderers at this size, i.e. vsync-capped — no performance
signal on this GPU either way.

## 3. The claims, checked

* **Tusk cuts (134006):** real. The v1 left frame has bright-to-dark transitions at the tusk that v2
  does not (183 px), and 6.83 % of the object pixels differ between the two at the left extreme,
  where v1 painted folded triangles and v2 does not.
* **Halo:** not measurable with my metrics. The 41 px band around the mattes moves by 54.95 (v2) vs
  54.98 (v1), and the thin 4–10 px ring has the same edge density (0.84 vs 0.82). The A/B crops do
  show a ghost edge on the v1 left frame that is absent in v2, so the fix is real but *thin*: a
  sliver 1–3 px wide, below what these aggregates resolve. The visual judgement is the operator's.
* **"Grey cuts on the right" (152626):** **not fixed.** The frame-edge smear survives v2 — the
  discard reveals the plate/underlay, but at the frame edge that content is the same inpainted
  column, so the smear is unchanged. This is the class diagnosed earlier: the warp samples outside
  the photo and the sampler clamps.
* **Wire-fence photos (150053/150057):** moot on the live site — both were deleted from the library
  at the operator's request. They exist only in `examples/` as reproducers.
* **133127 dark patch:** asset-side, unchanged by v2, as the PR says.

## 4. Deploy path (item 3 of the handover)

Verified: `pipeline/deploy.py` has `DOCROOT = /var/www/randompics.de`, which is the vhost root, and
`stamp_assets()` rewrites every `src="…js|css"` in the deployed `index.html` from a content hash of
the file it just synced. A new `viewer.js` therefore gets a new `?v=` automatically (live today:
`viewer.js?v=e5d72a25f1`); no manual bump, and no stale-cache window beyond the 1 h `max-age` of
the old file.

## 5. stretch (item 4)

Killed (plate-revealed) area at the left extreme on 134006, one page load, settled frames:

| stretch | 4 | 2.6 (default) | 2 | 1.5 |
|---|---|---|---|---|
| frame discarded | 0.46 % | 1.37 % | 2.14 % | 3.27 % |

Keep 2.6. 1.5 already washes 3.3 % of the frame, and 4 starts letting slivers back, which matches
the PR's own note.

## 6. Not verified, and why

* **Phones / weak GPUs (item 1):** no Android or iOS device on this box. The bake is 1888×1408×81 ≈
  215 M texture fetches once per photo load; that is the number to watch, and the 3.8× reduction in
  §1 is the cheap mitigation.
* **Safari/iOS (item 2):** can only be reasoned about (WebGL2-only, v1 fallback), not run.
* **Real-device feel (item 4):** needs a phone in someone's hand.

## 7. State when this was written

Live site: `main` at `da7e823` (renderer 1), 357 photos, 10 albums. This review merges `99b0693`
into `main`; the live docroot is **not** touched by the merge.
