# randompics.de 2.5D renderer — review notes

**Status 2026-12-11:** the renderer described in §1 is now **renderer 2** (`§7`), shipped to
https://www.randompics.de as `viewer.js?v=311cd603b2` — see `review/DEPLOYED-2026-12-11-renderer-v2.md`
and the independent sweep in `review/RENDERER-V2-REVIEW.md`. §1 was rewritten to describe what runs
today; §2–§6 are the investigation that led there and are kept as the record, with the v1 details they
refer to.

A single-photo investigation that turned into a set of renderer changes. The photo is
`20250427-125441` (a stone mammoth at Germendorf). The complaint was "sky shows through the
mammoth's ear when the cursor moves left". Everything below is measured, not judged by eye.

---

## 1. How the renderer works

### Asset pipeline (`pipeline/`)

```
source/Valencia/SV_<id>.jpg   SBS pair, 7680x2880 (3840x2880 per eye)
        │  render.py: split, rectify, resize to 1920 wide  (=> scene 1888x1408 after margin)
        ├─ scene.jpg            1888x1408   left eye
        ├─ scene-r.jpg                       right eye (cross-faded at the far end)
        ├─ depth.jpg             944x704    half-res, dilated 9 px + blur 1.5 (foreground bias)
        ├─ object_masks(depth)  ──►  mask-binary per object (GraphSegmentation on the depth)
        │        └─ learned alpha per object (desktop GPU, ViTMatte) ──► maskN.png 1440 wide
        ├─ scene-bg.jpg / depth-bg.jpg       LaMa plate: the scene with the objects removed
        └─ meta.json            masks N, anchor, disparity_px, mask_depths, matte/plate source
```

### Viewer (`web/viewer.js`) — renderer 2, the one that ships

Same displacement everywhere, still `amp = 0.03 * strength`, `strength` max 200 ⇒ `amp = 0.06`:

```
shift (clip units) = (depth - anchor) * amp * (parallax - eye),  capped by disparity_px
pos.x            = pos.x - shift          // sample = pixel at x + shift_px
```

What differs from the original rubber sheet (`render()`, still there as the fallback):

1. **Depth is snapped to the photo's colour edges once per load** (`bakeDepth2`): a joint bilateral
   filter, 9×9 taps over radius 18 px with colour tolerance 0.012, at scene resolution, into an R8
   texture. The blurry `depth.jpg` then has its step on the real silhouette instead of a 9 px ramp.
2. **Draw order** (`render2`), 3 draws instead of up to 17:

   1. **underlay** — `scene-bg.jpg` warped by `depth-bg.jpg` on a 240×180 grid (or the plain photo
      when the photo has no layers); no depth test, no culling, no stretch limit. Whatever the
      foreground gives up shows this.
   2. **foreground** — `scene.jpg` warped by the snapped depth on the 960×720 grid, with
      `DEPTH_TEST` (`z = 0.9 − 1.8·d`, nearer wins), `frontFace(CW)` + back-face culling, and a
      fragment discard wherever the texture is magnified more than `stretch` (2.6) × nominal —
      measured as the uv-Jacobian from `dFdx/dFdy`. Folded triangles vanish instead of painting
      black; rubber-band slivers drop out and the underlay shows through.
   3. **far end only** — `scene-r.jpg` over a cleared depth buffer, cross-faded in over
      `parallax ∈ [0.98, 1]`.

The object mattes are still baked into the plate (the `COMBINE_FRAG` coverage term), but they no
longer drive one pass each: the foreground is a single pass. If the v2 programs fail to compile the
viewer falls back to the v1 path automatically; `RPViewer.setRenderer(1)` forces it, and the depth-map
view always uses v1.

Consequence that mattered for the review: in v1 the object passes could not move differently from
the base, so a depth ramp dragged background with the subject (halo) and a fold painted black. v2
attacks both in the draw path, not in the assets — no photo had to be rebuilt for it.

---

## 2. Changes in this branch

| change | where | why | measured effect |
|---|---|---|---|
| enclosed-hole fill by border flood fill | `render.py::fill_enclosed_holes` | the old 31 px morphological closing structurally cannot see a 55 px concavity; the ear's shadow folds (5 760 px, depth 120 vs cut 33) stayed transparent and the plate's inpainted sky showed through | ear interior transparency → 0; the blue channel in the ear is gone |
| `edge = max(learned_alpha, binary_matte)` | `render.py` mask write | the learned alpha is used raw, so the model can go soft *inside* a subject: 2 958 px of ear sat at alpha 33 with sky behind it, plus a 3 762 px translucent strip across the legs | soft interior pixels per mask: 0.00 %, was up to 4 360 px |
| `mask_depths` in `meta.json` | `render.py` | the shader has no per-object depth today; needed for `?fix=B` | one float per matte |
| `?fix=A / B / N` QA switches | `viewer.js`, `app.js` | to A/B three candidate fixes on the live page without rebuilding assets | see §5 |
| `clamp_depth_slope()` | `render.py` | stop the mesh folding at a depth step | **reverted** — see §5 |
| `DEPTH_REPAIRS` + `repair_depth_bands()` | `render.py` | per-photo depth repair; the cheek under the eye alternated 58/36/61 levels and slid 2.7 px/row | eye row shear 2.67 → 1.36 px |
| cache-bust every per-photo asset | `app.js` | `scene.jpg`/`depth.jpg` were requested **without** `?v=`; a rebuild changed them and browsers kept the old file for an hour, which reads as "you didn't publish it" | 17 call sites now pass `photo.v` |
| `MATTE_REPAIRS` + `cover_matte_rim()` | `render.py` | rim outside every matte was overpainted by the plate pass (§3b) | ear sliver gone; 944 px added to one matte; depth untouched |

`pipeline/album_overrides.txt`, `private_albums.txt`, `non_sbs.txt`, `exclude.txt` and
`.hermes.md` are **excluded** from this snapshot: they are production/agent state, not code.

---

## 3. The defect, precisely

> **Superseded — see §3b.** The fold chain below is *not* what produces the visible sliver on
> this photo. It is kept for the measurements, which are correct as measurements, but the
> diagnosis was wrong, which is why every fold-reducing attempt in §5 failed to fix the ear.

The ear's upper rim is *thin stone in front of bright sky*. Measured on the shipped assets:

- 4 030 px of that rim are **not inside any object matte** — the depth model reads the shadowed
  rim as background (DAV2-Small 78.1 % coverage of the crest, DAV2-Large 78.8 %, SGBM separates
  stone 55.5 vs sky 54.1 — i.e. none of them resolve it).
- Because the rim is not in a matte, it is drawn only by the **base mesh**, warped with the
  background's depth.
- The warp's shift is `(d - anchor) * amp * parallax * W/2`. At strength 2 and W=1888 that is
  56.6 px per depth unit, so a 50-level step over 2 px stretches the texture ~3× and reverses it:
  the quad mesh **folds**, and a sliver of sky is dragged into the stone.
- Measured fold extent at cursor-left: **9 188 px frame-wide, 1 194 px on that ear** — matching
  exactly where the user sees the sliver.

So the chain is: depth misreads a shadowed rim → the rim has no matte → the base warp folds there
→ sky appears inside the stone.

---

## 3b. The defect, corrected (measured 2026-12-10)

**Cause: the plate pass paints sky over rim pixels that no matte covers.**

- The ear's upper rim is a shaded band ~15–25 px wide that lies *outside every matte* (the
  matte contour runs along its inner edge). Only the base mesh draws it.
- The plate pass paints the inpainted background over every matte footprint pixel. Only an
  object pass re-covers pixels, and only where a matte says so. A base-only pixel that lands in
  the plate footprint is therefore overpainted with sky: a sky-coloured bite out of the rim and a
  detached streak, at cursor-left, strength 2.
- It is not a fold. With the shipped `depth.jpg` the ear box (scene x 600–880, y 250–470) has
  **0** pixels with ds/dx < -1 at cursor-left (19 699 frame-wide). Cursor-right has 2 109 ear
  pixels with ds/dx > +1, but those folds are covered by the foreground and render clean.
- Isolation, rendered with the real viewer at 1:1: layered = sliver; base mesh only = smeared
  but no isolated bite; layered with the plate pass off (`?fix=N`) = rim whole.
- A real 3–4× stretch band exists just outside the rim (834 px >3×). Limiting it with a local,
  feathered blur (834 → 28 px >3×) changed nothing visible. Stretch is not the cause either.

**Fix:** `render.py::cover_matte_rim()` + `MATTE_REPAIRS` add the uncovered rim to the matte it
touches (region growing through non-sky pixels inside a per-photo box, overlapping the old matte
so the seam stays opaque). 944 px added to `mask5.png`; `depth.jpg` is byte-identical. Whole-frame
diff vs the previous render at strength 2: cursor-left 1 242 px, centre 97 px, cursor-right 0 px,
all inside the ear box. Never re-matte to do this: patch the deployed mask (see §4.3).

**Metric lesson.** The fold metric (ds/dx < -1) only detects overlap, so it reported 0 on a photo
that visibly failed. Before adding a depth-side metric to a defect, render with each pass
switched off (`?fix=N`, base only) and confirm which pass draws the artifact.

---

## 4. Recurring problems (the classes that keep coming back)

1. **Interior transparency in a learned matte.** ViTMatte goes soft in dark folds; the plate behind
   is an inpainted *guess*, so every alpha < 1 there paints invented colour (blue, when the
   background is sky). Rule: inside an object the alpha must be 1; the model only decides where the
   edge runs. Fixed here by `max(alpha, binary)`, but the *next* matte batch can reintroduce it —
   audit with `audit_holes.py` (enclosed transparent regions inside a matte).
2. **Depth steps at thin structures.** Bounded only by how much you let the mesh stretch. Any
   global clamp on the depth behaves badly: a per-row cumulative clamp re-bases rows and produced
   visible **horizontal stripes in the depth view** (row-to-row difference 0.74 → 1.49 levels).
3. **Provenance: the alpha store does not reproduce what was deployed.** Rebuilding a photo from
   `~/artifacts/randompics-mattes` changes its mattes far beyond the intended fix (mask1's
   boundary moved 10–15 px on this photo; 163824 went from 1 240 to 71 473 audit px). The batch
   predates the narrow-ramp commit. Consequence: **never re-matte a photo to repair one hole.**
4. **Cache-busting gaps.** Anything whose URL does not change is invisible in the browser for an
   hour. Fixed for scene/depth; any new asset needs the same treatment.
5. **Asset resolution vs raw.** Raw eye 3840×2880; deployed `scene.jpg` 1888×1408 (49 %), masks
   1440×1074 (37 %), depth 944×704 (25 %). A 4 px edge defect in the raw eye is ~2 px in the
   asset — at the limit of what the browser capture path can even show.
6. **Metrics vs perception.** A tight crop can look identical while the defect is real, and vision
   on a warp is unreliable run to run. Anchor every number to the **unwarped centre frame** as the
   noise floor and quote deltas (e.g. "sky where the photo has stone": 1 174 shipped → 460 after a
   fix, floor 449).

---

## 5. Tried and rejected (all measured)

| attempt | result |
|---|---|
| vertical slope clamp (to kill row-to-row shear) | 2.67 → 3.0 px shear, ear rim moved up to 11 px, ear metric 460 → 684 |
| median 3 / 5 / 7 / 9 on the depth | shear 2.67 → 2.0 px at best, same ear cost |
| global horizontal slope clamp | fold 9 188 → 0 and ear metric 460 — **but** row-to-row difference doubled and the depth view showed stripes ⇒ reverted |
| local depth repair of the ear rim (flat fill) | fold 1 004 → 529 px, but the box edges created new folds (369 px) and a step into the sky |
| local depth repair by nearest-object propagation | 1 004 → 964 px: no real gain |
| hard binary alpha instead of the learned one | sky sliver unchanged ⇒ not a matte problem |
| mesh 1920×1440 instead of 960×720 | unchanged |
| shader-side fold guard (limit the per-vertex shift step) | **broke the vertex shader** (2×2 tiled render); reverted, no data |
| local, feathered blur of the 3–4× stretch band at the rim | stretch >3×: 834 → 28 px; rendered sliver unchanged (it is not a depth problem, §3b) |

---

## 6. Where to look

- `pipeline/render.py` — `object_masks`, `fill_enclosed_holes`, `repair_depth_bands`,
  `DEPTH_REPAIRS`, `load_mattes`, the mask write loop.
- `web/viewer.js` — `render2()` (the draw order that ships, §7) and `render()` (the v1 fallback),
  `bakeDepth2()` (the depth snap), the vertex shaders (shift), `setRenderer` / `setTune` / `setFix`.
- `web/app.js` — `photoUrl(id, file, v)` and every call site (cache-busting).
- `tests/test_object_masks.py` — pins the hole fill (wide concavity filled, see-through gap open,
  open bay untouched).

The per-object-depth question this section used to leave open is now answered by §7: v2 does not give
objects their own motion either — it makes folded and over-stretched geometry *disappear* and lets the
plate show, which is what removed the tusk cuts. A rigid-object renderer would still need its own
depth per object (`?fix=B` is the hook).

## 7. Renderer 2 (2026-12-10) — default

`web/viewer.js` now has a second draw path (`render2`, `state.renderer = 2`, default). v1 remains as the fallback
(used automatically if the v2 programs fail to compile; `RPViewer.setRenderer(1)` forces it).

* **Depth edge snap** (`bakeDepth2`): a joint bilateral filter (radius `tune.rad` = 18 px, colour tolerance
  `tune.sc` = 0.012, 9×9 taps) pulls the blurry `depth.jpg` onto the photo's colour edges once per load, at scene
  resolution, into an R8 texture. This removes the halo (background leaves travelling with the object).
* **Depth test instead of painter's order**: the foreground is drawn with `DEPTH_TEST`; the grid is drawn with
  `frontFace(CW)` and back-face culling, so triangles that fold over (the black cuts in tusks/legs) vanish instead of
  painting black.
* **Stretch kill**: the fragment shader computes the texel density ρ from `dFdx/dFdy(uv)` and `discard`s fragments
  stretched more than `tune.stretch` (2.6) × nominal, so the plate underneath (or the real right eye) shows through.
* Plate/right-eye handling is unchanged (plate underlay, right-eye pass after a depth clear, cross-fade over
  parallax [0.98, 1]). No pipeline or asset changes — works for every existing and future photo.

Verification: `review/lab.html` + `review/ab_all.sh` render every example with v1 | v2 side by side (see headers).
Results at strength 2: tusk cuts (134006) gone at p = ±0.9/−1; trunk wobble/streaks (152457, 152507) gone; grey ghost
(152626) reduced; no regressions seen on the other photos. Still imperfect: the wire-fence photos (150053/150057) wave
in both renderers (depth cannot represent the mesh); the dark patch on 133127 is untouched (matte/depth, not renderer).
Tunables: `RPViewer.setTune({ stretch, rad, sc })`; the lab accepts them as URL parameters.

### Shipped 2026-12-11, and what the independent sweep changed

Merged as `main` and deployed by GAIA (`viewer.js?v=311cd603b2`); the full numbers are in
`review/RENDERER-V2-REVIEW.md`. Three corrections to the paragraph above:

* **The wire-fence photos no longer exist** — `150053` and `150057` were deleted from the library at
  the operator's request; they survive only in `examples/` as reproducers. That known problem is moot
  on the site.
* **"Grey ghost on 152626 reduced" is not true on the live assets** — the frame-edge cut is unchanged
  by v2: the discard reveals the underlay, but at the frame edge that content is the same inpainted
  column. Not fixed, still open.
* **The halo fix is real but thin** — a 1–3 px sliver, below what band metrics resolve (41 px band
  motion 54.95 v2 vs 54.98 v1; 4–10 px ring edge density 0.84 vs 0.82). The visible gain is the
  ghost edge on the v1 hard-left frame that v2 does not draw.

Deploy facts: `stretch` 2.6 discards 1.37 % of the frame on 134006 at the hard-left extreme
(4 → 0.46 %, 2 → 2.14 %, 1.5 → 3.27 %), so 2.6 is the right default. The bake is 1888×1408 × 81 ≈
215 M texture fetches once per photo load while the mesh is only 960×720 — baking at grid resolution
would cut that 3.8× with nothing the mesh can show; unmeasured on a phone so far.
