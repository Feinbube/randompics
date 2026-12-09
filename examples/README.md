# Example assets — photo `20250427-125441`

Everything here is one photo: a stone mammoth at Germendorf, the picture this round of work
was about. These are the exact files the renderer loads, so a reviewer can run the pipeline or
a viewer against them and reproduce every number in `REVIEW.md`.

## `20250427-125441/` — the renderer's inputs and outputs

| file | size | what it is |
|---|---|---|
| `scene.jpg` | 1888×1408 | left eye, the base image and the object texture |
| `scene-r.jpg` | 1888×1408 | right eye, cross-faded in only over `parallax ∈ [0.98, 1]` |
| `depth.jpg` | 944×704 | the mesh's depth: half resolution, dilated 9 px and blurred 1.5 (foreground bias), then the per-photo repair under the eye |
| `scene-bg.jpg` | 1888×1408 | LaMa plate: the scene with the objects inpainted away |
| `depth-bg.jpg` | 944×704 | the plate's own depth (no object steps) |
| `mask1..8.png` | 1440×1074 | one alpha matte per object, far to near, `matte: gpu` |
| `meta.json` | | `masks: 8`, `anchor`, `disparity_px: 36`, `mask_depths`, `plate: lama`, `depth_source: dav2` |

The ear is object **5**; the legs are **1** and **4**; the plinth/ground **4**; the water **8**.

Reproducing the defect without a browser: compute the vertex shift
`s = (depth/255 - anchor) * 0.03 * strength * parallax * W/2` (W = 1888, strength 2 is the UI
maximum) and look for `ds/dx < -1` — that is a fold, where the quad mesh reverses and drags
background into the subject. On this photo, cursor-left: **9 188 fold pixels frame-wide, 1 194
of them on the ear's upper rim.**

## `figures/` — the evidence, in the order it mattered

| figure | shows |
|---|---|
| `blue_map.jpg` | the ear with strongly blue pixels marked red: the original "sky through the stone", before any fix |
| `native_ear_crest.jpg` | the ear crest at 1:1, `p=0` (photo) vs `p=-1` vs `p=+1` — the defect only exists at the extremes |
| `native_ear_s2.jpg` | the same at strength 2.0, the page's default |
| `clamp_ab.jpg` | ear before / after the **global slope clamp** (fold 9 188 → 0, ear metric 1 179 → 460). This clamp was later **reverted**: it doubled the depth map's row-to-row difference and produced horizontal stripes in the depth view |
| `depth_cmp.jpg` | that regression: pre-clamp depth (left) vs clamped depth (right) |
| `depth_eye_grid.jpg` | the depth under the eye with scene coordinates — the horizontal banding DAV2 produces on a shadowed cheek |
| `repair2_ab.jpg` | the cheek before / after the **per-photo depth repair** (row shear 2.67 → 1.36 px) |
| `fix_abc.jpg` | the three viewer-side candidates (C shipped, A slope clamp, B rigid per-matte) side by side — they are indistinguishable, which is why all three were rejected |
| `depthview_crop.jpg` | the live depth-map view after the clamp was removed: smooth, no stripes |

## What is *not* here

No other photo from the library, and no personal photo beyond this statue. The sample images
under `web/test3d/` were removed from the snapshot for the same reason.
