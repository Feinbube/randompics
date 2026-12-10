#!/bin/bash
# Renderer regression sweep: every photo in examples/ rendered with renderer 1 (left) and 2 (right)
# at the given parallax values. Output: /tmp/rp-ab/ab_<id>_<p>.png
#   review/ab_all.sh            # p = -1 and 0.9
#   review/ab_all.sh -1 -0.5 0  # custom list
# Requires: the repo served on 127.0.0.1:8123, node + puppeteer-core, ImageMagick.
cd "$(dirname "$0")/.." || exit 1
OUT=${OUT:-/tmp/rp-ab}; mkdir -p "$OUT"
PS=("$@"); [ ${#PS[@]} -eq 0 ] && PS=(-1 0.9)
for dir in examples/*/; do
  id=$(basename "$dir"); [ -f "$dir/meta.json" ] || continue
  for p in "${PS[@]}"; do
    for r in 1 2; do node review/lab.mjs "$OUT/_$r.png" "id=$id&p=$p&s=2&r=$r"; done
    magick "$OUT/_1.png" "$OUT/_2.png" +append -resize 2000x "$OUT/ab_${id}_$p.png"
  done
done
echo "done: $OUT"
