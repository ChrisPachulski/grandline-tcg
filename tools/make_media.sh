#!/bin/sh
# The README's clips and stills from the raw recordings of app/tests/media.spec.ts (docs/media/raw/, not tracked):
# each video becomes an animated AVIF (AV1, 12 fps, 960 wide; from the second in <name>.start, which cuts the
# engine's start-up) and each still a WebP, into docs/media/.
# Needs ffmpeg with libaom-av1 or libsvtav1, and cwebp. Run from the project folder: sh tools/make_media.sh
set -eu
RAW=docs/media/raw
OUT=docs/media
for v in "$RAW"/*.webm; do
  name=$(basename "$v" .webm)
  start=0
  [ -f "$RAW/$name.start" ] && start=$(cat "$RAW/$name.start")
  ffmpeg -loglevel error -y -ss "$start" -i "$v" -vf "fps=12,scale=960:-2:flags=lanczos" -c:v libaom-av1 -crf 38 -b:v 0 \
    -cpu-used 6 -pix_fmt yuv420p -f avif "$OUT/$name.avif"
done
for p in "$RAW"/*.png; do
  cwebp -quiet -q 82 -resize 1440 0 "$p" -o "$OUT/$(basename "$p" .png).webp"
done
ls -l "$OUT"
