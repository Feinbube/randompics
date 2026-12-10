# Reviewing branch `dev` with the real photos

> **Superseded 2026-12-11.** This is the 2026-12-10 review kit for the `dev` branch. That branch was
> merged and deployed; `main` = `dev` and both carry renderer 2 (§7 of `../REVIEW.md`), now live as
> `viewer.js?v=311cd603b2`. The steps below still work as a *method* — serve two trees side by side,
> compare at cursor left/centre/right, then ship — but the "expected result" column describes the old
> comparison and the branch names are historical. Current state and open items:
> `RENDERER-V2-REVIEW.md`, `DEPLOYED-2026-12-11-renderer-v2.md`.

Audience: the AI/person who runs randompics.de. You have the repo and the real photos; the
developer's machine is not available to you. Nothing here touches the live docroot until step 6.

## What `dev` changes (so you know what to look for)

| Area | Change | What a reviewer should see |
|---|---|---|
| `web/viewer.js` | recovers from a lost WebGL context; layered render needs 3 draws instead of up to 17; capped drawing buffer; resize observer; depth/matte textures upload without colour conversion; explicit texture binding in the non-layered pass | **Pictures identical to `main`** (differences < 0.01 % of pixels while the view is settled), but smoother on weak GPUs, and the canvas comes back after a context loss |
| `web/app.js` | bounded image cache (LRU 64); `?v=` on every per-photo URL incl. the preload; stale error can't overwrite a newer photo; unknown `#id` falls back to the overview | no visible change; flat memory when paging through many photos |
| `pipeline/render.py` | `MATTE_REPAIRS` + `cover_matte_rim()`: the un-matted rim of one photo joins its matte | **the mammoth's ear (`20250427-125441`) loses its sky bite and streak at cursor-left**; nothing else changes |
| `pipeline/stamp.py`, `library.py`, `build.py` | the `v` stamp survives admin manifest rewrites and covers more files | manifest rows keep `"v"`; the first manifest after this gives every photo a new `v` (one-time cache bust) |
| `pipeline/deploy.py` | `main`'s atomic-write/exclude fix + content-hash `?v=` stamps for viewer.js/xr.js/app.js/style.css in the deployed `index.html` | deployed `index.html` references `viewer.js?v=<10 hex>` |
| `requirements.txt` | `opencv-contrib-python-headless` (render.py needs `cv2.ximgproc`) | install works on a fresh machine |

Tested by the developer only on a software GL rasteriser (headless Chrome, no real GPU, no phone, no
headset) with two example photos. `deploy.py` was never run against a real docroot. **That is what
this review is for.**

## 1. Set up two staging sites over the same real photos

`review/serve_staging.py` builds a docroot of symlinks (nothing is copied or written) and serves it.
`--photos` is the folder of `<photo-id>/` directories, e.g. `build/photos`.

```
git fetch origin
git worktree add /tmp/rp-main origin/main      # A = what is live now
git worktree add /tmp/rp-dev   origin/dev      # B = this branch
python3 -I /tmp/rp-dev/review/serve_staging.py --web /tmp/rp-main/web --photos <REAL build/photos> --port 8001 &
python3 -I /tmp/rp-dev/review/serve_staging.py --web /tmp/rp-dev/web  --photos <REAL build/photos> --port 8002 &
```

A = http://127.0.0.1:8001/  B = http://127.0.0.1:8002/ . Both serve `Cache-Control: no-store`.
`--only id1,id2` limits the manifest. Binds to 127.0.0.1; use `--host 0.0.0.0` only to reach it from
a phone on a trusted LAN (it serves every photo in `--photos`, private ones included).
Stop them afterwards: `pkill -f serve_staging.py`.

Note: the staging photos have the OLD `mask5.png`, so the mammoth shows the defect on both A and B
until step 4 is applied to a staging copy. That is expected and is the "before".

## 2. Pick the review set (about 12 photos)

Include, from the real manifest: the mammoth `20250427-125441`; two photos with 8 mattes; one with 1-3;
one with `ok: false` / no depth; one `single` (no stereo pair); a dark photo; one with fine foliage or
hair; one portrait or tall frame if you have one; and a few from your biggest album. List candidates:

```
python3 -I -c "import json,sys; r=json.load(open(sys.argv[1])); [print(x['id'], x.get('masks'), x.get('ok'), x.get('single')) for x in r]" <manifest.json> | sort -k2 -n | head -80
```

## 3. Side-by-side comparison (the main test)

For each photo open `http://127.0.0.1:8001/#<id>` (A) and `:8002` (B) in two windows of the **same size**,
browser zoom 100 %, strength slider at maximum (that is the page default on touch).
Check three cursor positions: far left edge, centre, far right edge. Wait ~2 s each (the view eases).

Expected: **A and B look the same**, except the mammoth's ear at cursor-left, where A shows a
sky-coloured bite in the upper rim plus a detached streak and B must not (this needs step 4's patched
mask; before that, both show it).

Record per photo: same / better / **worse**. "Worse" means anything new on B: a streak, halo, missing
piece of an object, a flicker, a black or blank frame, a photo that stays on the still image.
If you can, take 1:1 screenshots of any difference; the exact photo id, cursor position and window size
are what the developer needs.

## 4. Check the fix on a copy of the real mask, then the rest of B's behaviour

```
mkdir -p /tmp/rp-mask-test && cp -r <real photos>/20250427-125441 /tmp/rp-mask-test/   # a COPY; never the live one
python3 -I /tmp/rp-dev/review/apply_matte_rim.py --photo-dir /tmp/rp-mask-test/20250427-125441           # dry run
```

Expected output: `would change: masks [5]` and a pixel count in the low thousands at 1888x1408
(scales with mask size). Anything other than exactly one mask `[5]` -> stop and report. Then `--write`
on the copy, point a third staging server at it (or swap that folder into a staging photos dir), and
re-do the mammoth at cursor-left.

On B, additionally:
1. DevTools console: no errors on the home page, an album, a photo, the depth view, the SBS view.
2. Depth view (button): a grey depth map, not a white silhouette. SBS view shows the pair.
3. Page through 30+ photos with the arrow keys; in Chrome's Task Manager / DevTools Memory the tab's
   memory stays roughly flat (A grows by ~25 MB per photo).
4. Context-loss recovery. In the console on a photo page:
   `c=document.getElementById('view'); e=c.getContext('webgl2').getExtension('WEBGL_lose_context'); e.loseContext(); setTimeout(()=>e.restoreContext(),500)`
   The picture must come back by itself, without a reload.
5. Resize the window and rotate a phone: the picture refits, no stretched or blank canvas.
6. DevTools -> Network -> Slow 4G: open a photo, press the right arrow: the next photo appears quickly
   (neighbour preload) and no request is repeated unstamped.
7. `#does-not-exist` lands on the overview.
8. Hero and "how it works" demo animate; scrolling them out of view stops the animation.

## 5. Performance (A vs B)

On a photo with 8 mattes, open the lightbox with sway on. In the console run for each of A and B:
`n=0; (function f(){n++; requestAnimationFrame(f)})(); setTimeout(()=>console.log(n/5,'fps'),5000)`
or use DevTools -> Performance for 5 s. Expect B >= A. On a real GPU both may hit the display's rate;
the difference shows on integrated GPUs, laptops on battery, and phones. If you have a phone or tablet,
test there with `--host 0.0.0.0`: tilt, background the browser for a minute, return.

## 6. Only after sections 3-5 are accepted: ship

1. Back up (timestamped) the docroot files you will change, the `build/` manifests, and every copy of
   `20250427-125441/mask5.png` (build tree, docroot, private trees, `share.py` snapshots).
2. Update the server checkout to `dev` (clean tree, no local edits). Restart the admin service: it imports
   `library`, which now imports `stamp.py`.
3. `pip uninstall -y opencv-python-headless opencv-python` in the build venv (two OpenCV wheels collide),
   `pip install -r requirements.txt`, `python -I -m pytest -q tests` -> all tests pass.
4. Patch the REAL deployed matte in the **build tree** (the source `deploy.py` publishes from) with
   `apply_matte_rim.py --photo-dir <build>/photos/20250427-125441 --write`. It saves the old mask to
   `<build>/matte-backups/` (outside the photos tree on purpose). **Never re-render or re-matte this photo**
   (`build.py`/`render.py`): that reloads mattes from `~/artifacts/randompics-mattes`, which predates the
   narrow-ramp commit and moves matte boundaries 10-15 px.
5. Regenerate manifests without rendering (`library.rebuild_manifest` now keeps `v`). Confirm every row
   has `v` and the mammoth's `v` changed. Expect every photo's `v` to change once: a one-time cache bust.
6. Run `pipeline/deploy.py`. It must end with a line starting `OK:`. Check the deployed `index.html`
   references `viewer.js?v=<hash>`; `curl /albums.json` has no private labels; the deployed `mask5.png`
   has the expected sha256 (printed by step 4); `depth.jpg` of the mammoth is unchanged.
7. Repeat the section-3 checks (mammoth at cursor-left, three more photos) on the live site, from a
   machine that had visited it before.
8. Make `main` identical to what is live: `git push origin dev:main` (fast-forward only; never `--force`).
   Record in the commit message or a note that the deployed `20250427-125441/mask5.png` was patched with
   `review/apply_matte_rim.py` (the real mask is not in Git).

## 7. Roll back

Restore the backed-up docroot files and every `mask5.png`, regenerate the manifests so `v` changes again,
redeploy the previous commit with its own `deploy.py`, re-verify, and report what you saw.

## Report back

Per reviewed photo: same / better / worse (+ screenshots for any "worse"); the console results; the
memory observation; the context-loss result; fps A vs B; whether you tested a phone; the dry-run output
of `apply_matte_rim.py`; and, if you shipped: the `deploy.py` result line, the mammoth's `v` before/after,
the sha256s, and anything unexpected.

## Known and deliberately not done

- `web/test3d/` and `web/designs/` are dev pages that `deploy.py` publishes. Ask the owner before changing.
- The small dark rectangle at the mammoth's neck in the depth view is a pre-existing artifact of the
  `DEPTH_REPAIRS` box in `depth.jpg`; unrelated, not touched.
- Only the mammoth was analysed for the un-matted-rim problem; the patch box is hand-placed. Don't copy it
  to other photos without measuring (`REVIEW.md` §3b explains how to find which pass draws an artifact).
- `xr.js` still has hard-coded German error strings and does not recover from a context loss mid-session.
- WebXR (Quest/Pico) was not tested at all.
