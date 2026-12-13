"""Score Claude's finished lines of a plate Ben has checked against his final lines (12 December 2026).

    python score.py N --tiles r,c ...     (only the ground of those tiles; sheet-outline lines left out)
recall: share of Ben's final line length within TOL px of one of Claude's lines; precision: the other way round.
'found' is the same score for the found lines as the editor shows them (before any check), for comparison.
"""
import json, os, sys
import numpy as np, cv2
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import render as R  # noqa: E402
import street_map as SM  # noqa: E402
TOL = 4


def mask(lines, H, W, th=1):
    m = np.zeros((H, W), np.uint8)
    for l in lines: cv2.line(m, tuple(np.round(l['a']).astype(int)), tuple(np.round(l['b']).astype(int)), 255, th)
    return m > 0


def pr(mine, ben, roi):
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * TOL + 1, 2 * TOL + 1))
    nm = cv2.dilate(mine.astype(np.uint8), k) > 0; nb = cv2.dilate(ben.astype(np.uint8), k) > 0
    b, m = ben & roi, mine & roi
    return dict(recall=round(float((b & nm).sum() / max(1, b.sum())), 3), precision=round(float((m & nb).sum() / max(1, m.sum())), 3), ben_px=int(b.sum()), mine_px=int(m.sum()))


def main():
    N = sys.argv[1].upper(); d = os.path.join(HERE, N); J = json.load(open(os.path.join(d, 'lines.json'), encoding='utf8')); H, W, T = J['H'], J['W'], J['tile']
    tiles = [tuple(map(int, t.split(','))) for t in sys.argv[sys.argv.index('--tiles') + 1:] if ',' in t]
    roi = np.zeros((H, W), bool)
    for r, c in tiles: roi[r * T:(r + 1) * T, c * T:(c + 1) * T] = True
    B = json.load(open(R.SP + f'picks22_guided/22-{N}/edges_ben.json', encoding='utf8'))
    fin, _ = SM.editor_lines(N, W, H, json.load(open(R.U + f'{N}_edges.json', encoding='utf8')), B, deck=True)
    ben = mask([l for l in fin if l['kind'] != 'sheet_edge'], H, W)
    C = json.load(open(os.path.join(d, sys.argv[sys.argv.index('--file') + 1] if '--file' in sys.argv else 'edges_claude.json'), encoding='utf8'))
    mine = mask([l for l in C['final'] if l['src'] != 'sheet'], H, W)
    found = mask([l for l in J['lines'] if l['state'] != 'sheet'], H, W)
    print(json.dumps(dict(plate=N, tiles=[f'r{r}_c{c}' for r, c in tiles], claude=pr(mine, ben, roi), found=pr(found, ben, roi))))


if __name__ == '__main__':
    main()
