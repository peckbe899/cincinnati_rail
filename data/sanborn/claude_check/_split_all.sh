#!/bin/bash
cd "$(dirname "$0")"
for n in 3 4 6 8A 9 10 54A 58 66 68 76 79 89; do
  a=$(python -c "import json;c=json.load(open('$n/edges_claude.json'))['counts'];print(c['final'])")
  python apply_dev.py $n --out edges_claude_split.json | sed "s/^/$n reviewed final $a -> split: /" | cut -c1-200
done
