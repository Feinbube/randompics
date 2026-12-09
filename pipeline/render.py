#!/usr/bin/env python3
"""Render one SBS stereo photo into web assets.

Adapted from the sbs3d prototype (that repo keeps its single-photo pipeline).
Outputs per photo: scene.jpg (left eye), sbs.jpg (pair for glasses),
sbs-raw.jpg (unwarped original pair, 4:3), thumb.jpg, thumb_sbs.jpg
(small pair for the gallery wiggle), depth.jpg, meta.json.

The 2.5D view is layered per object: the depth map is segmented into
surfaces at depth discontinuities, each surface that is fully inside the frame
becomes one alpha matte (mask1..maskN, variable N), and an inpainted background
plate (scene-bg.jpg + depth-bg.jpg) fills the footprint of all of them plus a
25 px margin. The viewer draws the plate once per matte, then the mattes far to
near, so a silhouette never needs a dilated near mask (that dilation was the
halo/cut trade-off of the single-layer renderer) and no constant depth cut
slices through a single object.
"""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import os

import numpy as np

MARGIN = 16
# Xreal Beam Pro side-by-side frame: two 4:3 eyes, 7680x2880. This is a
# positive signature; aspect ratio alone also matches ordinary panoramas.
SBS_SIZES = frozenset({(7680, 2880)})

# --- object segmentation ---------------------------------------------------
# GraphSegmentation over the depth map splits at strong depth steps; smooth
# ramps (a shark's flank, a statue's chest) still get contour slices, so
# adjacent regions are merged while the boundary between them has no real
# step (median/p90 of the per-pixel depth difference across it). A merge may
# not swallow a region larger than MERGE_MAX_AREA of the frame: that is how a
# subject standing on the ground would otherwise become part of the scenery.
SEG_SIGMA = 0.5
SEG_K = 60.0
SEG_MIN_SIZE = 600
MERGE_MEAN_TOL = 10.0        # depth levels: same surface
MERGE_STEP_MEDIAN = 1.0      # levels across a smooth (ramp) boundary
MERGE_STEP_P90 = 2.0
MERGE_MAX_AREA = 0.02        # fraction of the frame a merge may reach
# Objects: an enclosed region that is nearer than the border ring; the largest
# MAX_OBJECTS are kept, the smallest merge into their nearest larger neighbour
# (or are dropped when they are specks).
OBJECT_MIN_AREA = 0.006      # 0.6 % of the frame: smaller depth regions are
                              # usually floor/wall patches, not objects; a stray
                              # patch that moves splits a subject's silhouette
OBJECT_DROP_AREA = 0.0005    # 0.05 %: below this a region is a speck
OBJECT_DEPTH_MARGIN = 12.0   # depth levels above the border-ring median
MAX_OBJECTS = 8
# Hysteresis: a thin appendage (shark tail, strap, tusk tip) reads below the
# object's own depth where it is thin. Grow the matte through connected pixels
# at 0.55 of the object cut, but cap the added area at half the object so a
# subject standing on the ground cannot grow into the whole scene.
HYSTERESIS = 0.55
GROW_BUDGET = 0.5
SPECK_AREA = 0.0005          # drop matte specks below 0.05 % of the frame
HOLE_MAX = 8000              # px: enclosed matte holes up to this size get filled
PLATE_DILATE = 25            # px the plate mask grows past the object mattes
MASK_MAX_WIDTH = 1440
MAX_STRENGTH = 2.0           # the viewer slider maximum (index.html max=200)
MAX_STRETCH = 1.5            # px of texture per px of screen at MAX_STRENGTH        # deployed alpha width; the scene is 1888


class NotStereo(ValueError):
    """The source is an ordinary photo, not a side-by-side stereo frame."""


def is_sbs_size(width: int, height: int) -> bool:
    return (width, height) in SBS_SIZES


def has_camera_exif(path: Path) -> bool:
    """A Beam Pro SBS frame carries no Make/Model; ordinary camera JPEGs do."""
    try:
        from PIL import Image

        with Image.open(path) as image:
            exif = image.getexif()
            return bool(exif.get(271) or exif.get(272))
    except (OSError, ValueError):
        return False


def split_sbs(img: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    h, w = img.shape[:2]
    if not is_sbs_size(w, h):
        raise NotStereo(f"not a supported SBS frame: {w}x{h}")
    half = w // 2
    return img[:, :half].copy(), img[:, half : 2 * half].copy()


def resize_eye(img: np.ndarray, width: int) -> np.ndarray:
    h, w = img.shape[:2]
    return cv2.resize(img, (width, int(round(h * width / w))), interpolation=cv2.INTER_AREA)


def _orb_matches(left: np.ndarray, right: np.ndarray) -> tuple[np.ndarray, np.ndarray] | None:
    gl = cv2.cvtColor(left, cv2.COLOR_BGR2GRAY)
    gr = cv2.cvtColor(right, cv2.COLOR_BGR2GRAY)
    orb = cv2.ORB_create(6000)
    kl, dl = orb.detectAndCompute(gl, None)
    kr, dr = orb.detectAndCompute(gr, None)
    if dl is None or dr is None or len(dl) < 20 or len(dr) < 20:
        return None
    matcher = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
    good = sorted(matcher.match(dl, dr), key=lambda m: m.distance)[:1500]
    pl = np.asarray([kl[m.queryIdx].pt for m in good], dtype=np.float32)
    pr = np.asarray([kr[m.trainIdx].pt for m in good], dtype=np.float32)
    return pl, pr


def rectify_pair(left: np.ndarray, right: np.ndarray):
    """Warp the right eye onto the left so scanlines match; None when hopeless."""
    matches = _orb_matches(left, right)
    if matches is None:
        return right, None
    pl, pr = matches
    H, mask = cv2.findHomography(pr, pl, cv2.RANSAC, 3.0)
    if H is None or mask is None or mask.sum() < 40:
        return right, None
    warped = cv2.warpPerspective(right, H, (left.shape[1], left.shape[0]), flags=cv2.INTER_LINEAR)
    return warped, H


def disparity_range(left: np.ndarray, right: np.ndarray) -> tuple[int, int]:
    matches = _orb_matches(left, right)
    if matches is None:
        return -32, 128
    pl, pr = matches
    dx = pl[:, 0] - pr[:, 0]
    dy = np.abs(pl[:, 1] - pr[:, 1])
    # Repetitive textures (the aquarium tank, fish silhouettes) produce false
    # matches far off the epipolar line; one bad pair opened a -1342..256 range
    # and every SGBM pixel collapsed onto the lower bound. Only near-horizontal
    # matches may vote, and the span stays in a plausible stereo range.
    dx = dx[dy < 6]
    if dx.size < 50:
        return -32, 128
    lo = float(np.percentile(dx, 0.5)) - 8.0
    hi = float(np.percentile(dx, 99.5)) + 8.0
    lo_i = int(np.floor(max(-16.0, min(lo, 0.0))))
    span = int(np.ceil((min(hi, 256.0) - lo_i) / 16.0) * 16)
    return lo_i, max(32, min(span, 256))


def _sgbm(min_disparity: int, span: int) -> cv2.StereoSGBM:
    return cv2.StereoSGBM_create(
        minDisparity=min_disparity,
        numDisparities=span,
        blockSize=7,
        P1=8 * 3 * 49,
        P2=32 * 3 * 49,
        disp12MaxDiff=1,
        uniquenessRatio=10,
        speckleWindowSize=60,
        speckleRange=2,
        preFilterCap=31,
        mode=cv2.STEREO_SGBM_MODE_SGBM_3WAY,
    )


def near_disparity(left: np.ndarray, right: np.ndarray) -> float:
    """Near end of the real stereo disparity in pixels.

    ORB matches only cover a sparse set of features and under-read a large, flat
    foreground (the UnitedXR pillar gave 8 px against a true ~17 px); the dense
    SGBM map at its 99.5th percentile tracks the closest surface. The viewer uses
    this as the hard limit for how far the virtual camera may travel: any view
    beyond it would be invented, not warped.
    """
    lo, span = disparity_range(left, right)
    disp = _sgbm(lo, span).compute(
        cv2.cvtColor(left, cv2.COLOR_BGR2GRAY), cv2.cvtColor(right, cv2.COLOR_BGR2GRAY)
    ).astype(np.float32) / 16.0
    valid = disp[disp > lo + 0.5]
    if valid.size < 0.05 * disp.size:
        return 0.0
    near = float(np.percentile(valid, 99.5))
    # A negative or absurd value means SGBM locked onto a wrong surface; 0 turns
    # the cap off rather than letting it clamp the viewer to nonsense.
    if not 0.0 < near < 160.0:
        return 0.0
    return near


def depth_map(left: np.ndarray, right: np.ndarray) -> tuple[np.ndarray, dict]:
    gl = cv2.cvtColor(left, cv2.COLOR_BGR2GRAY)
    gr = cv2.cvtColor(right, cv2.COLOR_BGR2GRAY)
    lo, span = disparity_range(left, right)
    sgbm = lambda min_disp: _sgbm(min_disp, span)  # noqa: E731 - bound to this span

    lm = sgbm(lo)
    rm = cv2.ximgproc.createRightMatcher(lm)
    dl = lm.compute(gl, gr).astype(np.float32) / 16.0
    dr = rm.compute(gr, gl).astype(np.float32) / 16.0
    wls = cv2.ximgproc.createDisparityWLSFilter(lm)
    wls.setLambda(6000.0)
    wls.setSigmaColor(1.6)
    disp = wls.filter(dl, gl, disparity_map_right=dr)

    valid = disp > (lo + 0.5)
    if valid.mean() < 0.05:
        raise ValueError("disparity failed: too few valid pixels")
    near, far = np.percentile(disp[valid], [98.0, 2.0])
    if near - far < 1.0:
        raise ValueError("disparity failed: flat depth range")
    norm = np.clip((disp - far) / (near - far), 0.0, 1.0)
    depth = (norm * 255.0).astype(np.uint8)
    depth[~valid] = 0
    holes = (~valid).astype(np.uint8) * 255
    depth = cv2.inpaint(depth, holes, 5, cv2.INPAINT_TELEA)
    depth = cv2.medianBlur(depth, 5)
    depth = cv2.GaussianBlur(depth, (0, 0), 2.6)
    stats = {
        "valid_ratio": round(float(valid.mean()), 4),
        "disparity_near_px": round(float(near), 2),
        "disparity_far_px": round(float(far), 2),
    }
    return depth, stats


def render_single(src: Path, out: Path, scene_width: int = 1920) -> dict:
    """Plain gallery entry for a normal (non-stereo) photo: no 2.5D, no pair."""
    img = cv2.imread(str(src), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(f"cannot read {src}")
    height, width = img.shape[:2]
    scale = scene_width / width
    scene = cv2.resize(img, (scene_width, int(round(height * scale))), interpolation=cv2.INTER_AREA)

    out.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out / "scene.jpg"), scene, [cv2.IMWRITE_JPEG_QUALITY, 86])
    thumb_w = 480
    thumb = cv2.resize(scene, (thumb_w, int(round(scene.shape[0] * thumb_w / scene.shape[1]))), interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(out / "thumb.jpg"), thumb, [cv2.IMWRITE_JPEG_QUALITY, 80])
    meta = {"width": int(scene.shape[1]), "height": int(scene.shape[0]),
            "depth": False, "single": True}
    (out / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    return meta


def render_fallback(src: Path, out: Path, scene_width: int = 1920, sbs_eye_width: int = 1280) -> dict:
    """Plain gallery entry for a pair whose depth failed: no 2.5D, still shown."""
    img = cv2.imread(str(src), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(f"cannot read {src}")
    try:
        left, right = split_sbs(img)
    except ValueError:          # a normal single photo, not a stereo frame
        return render_single(src, out, scene_width)
    scene = resize_eye(left, scene_width)
    pair = resize_eye(right, scene_width)
    m = MARGIN
    raw_sbs = np.hstack([resize_eye(left, sbs_eye_width), resize_eye(right, sbs_eye_width)])
    scene = scene[m:-m, m:-m]
    pair = pair[m:-m, m:-m]

    out.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out / "scene.jpg"), scene, [cv2.IMWRITE_JPEG_QUALITY, 86])
    cv2.imwrite(str(out / "sbs-raw.jpg"), raw_sbs, [cv2.IMWRITE_JPEG_QUALITY, 84])
    sbs = np.hstack([resize_eye(scene, sbs_eye_width), resize_eye(pair, sbs_eye_width)])
    cv2.imwrite(str(out / "sbs.jpg"), sbs, [cv2.IMWRITE_JPEG_QUALITY, 82])
    thumb_w = 480
    thumb = cv2.resize(scene, (thumb_w, int(round(scene.shape[0] * thumb_w / scene.shape[1]))), interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(out / "thumb.jpg"), thumb, [cv2.IMWRITE_JPEG_QUALITY, 80])
    meta = {"width": int(scene.shape[1]), "height": int(scene.shape[0]), "depth": False}
    (out / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    return meta


def _load_depth(path: Path, reference: np.ndarray) -> tuple[np.ndarray, dict]:
    """External (learned) depth map, aligned to the left eye before the margin crop."""
    depth = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    if depth is None:
        raise ValueError(f"cannot read depth map {path}")
    if depth.shape[:2] != reference.shape[:2]:
        depth = cv2.resize(depth, (reference.shape[1], reference.shape[0]), interpolation=cv2.INTER_AREA)
    return depth, {"depth_source": "dav2"}


def _graph_regions(depth: np.ndarray) -> np.ndarray:
    """Graph-based segmentation of the depth map (one label per surface)."""
    segmenter = cv2.ximgproc.segmentation.createGraphSegmentation(
        sigma=SEG_SIGMA, k=SEG_K, min_size=SEG_MIN_SIZE)
    return segmenter.processImage(depth).astype(np.int32)


def _boundary_pairs(labels: np.ndarray, depth: np.ndarray) -> dict[int, tuple[int, float, float]]:
    """Region-adjacency statistics: shared boundary pixels and their depth steps.

    For every pair of labels sharing a boundary: (pixel count, median |Δdepth|,
    90th percentile |Δdepth|) of the adjacent pixel pairs. A smooth ramp has a
    median step of 0-1 levels across the boundary; a real silhouette has tens.
    """
    n = int(labels.max()) + 1
    di = depth.astype(np.int16)
    chunks: dict[int, list[np.ndarray]] = {}
    # Slices, not np.roll: a roll would make the first and last column adjacent
    # (the frame edge would vote as a region boundary).
    for near, far, near_d, far_d in (
            (labels[:, :-1], labels[:, 1:], di[:, :-1], di[:, 1:]),
            (labels[:-1, :], labels[1:, :], di[:-1, :], di[1:, :])):
        diff = near != far
        if not diff.any():
            continue
        lo = np.minimum(near[diff], far[diff])
        hi = np.maximum(near[diff], far[diff])
        step = np.abs(near_d[diff] - far_d[diff])
        key = lo.astype(np.int64) * n + hi
        for value in np.unique(key):
            chunks.setdefault(int(value), []).append(step[key == value])
    return {key: (int(len(parts)), float(np.median(np.concatenate(parts))),
                  float(np.percentile(np.concatenate(parts), 90)))
            for key, parts in chunks.items()}


def _merge_regions(labels: np.ndarray, depth: np.ndarray) -> np.ndarray:
    """Merge graph regions into surfaces (union-find over the region adjacency).

    Two passes over the same adjacency:
      1. a boundary with no depth step is a ramp continuation, merge it;
      2. regions whose mean depth differs by <= MERGE_MEAN_TOL are one surface.
    Both passes refuse to grow a region past MERGE_MAX_AREA of the frame, so
    the large background region cannot absorb a subject through a soft edge.
    """
    n = int(labels.max()) + 1
    frame = labels.size
    parent = np.arange(n)
    counts = np.bincount(labels.ravel(), minlength=n).astype(np.float64)
    sums = np.bincount(labels.ravel(), weights=depth.ravel().astype(np.float64), minlength=n)
    pairs = _boundary_pairs(labels, depth)

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> bool:
        ra, rb = find(a), find(b)
        if ra == rb:
            return False
        if counts[ra] < counts[rb]:
            ra, rb = rb, ra
        parent[rb] = ra
        counts[ra] += counts[rb]
        sums[ra] += sums[rb]
        return True

    limit = MERGE_MAX_AREA * frame
    for key, (_, median, p90) in pairs.items():
        if median > MERGE_STEP_MEDIAN or p90 > MERGE_STEP_P90:
            continue
        a, b = divmod(key, n)
        if counts[find(a)] > limit or counts[find(b)] > limit:
            continue
        union(a, b)
    edges = [divmod(key, n) for key in pairs]
    for _ in range(16):
        changed = 0
        candidates = []
        for a, b in edges:
            ra, rb = find(a), find(b)
            if ra == rb or counts[ra] > limit or counts[rb] > limit:
                continue
            candidates.append((abs(sums[ra] / counts[ra] - sums[rb] / counts[rb]), ra, rb))
        candidates.sort()
        for diff, ra, rb in candidates:
            if diff > MERGE_MEAN_TOL:
                break
            if union(ra, rb):
                changed += 1
        if not changed:
            break
    roots = np.array([find(i) for i in range(n)], dtype=np.int32)[labels]
    _, compact = np.unique(roots, return_inverse=True)
    return compact.reshape(labels.shape).astype(np.int32)


def _region_rows(labels: np.ndarray, depth: np.ndarray) -> list[dict]:
    """Area, mean depth, border contact and centroid of every region."""
    n = int(labels.max()) + 1
    counts = np.bincount(labels.ravel(), minlength=n).astype(np.int64)
    sums = np.bincount(labels.ravel(), weights=depth.ravel().astype(np.float64), minlength=n)
    border = np.unique(np.concatenate([labels[0, :], labels[-1, :], labels[:, 0], labels[:, -1]]))
    touches = np.zeros(n, bool)
    touches[border] = True
    ys, xs = np.mgrid[0:labels.shape[0], 0:labels.shape[1]]
    cx = np.bincount(labels.ravel(), weights=xs.ravel().astype(np.float64), minlength=n) / np.maximum(counts, 1)
    cy = np.bincount(labels.ravel(), weights=ys.ravel().astype(np.float64), minlength=n) / np.maximum(counts, 1)
    return [{"id": i, "area": int(counts[i]), "mean": float(sums[i] / max(counts[i], 1)),
             "border": bool(touches[i]), "cx": float(cx[i]), "cy": float(cy[i])}
            for i in range(n)]


def fill_enclosed_holes(matte: np.ndarray, depth: np.ndarray, cut: float) -> np.ndarray:
    """Fill enclosed holes of one object matte, far-to-near depth order intact.

    A hole is a background patch the object surrounds. It is found by flooding
    the background from the frame border on a padded copy, not by a
    morphological closing: a closing only sees gaps narrower than its kernel,
    and a 31 px kernel never found the 55 px shadow concavities of a statue's
    ear (5760 px, depth 120 against a cut of 33). Those stayed transparent, and
    the plate behind the object is an inpainted guess - on a sky-backed subject
    it is sky, which is the blue channel this fill exists to prevent.

    A real gap (sky between trunk and tusk) reads as background depth and
    stays: the depth gate is the same 0.7 x cut the renderer always used.
    """
    padded = np.pad(matte, 1, mode="constant", constant_values=0)
    flood = padded.copy()
    flood_mask = np.zeros((padded.shape[0] + 2, padded.shape[1] + 2), np.uint8)
    cv2.floodFill(flood, flood_mask, (0, 0), 255)
    holes = ((flood[1:-1, 1:-1] == 0) & (matte == 0)).astype(np.uint8)
    if not holes.any():
        return matte
    count, comp, stats, _ = cv2.connectedComponentsWithStats(holes, 8)
    for label in range(1, count):
        if stats[label, cv2.CC_STAT_AREA] > HOLE_MAX:
            continue
        speck = comp == label
        if float(depth[speck].mean()) < 0.7 * cut:
            continue
        matte[speck] = 255
    return matte


def colour_grow(alpha: np.ndarray, binary: np.ndarray, scene: np.ndarray,
                radius: int = 6, margin: float = 18.0, max_dist: float = 70.0) -> np.ndarray:
    """Extend a matte into adjacent pixels that plainly belong to the same surface.

    Depth cannot separate a shadowed stone rim from bright sky behind it: on
    20250427-125441 DAV2-Small, DAV2-Large and SGBM all leave ~6 600 px of the
    ear's crest outside the binary (stone 55.5 vs sky 54.1 on the stereo map).
    Appearance can, but only locally: the ring colour of a whole object averages
    stone against sky AND grass, so the comparison has to happen per boundary
    pixel, using the nearby object colour against the nearby background colour.
    Gated by radius and by a local colour separation, so a background that looks
    like the object is never pulled in.
    """
    b = binary > 127
    if not b.any() or b.all():
        return alpha
    k = lambda n: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (n, n))
    bf = b.astype(np.float32)
    inv = 1.0 - bf
    size = (9, 9)
    pix = scene.astype(np.float32)
    wf = cv2.blur(bf, size) + 1e-4
    wb = cv2.blur(inv, size) + 1e-4
    fg = cv2.blur(pix * bf[..., None], size) / wf[..., None]
    bg = cv2.blur(pix * inv[..., None], size) / wb[..., None]
    band = (cv2.dilate(b.astype(np.uint8), k(2 * radius + 1)) > 0) & ~b
    if not band.any():
        return alpha
    sep = np.linalg.norm(fg - bg, axis=2)
    d_fg = np.linalg.norm(pix - fg, axis=2)
    d_bg = np.linalg.norm(pix - bg, axis=2)
    take = band & (sep > 40.0) & (d_fg + margin < d_bg) & (d_fg < max_dist)
    if not take.any():
        return alpha
    grow = cv2.GaussianBlur(take.astype(np.float32) * 255.0, (0, 0), 1.2)
    return np.maximum(alpha, np.clip(grow, 0, 255).astype(np.uint8))




# Per-photo depth repairs. DAV2 flattens some shadowed surfaces into horizontal
# bands (a statue's cheek under the eye reads as alternating near/far strips), so
# the band slides against its neighbours at strong parallax. The band is an
# artefact of the depth model, not of the geometry: replace it with a vertical
# interpolation between its own top and bottom boundary. Only pixels inside an
# object are touched, and only for the ids listed here.
DEPTH_REPAIRS = {
    "20250427-125441": [(690, 400, 990, 495)],
}

# Per-photo matte repairs, boxes in SCENE pixels (x0, y0, x1, y1).
#
# A thin rim of an object can sit outside every matte (the depth model reads a
# shaded rim against bright sky as background). The base mesh still draws it, but
# the plate pass paints the inpainted background over every footprint pixel and
# only an object pass re-covers it, so as the view moves the rim is overpainted
# with sky: a bite out of the rim and a detached streak. Measured on 20250427-125441
# (the mammoth's ear): 944 px of rim outside all mattes; with the plate pass off
# (?fix=N) the rim renders whole. The fix belongs in the matte, not in the depth.
MATTE_REPAIRS = {
    "20250427-125441": [(690, 280, 810, 365)],
}
RIM_SKY_MARGIN = 14          # b - r above this reads as sky (antialiased edge included)
RIM_GROW_PX = 40             # the rim may extend at most this far from the matte
RIM_OVERLAP_PX = 13          # window overlapping the old matte so the seam stays opaque


def cover_matte_rim(edges: list[np.ndarray], scene: np.ndarray, boxes) -> list[np.ndarray]:
    """Add non-sky pixels that touch a matte inside `boxes` to the matte they touch.

    Region growing from the matte through non-sky pixels, so the patch follows the
    object's real rim (never a rectangle) and cannot leak into the sky. The patch
    overlaps the existing matte, so the alpha at the seam is the maximum of two
    opaque values rather than two half-transparent ramps (that dip let the plate
    show as a hairline). Everything outside the boxes is untouched.
    """
    if not boxes or not edges:
        return edges
    h, w = edges[0].shape[:2]
    scene_s = cv2.resize(scene, (w, h), interpolation=cv2.INTER_AREA)
    blue, green, red = (scene_s[..., k].astype(np.int32) for k in (0, 1, 2))
    sky = (blue > red + RIM_SKY_MARGIN) & (blue > green)
    sx, sy = w / scene.shape[1], h / scene.shape[0]
    out = [e.copy() for e in edges]
    union = np.max(np.stack(edges), axis=0)
    for x0, y0, x1, y1, *_ in boxes:
        box = np.zeros((h, w), bool)
        box[max(0, int(y0 * sy)):min(h, int(y1 * sy)), max(0, int(x0 * sx)):min(w, int(x1 * sx))] = True
        candidate = ~sky & box
        seed = union >= 128
        grown = seed.copy()
        three = np.ones((3, 3), np.uint8)
        for _ in range(max(1, int(RIM_GROW_PX * sx))):
            nxt = ((cv2.dilate(grown.astype(np.uint8), three) > 0) & candidate) | grown
            if (nxt == grown).all():
                break
            grown = nxt
        patch = grown & ~seed
        patch = (cv2.morphologyEx(patch.astype(np.uint8), cv2.MORPH_CLOSE,
                                  np.ones((5, 5), np.uint8)) > 0) & candidate
        if not patch.any():
            continue
        reach = max(3, int(RIM_OVERLAP_PX * sx) | 1)
        overlap = seed & (cv2.dilate(patch.astype(np.uint8), np.ones((reach, reach), np.uint8)) > 0)
        soft = cv2.GaussianBlur((patch | overlap).astype(np.float32), (0, 0), 1.0)
        soft = np.clip(soft * 1.4, 0, 1) * 255.0
        touch = cv2.dilate(patch.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
        owner = int(np.argmax([(e[touch] >= 128).sum() for e in out]))
        out[owner] = np.maximum(out[owner], soft.astype(np.uint8)).astype(edges[owner].dtype)
    return out


def repair_depth_bands(depth: np.ndarray, boxes, inside: np.ndarray | None = None,
                       keep: np.ndarray | None = None) -> np.ndarray:
    out = depth.astype(np.float32).copy()
    h, w = out.shape[:2]
    for spec in boxes:
        x0, y0, x1, y1 = spec[:4]
        mode = spec[4] if len(spec) > 4 else "ramp"
        x0, x1 = max(0, x0), min(w, x1)
        y0, y1 = max(0, y0), min(h, y1)
        if x1 - x0 < 4 or y1 - y0 < 4:
            continue
        top = out[max(0, y0 - 6):y0, x0:x1].mean(axis=0)
        bot = out[y1:min(h, y1 + 6), x0:x1].mean(axis=0)
        if mode == "propagate" and inside is not None:
            # Rim pixels the depth model calls background: give each the depth of
            # the nearest pixel that IS object (Voronoi), so the rim inherits the
            # body's depth and follows its contours instead of a constant plane.
            src = np.zeros((y1 - y0, x1 - x0), np.uint8)
            src[inside[y0:y1, x0:x1]] = 255
            if not src.any():
                continue
            dist, labels = cv2.distanceTransformWithLabels(
                255 - src, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
            flat_idx = np.flatnonzero(src.ravel())
            fill = out[y0:y1, x0:x1].ravel()[flat_idx][labels - 1].reshape(y1 - y0, x1 - x0)
            fill = fill.astype(np.float32)
        elif mode == "flat":
            # A thin rim that reads as background: give it the body's own depth
            # instead of a ramp, so it travels with the object and cannot fold.
            fill = np.full((y1 - y0, x1 - x0), float(np.median(bot)), np.float32)
        else:
            ramp = np.linspace(0.0, 1.0, y1 - y0, dtype=np.float32)[:, None]
            fill = top[None, :] * (1.0 - ramp) + bot[None, :] * ramp
        region = np.ones((y1 - y0, x1 - x0), np.float32)
        if mode == "flat" and keep is not None:
            # The rim this repairs is *outside* the depth binary (that is the
            # defect), so object membership cannot gate it; gate on the photo's
            # own colour instead: stone yes, sky no.
            region *= keep[y0:y1, x0:x1].astype(np.float32)
        elif inside is not None:
            region *= inside[y0:y1, x0:x1].astype(np.float32)
        _sigma = 8.0 if mode == "flat" else 6.0
        region = cv2.GaussianBlur(region, (0, 0), _sigma)   # a 2 px feather left a visible rectangle
        dst = out[y0:y1, x0:x1]
        out[y0:y1, x0:x1] = dst * (1.0 - region) + fill * region
    return np.clip(out, 0, 255).astype(np.uint8)

def clamp_depth_slope(depth: np.ndarray, max_step: float) -> np.ndarray:
    """Limit |dd/dx| so the mesh warp can never stretch a depth step past 2:1.

    The vertex shift is (d - anchor) * amp * parallax * W/2, so a depth step of
    G levels per px stretches the image by 1 + amp*G*W/2. At strength 2 and
    1888 px, a 50-level step over 3 px stretches 3x and a reversed step folds the
    mesh, which is how a sliver of sky gets pulled into a stone rim. Capping the
    slope keeps the relief but makes the extreme stretch bounded.
    """
    def one_axis(img, axis):
        d = img.astype(np.float32)
        if axis == 1:
            lr = np.concatenate([d[:, :1], d[:, :1] + np.cumsum(
                np.clip(np.diff(d, axis=1), -max_step, max_step), axis=1)], axis=1)
            rl = np.concatenate([d[:, -1:] + np.cumsum(
                np.clip(np.diff(d[:, ::-1], axis=1), -max_step, max_step), axis=1)[:, ::-1], d[:, -1:]], axis=1)
        else:
            t = d.T
            lr = np.concatenate([t[:, :1], t[:, :1] + np.cumsum(
                np.clip(np.diff(t, axis=1), -max_step, max_step), axis=1)], axis=1).T
            rl = np.concatenate([t[:, -1:] + np.cumsum(
                np.clip(np.diff(t[:, ::-1], axis=1), -max_step, max_step), axis=1)[:, ::-1], t[:, -1:]], axis=1).T
        return (lr + rl) / 2.0

    # Both axes: a horizontal-only clamp still lets adjacent rows shift by
    # different amounts, which shears a band (the cheek under the eye read as a
    # separate near patch and slid 6-7 px against its neighbours).
    # Horizontal only. A vertical pass was tried to shave the row-to-row shear
    # under a statue's eye; measured, it did not reduce that shear (2.7 -> 3.0 px
    # with the x pass running after it) and it moved the ear's rim by up to 11 px,
    # which reopened the sky sliver (ear metric 460 -> 684). The eye band is a
    # depth-value error there, not a slope problem.
    return np.clip(one_axis(depth, 1), 0, 255).astype(np.uint8)

def object_masks(depth: np.ndarray) -> tuple[list[np.ndarray], list[np.ndarray], float]:
    """One alpha matte per object, far to near, plus their binary versions.

    `depth` is the full-resolution map after the margin crop (bright = near).
    Objects are the depth-discontinuity-enclosed surfaces that are nearer than
    the frame's own border ring; a thin appendage is attached by hysteresis
    growth at HYSTERESIS * the object cut (border median + OBJECT_DEPTH_MARGIN),
    the same 0.55 * t1 rule the old bands used. Returns (masks, binaries, bg).
    """
    h, w = depth.shape
    frame = h * w
    ring = 20
    border = np.concatenate([depth[:ring, :].ravel(), depth[-ring:, :].ravel(),
                             depth[:, :ring].ravel(), depth[:, -ring:].ravel()])
    bg = float(np.median(border))
    cut = bg + OBJECT_DEPTH_MARGIN

    raw = _graph_regions(depth)
    labels = _merge_regions(raw, depth)
    rows = _region_rows(labels, depth)
    eligible = [r for r in rows
                if r["area"] >= OBJECT_MIN_AREA * frame and r["mean"] >= cut]
    objects = [dict(r) for r in eligible if not r["border"]]
    if not objects:
        # Every photo ships at least one matte, otherwise the viewer would keep
        # the single-layer mesh and there would be no plate to cover a move.
        # Prefer the nearest eligible surface; a scene with no depth structure
        # at all falls back to its nearest region (a full-frame matte is
        # redundant but harmless).
        pool = eligible or [r for r in rows if r["mean"] > bg] or rows
        objects = [dict(max(pool, key=lambda r: (r["mean"], r["area"])))]
    for row in objects:
        row["pixels"] = labels == row["id"]
    while len(objects) > MAX_OBJECTS:
        objects.sort(key=lambda r: r["area"])
        small = objects.pop(0)
        if small["area"] < OBJECT_DROP_AREA * frame:
            continue
        larger = min(objects, key=lambda r: (r["cx"] - small["cx"]) ** 2
                     + (r["cy"] - small["cy"]) ** 2)
        larger["pixels"] = larger["pixels"] | small["pixels"]
        total = larger["area"] + small["area"]
        larger["mean"] = (larger["mean"] * larger["area"] + small["mean"] * small["area"]) / total
        larger["cx"] = (larger["cx"] * larger["area"] + small["cx"] * small["area"]) / total
        larger["cy"] = (larger["cy"] * larger["area"] + small["cy"] * small["area"]) / total
        larger["area"] = total
    objects.sort(key=lambda r: r["mean"])          # far (low) to near (high)

    weak = HYSTERESIS * cut
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    claimed = np.zeros((h, w), bool)
    masks: list[np.ndarray] = []
    binaries: list[np.ndarray] = []
    for row in reversed(objects):                  # the nearest object claims first
        seed = row["pixels"]
        others = np.zeros((h, w), bool)
        for other in objects:
            if other is not row:
                others |= other["pixels"]
        allowed = (depth >= weak) & ~claimed & ~others
        matte = seed.copy()
        start = int(seed.sum())
        budget = int(GROW_BUDGET * start)
        for _ in range(300):
            if int(matte.sum()) - start >= budget:
                break
            grown = cv2.dilate(matte.astype(np.uint8), kernel).astype(bool) & allowed
            add = grown & ~matte
            if not add.any():
                break
            matte |= add
        matte = matte.astype(np.uint8) * 255
        claimed |= matte > 0
        matte = cv2.morphologyEx(matte, cv2.MORPH_OPEN, kernel)
        matte = cv2.morphologyEx(matte, cv2.MORPH_CLOSE, kernel)
        count, comp, stats, _ = cv2.connectedComponentsWithStats(matte, 8)
        for label in range(1, count):
            if stats[label, cv2.CC_STAT_AREA] < SPECK_AREA * frame:
                matte[comp == label] = 0
        matte = fill_enclosed_holes(matte, depth, cut)
        binaries.append(matte.copy())
        masks.append(cv2.bitwise_and(matte, cv2.GaussianBlur(matte, (0, 0), 1.5)))
    masks.reverse()
    binaries.reverse()
    return masks, binaries, bg


def load_mattes(mattes_dir: Path | None, pid: str, count: int) -> list[np.ndarray] | None:
    """GPU alpha mattes for this photo's object regions, or None.

    A missing or short set returns None rather than a mixed set: half-learned and
    half-feathered edges on one photo would be a different artefact per object.
    """
    if mattes_dir is None or count <= 0:
        return None
    folder = mattes_dir / pid
    alphas: list[np.ndarray] = []
    for index in range(1, count + 1):
        path = folder / f"alpha{index}.png"
        alpha = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE) if path.exists() else None
        if alpha is None:
            return None
        alphas.append(alpha)
    return alphas


def plate_parts(scene: np.ndarray, depth: np.ndarray, mask: np.ndarray,
                plates_dir: Path | None, pid: str) -> tuple[np.ndarray, np.ndarray, str]:
    """Background plate: the scene with every object band removed.

    LaMa plates (GPU batch, ``plates_dir/<id>/``) win when present; the Telea
    pass is the local fallback and the mask source for the GPU batch. The depth
    plate is the same fill over the depth map, so the plate's mesh sits at the
    surrounding background's depth instead of pulling the objects' depth into
    the gap.
    """
    if plates_dir is not None:
        scene_plate = cv2.imread(str(plates_dir / pid / "scene-bg.jpg"), cv2.IMREAD_COLOR)
        depth_plate = cv2.imread(str(plates_dir / pid / "depth-bg.jpg"), cv2.IMREAD_GRAYSCALE)
        if scene_plate is not None and depth_plate is not None:
            if scene_plate.shape[:2] != scene.shape[:2]:
                scene_plate = cv2.resize(scene_plate, (scene.shape[1], scene.shape[0]),
                                         interpolation=cv2.INTER_AREA)
            if depth_plate.shape[:2] != depth.shape[:2]:
                depth_plate = cv2.resize(depth_plate, (depth.shape[1], depth.shape[0]),
                                         interpolation=cv2.INTER_AREA)
            return scene_plate, depth_plate, "lama"
    scene_mask = mask
    if mask.shape[:2] != scene.shape[:2]:
        scene_mask = cv2.resize(mask, (scene.shape[1], scene.shape[0]), interpolation=cv2.INTER_NEAREST)
    depth_mask = mask
    if mask.shape[:2] != depth.shape[:2]:
        depth_mask = cv2.resize(mask, (depth.shape[1], depth.shape[0]), interpolation=cv2.INTER_NEAREST)
    # Radius 7 reaches across the 5 px grow of the plate mask.
    return (cv2.inpaint(scene, scene_mask, 7, cv2.INPAINT_TELEA),
            cv2.inpaint(depth, depth_mask, 7, cv2.INPAINT_TELEA), "telea")


def render_photo(src: Path, out: Path, scene_width: int = 1920, sbs_eye_width: int = 1280,
                 depth_source: Path | None = None, plates_dir: Path | None = None,
                 mattes_dir: Path | None = None) -> dict:
    img = cv2.imread(str(src), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(f"cannot read {src}")
    if has_camera_exif(src):
        raise NotStereo(f"camera JPEG with Make/Model: {src.name}")

    left, right = split_sbs(img)
    left = resize_eye(left, scene_width)
    right_full = resize_eye(right, scene_width)
    right_sbs = resize_eye(right, sbs_eye_width)
    raw_sbs = np.hstack([resize_eye(left, sbs_eye_width), right_sbs])

    matches_before = _orb_matches(left, right_full)
    # How far the real pair actually spans; the viewer caps the virtual camera
    # travel to this, so no view goes beyond what the two source images contain.
    disparity_px = near_disparity(left, right_full)

    warped, homography = rectify_pair(left, right_full)
    if homography is not None:
        matches_after = _orb_matches(left, warped)
        if matches_before is None or matches_after is None:
            warped, homography = right_full, None
        else:
            before = float(np.abs((matches_before[0] - matches_before[1])[:, 1]).mean())
            after = float(np.abs((matches_after[0] - matches_after[1])[:, 1]).mean())
            if after > before:
                warped, homography = right_full, None

    depth, stats = depth_map(left, warped) if depth_source is None else _load_depth(depth_source, left)
    m = MARGIN
    scene = left[m:-m, m:-m]
    # The real right eye at the same framing: the viewer cross-fades to it at the
    # far end of the parallax range, where a single-image warp would invent the
    # disoccluded side. Raw (unrectified) on purpose.
    scene_r = right_full[m:-m, m:-m]
    depth = depth[m:-m, m:-m]
    sbs = np.hstack([resize_eye(scene, sbs_eye_width), resize_eye(warped[m:-m, m:-m], sbs_eye_width)])

    out.mkdir(parents=True, exist_ok=True)
    # A previous build may have shipped more masks than this one yields (the
    # object count varies); stale mask files would be deployed and loaded by
    # nothing, so clear them before writing the new set.
    for stale in out.glob("mask*.png"):
        stale.unlink()
    cv2.imwrite(str(out / "scene.jpg"), scene, [cv2.IMWRITE_JPEG_QUALITY, 86])
    cv2.imwrite(str(out / "scene-r.jpg"), scene_r, [cv2.IMWRITE_JPEG_QUALITY, 86])
    cv2.imwrite(str(out / "sbs-raw.jpg"), raw_sbs, [cv2.IMWRITE_JPEG_QUALITY, 84])
    cv2.imwrite(str(out / "sbs.jpg"), sbs, [cv2.IMWRITE_JPEG_QUALITY, 82])
    thumb_sbs = cv2.resize(sbs, (960, int(round(sbs.shape[0] * 960 / sbs.shape[1]))),
                           interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(out / "thumb_sbs.jpg"), thumb_sbs, [cv2.IMWRITE_JPEG_QUALITY, 78])
    depth_small = cv2.resize(depth, (depth.shape[1] // 2, depth.shape[0] // 2), interpolation=cv2.INTER_AREA)
    # Foreground bias for the mesh, for every depth source: a heightfield mesh
    # stretches the texture across a depth step, so a near subject smears its
    # background over its own silhouette when the view shifts. Expanding the near
    # side by a few pixels moves that smear off the subject; the blur keeps the
    # expansion from reading as a hard sticker edge. SGBM needed this for its
    # silhouette tearing; DAV2 edges are clean but the mesh stretch is the same,
    # so it gets the same post-process (checked at 200 % strength on people).
    depth_small = cv2.dilate(depth_small, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
    depth_small = cv2.GaussianBlur(depth_small, (0, 0), 1.5)
    # Bound the extreme stretch: the shift is (d-anchor)*amp*parallax*W/2, so a
    # step of G levels/px stretches by 1 + (G/255)*amp*W/2. At the UI maximum
    # (strength 2) that is 56.6 px per unit depth, and an unclamped statue rim
    # (50+ levels over 2 px) folded the mesh and pulled sky into the stone.
    # Capping the slope keeps the relief and bounds the stretch at MAX_STRETCH.
    # NOTE: a global slope clamp was tried here to stop the mesh folding at a
    # depth step. Measured, it doubled the row-to-row difference of the depth
    # map (|dy| 0.74 -> 1.49) and the depth view showed horizontal stripes: a
    # per-row cumulative clamp re-bases each row, so rows that contain a step
    # land on a different level than their neighbours. Folds are handled by the
    # per-photo DEPTH_REPAIRS below instead.

    # One matte per object: the depth-discontinuity segmentation of the
    # full-resolution depth BEFORE the mesh post-process. The 9 px near-dilate
    # exists to hide heightfield stretch in the mesh, but applied to the mattes
    # it inflates every object into the background and the inflated ring is
    # what reads as a halo around a near subject (hair, branches, thin edges).
    # The plate grows 25 px past the object edges so it covers the pixels an
    # object uncovers when it moves at full parallax.
    masks, binaries, bg = object_masks(depth)
    if DEPTH_REPAIRS.get(out.name):
        _inside = None
        for binary in binaries:
            _b = cv2.resize(binary, (depth_small.shape[1], depth_small.shape[0]),
                            interpolation=cv2.INTER_NEAREST) > 0
            _inside = _b if _inside is None else (_inside | _b)
        _b, _g, _r = (scene[..., 0].astype(int), scene[..., 1].astype(int), scene[..., 2].astype(int))
        _stone = ~((_b - np.maximum(_g, _r) > 18) & (_b > 90))
        _stone = cv2.resize(_stone.astype(np.uint8), (depth_small.shape[1], depth_small.shape[0]),
                            interpolation=cv2.INTER_NEAREST) > 0
        # Boxes are written in SCENE coordinates; depth_small is half that.
        _sx = depth_small.shape[1] / scene.shape[1]
        _sy = depth_small.shape[0] / scene.shape[0]
        _boxes = [(int(b[0] * _sx), int(b[1] * _sy), int(b[2] * _sx), int(b[3] * _sy), *b[4:])
                  for b in DEPTH_REPAIRS[out.name]]
        depth_small = repair_depth_bands(depth_small, _boxes, _inside, _stone)
    cv2.imwrite(str(out / "depth.jpg"), depth_small, [cv2.IMWRITE_JPEG_QUALITY, 85])
    plate_mask = np.zeros(depth.shape[:2], np.uint8)
    for binary in binaries:
        plate_mask[binary > 0] = 255
    plate_mask = cv2.dilate(plate_mask, cv2.getStructuringElement(
        cv2.MORPH_ELLIPSE, (PLATE_DILATE * 2 + 1, PLATE_DILATE * 2 + 1)))
    scene_plate, depth_plate, plate_source = plate_parts(
        scene, depth_small, plate_mask, plates_dir, out.name)
    cv2.imwrite(str(out / "scene-bg.jpg"), scene_plate, [cv2.IMWRITE_JPEG_QUALITY, 86])
    cv2.imwrite(str(out / "depth-bg.jpg"), depth_plate, [cv2.IMWRITE_JPEG_QUALITY, 85])
    # A real alpha per object when the desktop batch has one for this photo: the
    # depth segmentation only says WHICH pixels belong to an object, the learned
    # alpha says HOW MUCH, so hair, branch tips and thin edges stop being a
    # 1.5 px feather around a depth step.
    alphas = load_mattes(mattes_dir, out.name, len(masks))
    mask_depths: list[float] = []
    final_edges: list[np.ndarray] = []
    for index, mask in enumerate(masks, 1):
        edge = mask
        grown = mask
        if alphas:
            edge = alphas[index - 1]
            width = min(edge.shape[1], MASK_MAX_WIDTH)
            if width != edge.shape[1]:
                height = max(int(round(edge.shape[0] * width / edge.shape[1])), 1)
                edge = cv2.resize(edge, (width, height), interpolation=cv2.INTER_AREA)
            if edge.shape != mask.shape:
                edge = cv2.resize(edge, (mask.shape[1], mask.shape[0]),
                                  interpolation=cv2.INTER_LINEAR)
            # The depth binary is the object's EXTENT; the learned alpha only says
            # where the edge runs inside it. Used raw, the model goes soft in dark
            # interior folds - on a statue 2 958 px of ear sat at alpha 33 with the
            # plate's sky behind it, which reads as sky punching through the ear and
            # as detached fragments - and two abutting mattes both ramp to zero where
            # they meet, leaving a translucent seam along a leg. Taking the maximum
            # with the binary matte keeps the interior and the shared boundary opaque
            # (the same rule MatteBoundaryTest pins for the binary path) while the
            # learned alpha keeps refining the silhouette outward.
            import os as _os
            if _os.environ.get("RP_MAX_PID", "") == out.name:
                edge = np.maximum(edge, mask)
        if grown.shape != edge.shape:
            grown = cv2.resize(grown, (edge.shape[1], edge.shape[0]),
                               interpolation=cv2.INTER_LINEAR)
        final_edges.append(np.maximum(edge, grown))
    final_edges = cover_matte_rim(final_edges, scene, MATTE_REPAIRS.get(out.name))
    for index, edge in enumerate(final_edges, 1):
        cv2.imwrite(str(out / f"mask{index}.png"), edge, [cv2.IMWRITE_PNG_COMPRESSION, 9])
        # Mean depth of each object in the SAME map the viewer warps with, so the
        # shader can move a matte rigidly (?fix=B) instead of per pixel.
        small = cv2.resize(edge, (depth_small.shape[1], depth_small.shape[0]),
                           interpolation=cv2.INTER_AREA) > 127
        if small.any():
            mask_depths.append(round(float(depth_small[small].mean()) / 255.0, 4))
        else:
            mask_depths.append(round(float(depth_small.mean()) / 255.0, 4))
    # Full-resolution mask for the desktop LaMa plate batch; local build
    # artifact only (not in PHOTO_FILES, so it is never deployed).
    plate_mask_full = cv2.resize(plate_mask, (scene.shape[1], scene.shape[0]),
                                 interpolation=cv2.INTER_NEAREST)
    cv2.imwrite(str(out / "plate-mask.png"), plate_mask_full, [cv2.IMWRITE_PNG_COMPRESSION, 9])
    # Anchor the mesh at the photo's own background instead of mid-grey: with the
    # fixed 0.5 the whole frame drifts (median depth is ~0.27), which reads as shear.
    anchor = float(np.percentile(depth_small, 20)) / 255.0
    thumb_w = 480
    thumb = cv2.resize(scene, (thumb_w, int(round(scene.shape[0] * thumb_w / scene.shape[1]))), interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(out / "thumb.jpg"), thumb, [cv2.IMWRITE_JPEG_QUALITY, 80])

    meta = {
        "width": int(scene.shape[1]),
        "height": int(scene.shape[0]),
        "depth_width": int(depth_small.shape[1]),
        "depth_height": int(depth_small.shape[0]),
        "rectified": homography is not None,
        "anchor": round(anchor, 4),
        "disparity_px": round(disparity_px, 1),
        "masks": len(masks),
        "mask_bg": round(bg, 1),
        "mask_depths": mask_depths,
        "matte": "gpu" if alphas else "feather",
        "plate": plate_source,
        **stats,
    }
    (out / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    return meta

COVERS = {
    "oceanografic": "20261101-121758",
    "ciutat": "20261101-164119",
    "forum": "20261102-153826",
    "abend": "20261102-223636",
}


def write_covers(shots: Path, out: Path, covers: dict[str, str] | None = None,
                 width: int = 1200) -> None:
    """3:2 album covers from the chosen photo's left eye.

    The static card stays a single image; the public page adds the 2.5D mesh on
    hover/pointer movement using the photo's scene and depth map.
    """
    out.mkdir(parents=True, exist_ok=True)
    covers = COVERS if covers is None else covers

    def eye(img: np.ndarray) -> np.ndarray:
        h, w = img.shape[:2]
        target_h = int(w * 2 / 3)
        if target_h <= h:
            y0 = (h - target_h) // 2
            img = img[y0:y0 + target_h, :]
        else:
            target_w = int(h * 3 / 2)
            x0 = (w - target_w) // 2
            img = img[:, x0:x0 + target_w]
        return cv2.resize(img, (width, int(width * 2 / 3)), interpolation=cv2.INTER_AREA)

    for slug, pid in covers.items():
        pair = shots / pid / "sbs.jpg"
        scene = shots / pid / "scene.jpg"
        src = pair if pair.exists() else scene
        if not src.exists():
            continue
        img = cv2.imread(str(src))
        if img is None:
            continue
        if pair.exists() and img.shape[1] >= 2:
            half = img.shape[1] // 2
            cover = eye(img[:, :half])
        else:
            cover = eye(img)
        target = out / f"{slug}.jpg"
        if not cv2.imwrite(str(target), cover, [cv2.IMWRITE_JPEG_QUALITY, 86]):
            target.unlink(missing_ok=True)
            raise OSError(f"cover write failed: {slug}")
