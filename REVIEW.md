# randompics.de 2.5D renderer — review notes (2026-12-10)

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

### Viewer (`web/viewer.js`)

Everything is one GL program drawn several times with the same vertex shader:

```
shift (clip units) = (depth - anchor) * amp * (parallax - eye),  amp = 0.03 * strength
pos.x            = pos.x - shift          // sample = pixel at x + shift_px
```

Draw order (`draw()`), per frame:

1. **base** — `scene.jpg` warped per pixel by `depth.jpg`.
2. **plate, once per matte** — `scene-bg.jpg` warped by `depth-bg.jpg`, alpha =
   `matte * smoothstep(0.6, 1, matte)`, accumulated as `1 - Π(1-a)`. This fills the strip an
   object uncovers when it moves.
3. **objects, far to near** — `scene.jpg` again, alpha = `matte`. Every object pass samples the
   same photo and depth, so the passes collapse to one coverage term
   `1 - Π(1-matte_i)`.
4. far end only: `scene-r.jpg` cross-faded in over `parallax ∈ [0.98, 1]`.

Consequence that matters for review: **the object passes cannot move differently from the base**
unless the shader is given a different depth for them (see `?fix=B` below). Layering only decides
*where the plate replaces the base*.

Strength is the UI slider, `max=200` ⇒ `amp = 0.06`; the default page state is the maximum.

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

`pipeline/album_overrides.txt`, `private_albums.txt`, `non_sbs.txt`, `exclude.txt` and
`.hermes.md` are **excluded** from this snapshot: they are production/agent state, not code.

---

## 3. The defect, precisely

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

---

## 6. Where to look

- `pipeline/render.py` — `object_masks`, `fill_enclosed_holes`, `repair_depth_bands`,
  `DEPTH_REPAIRS`, `load_mattes`, the mask write loop.
- `web/viewer.js` — `draw()` (draw order), the vertex shader (shift), `setFix` QA switch.
- `web/app.js` — `photoUrl(id, file, v)` and every call site (cache-busting).
- `tests/test_object_masks.py` — pins the hole fill (wide concavity filled, see-through gap open,
  open bay untouched).

Open question worth a second opinion: the base warp and the object passes share the same depth, so
per-object mattes cannot give an object its own motion. If a subject needs to move rigidly, the
object pass needs its own depth (the `?fix=B` path uses `mask_depths` as a uniform — it exists, it
was measured as a no-op for this defect, but it is the hook for a proper rigid-object renderer).
