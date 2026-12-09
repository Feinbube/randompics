# Operator feedback on the live site (verbatim)

Frank reviewed https://www.randompics.de on 2026-12-10/11, cursor hard left and hard right,
strength at the slider's maximum. His words are quoted exactly; the numbers are `qa.py` on the
**original** assets in this directory (pre-repair depth), so each defect is reproducible.

## Reviewed as broken

| photo | his words | numbers (`qa.py`) | class |
|---|---|---|---|
| `20250427-134006` | "black cuts in the tusks (cursor left and right). more cuts on back and leg" | folds 8 413, bare 7 316 | folds on thin, un-matted structure |
| `20250427-134006` | "halo around head, back, and tusks due to a blurry depth mask creating a halo (background leaves move with mammoth)" | band movement 59.1 vs frame 37.4; edge-min 0.64, 4 of 8 mattes weak | silhouette stretch + weak matte boundaries |
| `20260611-152626` | "grey cuts on the right" | folds 16 624, bare 14 726, holes 70 | folds |
| `20260611-152507` | "the two trees get thicker and thinner" | folds 26 767, bare 26 767, edge-min 0.98 (1/1 weak) | silhouette stretch — a vertical edge changing width with parallax |
| `20260611-152612` | "depth map is super blurry. some problems on the leave on the left" | folds 22 275, bare 22 086 | depth resolution (944×704 shown at 1888×1408, dilate 9 px + σ1.5) |
| `20260611-152457` | "depth map is super blurry. the two trees get thicker and thinner" | folds 31 507, bare 31 456, edge-min 0.86 | depth resolution + silhouette stretch |
| `20261101-142955` | "one small cut on the middle" | folds 23 223, bare 20 441 | folds (local) |
| `20240907-133127` | "dark patch on shoulder and neck. not that bad" | holes 2 995 (mask2) | enclosed matte hole — deprioritised by him |

## Reviewed as fine

`20260611-152520`, `20240907-161439`, `20261101-142954` — "ok". `20250427-125441` (the mammoth):
"still has a couple of small problems. but it is servicable."

## Deleted at his request

`20250427-150057` and `20250427-150053` — "just delete these images" (they were the two worst fold
counts in the library, 46 697 / 41 323 clustered). Removed from the library on 2026-12-11; copies of
their assets and originals are archived on the server at `~/artifacts/randompics-removed-20261211/`
and are **not** in this repo.

## What was already tried on these classes (so it is not repeated)

- depth repair (spread the step, accept only if the fold count drops): 47–96 % fewer clustered folds
  on 232 photos, deployed; `150057`/`150053`/`152612`/`152457` plateaued, which is why 45 photos were
  left untouched
- global depth clamp: stripes — forbidden
- higher-resolution depth (2× from the stored DAV2 maps): depth view much sharper, but folds ×8
  (53 269 vs 6 646 on `152612`), and with a stronger repair 5 543 — the dark-smear balance did not
  improve
- the halo on `134006`: six experiments, four hypotheses falsified (hard alpha, matte erosion,
  dropping weak mattes, sharper depth) — numbers in `pipeline/snap_mattes.py`
- static A/B pixel comparison: needs the parallax settled (0.4 fps on a software rasteriser →
  15 % of pixels differ at 2.6 s, 0.0005 % at 20 s)
