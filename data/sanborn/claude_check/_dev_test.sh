#!/bin/bash
# 12 Dec 2026: mouth-split check of apply_dev.py against apply (no split), on Ben's checked plates (found lines only)
# and on plate 7's blind-test verdicts. Checking only: no thresholds are tuned on Ben's lines.
cd "$(dirname "$0")"
export PYTHONPATH=../../../tools/sanborn/unet:../../../tools/sanborn
for n in 5 51; do [ -f $n/lines.json ] || python render.py $n > /dev/null; done
for n in 5 7 51; do
  g=$(python -c "import json;print(*json.load(open('$n/lines.json'))['grid'])"); R=${g% *}; C=${g#* }
  T=$(python -c "print(' '.join(f'{r},{c}' for r in range($R) for c in range($C)))")
  python apply_dev.py $n --no-verdicts --no-split --out edges_dev_base.json | sed "s/^/base /"
  python apply_dev.py $n --no-verdicts --out edges_dev_split.json | sed "s/^/split /"
  echo "== $n found lines only: base"; python score.py $n --file edges_dev_base.json --tiles $T | tail -2
  echo "== $n found lines only: split"; python score.py $n --file edges_dev_split.json --tiles $T | tail -2
done
python apply_dev.py 7 --out edges_dev_blind_split.json | sed "s/^/blind split /"
echo "== 7 blind tiles: current"; python score.py 7 --tiles 1,3 3,1 4,0 | tail -2
echo "== 7 blind tiles: split"; python score.py 7 --file edges_dev_blind_split.json --tiles 1,3 3,1 4,0 | tail -2
