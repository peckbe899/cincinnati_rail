"""Claude's own check of a plate's found lines (Ben, 12 December 2026: "can you try your own hand at a few plates like
3, 4, 8A, 10, 54A, etc."). This script only draws: tiles of the scan with the line editor's found lines on them, each
numbered, for Claude to judge by eye. Nothing here writes Ben's files.

    python render.py N [--tile 1600] [--out 1100] [--tiles r,c r,c ...] [--truth]
-> claude_check/N/tiles/rR_cC.png and claude_check/N/lines.json (id, a, b, state, tiles)
--truth (a plate Ben has checked): lines.json also gets Ben's verdict per line, for the agreement test.
"""
import json, os, sys
import numpy as np, cv2
HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path.insert(0, os.path.join(REPO, 'tools', 'sanborn', 'unet')); sys.path.insert(0, os.path.join(REPO, 'tools', 'sanborn'))
import edit_server as ES  # noqa: E402
SP = ES.SP; U = ES.U
COL = dict(green=(0, 170, 0), orange=(0, 140, 255), sheet=(216, 200, 0), grey=(150, 150, 150), blue=(255, 108, 42))


def arg(k, d):
    return sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d


def found_lines(N):
    im = cv2.imread(SP + f'cufp/22-{N}.jpg'); H, W = im.shape[:2]
    E = ES.clean(json.load(open(U + f'{N}_edges.json', encoding='utf8'))) + ES.sheet(N, W, H)
    return im, [dict(id=i, a=[round(v, 1) for v in e['a']], b=[round(v, 1) for v in e['b']], state=e['state']) for i, e in enumerate(E)]


def truth(N, L, W, H):
    import street_map as SM
    bf = SP + f'picks22_guided/22-{N}/edges_ben.json'; B = json.load(open(bf, encoding='utf8'))
    key = lambda a, b: tuple(round(v) for v in a + b); by = {key(l['a0'], l['b0']): l for l in B['lines'] if not l.get('added')}
    final, _ = SM.editor_lines(N, W, H, json.load(open(U + f'{N}_edges.json', encoding='utf8')), B, deck=True)
    fm = np.zeros((H, W), np.uint8)
    for f in final: cv2.line(fm, tuple(np.round(f['a']).astype(int)), tuple(np.round(f['b']).astype(int)), 255, 1)
    near = cv2.dilate(fm, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13))) > 0   # within 6 px of a final line
    for l in L:
        s = by.get(key(l['a'], l['b']))
        v = 'untouched' if s is None else ('deck' if s.get('deck') else (s.get('verdict') or ('moved' if s.get('moved') else 'none?')))
        if v == 'ok' and s.get('moved'): v = 'ok_moved'
        if v == 'wrong':   # duplicate of a line he kept or drew (>= 60% of its points within 6 px of one) or false
            a, b = np.array(l['a']), np.array(l['b']); n = max(2, int(np.hypot(*(b - a)) / 4))
            pts = np.round(a + (b - a) * np.linspace(0, 1, n)[:, None]).astype(int)
            pts = pts[(pts[:, 0] >= 0) & (pts[:, 0] < W) & (pts[:, 1] >= 0) & (pts[:, 1] < H)]
            v = 'wrong_dup' if len(pts) and near[pts[:, 1], pts[:, 0]].mean() >= 0.6 else 'wrong_false'
        l['ben'] = v
    added = [l for l in B['lines'] if l.get('added') and l.get('verdict') != 'wrong']
    return [dict(a=l['a'], b=l['b'], verdict=l.get('verdict')) for l in added]


def main():
    N = sys.argv[1].upper(); T = int(arg('--tile', 1600)); O = int(arg('--out', 1100)); s = O / T
    im, L = found_lines(N); H, W = im.shape[:2]; d = os.path.join(HERE, N); os.makedirs(os.path.join(d, 'tiles'), exist_ok=True)
    added = truth(N, L, W, H) if '--truth' in sys.argv else None
    nr, nc = int(np.ceil(H / T)), int(np.ceil(W / T))
    want = [tuple(map(int, t.split(','))) for t in sys.argv[sys.argv.index('--tiles') + 1:] if ',' in t] if '--tiles' in sys.argv else [(r, c) for r in range(nr) for c in range(nc)]
    for l in L: l['tiles'] = []
    for r, c in want:
        x0, y0 = c * T, r * T; crop = im[y0:y0 + T, x0:x0 + T]
        if crop.size == 0: continue
        base = cv2.resize(crop, (int(crop.shape[1] * s), int(crop.shape[0] * s)), interpolation=cv2.INTER_AREA); ov = base.copy(); labels = []
        for l in L:
            a = (np.array(l['a']) - [x0, y0]) * s; b = (np.array(l['b']) - [x0, y0]) * s
            ok, p, q = cv2.clipLine((0, 0, base.shape[1], base.shape[0]), tuple(np.round(a).astype(int)), tuple(np.round(b).astype(int)))
            if not ok or np.hypot(q[0] - p[0], q[1] - p[1]) < 6: continue
            cv2.line(ov, p, q, COL.get(l['state'], (255, 0, 255)), 2); l['tiles'].append(f'r{r}_c{c}')
            m = (np.array(p) + np.array(q)) / 2; dv = np.array(q, float) - p; nv = np.array([-dv[1], dv[0]]) / max(1e-6, np.hypot(*dv))
            labels.append((l['id'], tuple(np.round(m + nv * 9).astype(int))))
        out = cv2.addWeighted(ov, 0.55, base, 0.45, 0)
        for i, (x, y) in labels:
            cv2.putText(out, str(i), (x - 8, y + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (255, 255, 255), 3, cv2.LINE_AA)
            cv2.putText(out, str(i), (x - 8, y + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (200, 0, 200), 1, cv2.LINE_AA)
        cv2.imwrite(os.path.join(d, 'tiles', f'r{r}_c{c}.png'), out)
    json.dump(dict(plate=N, W=W, H=H, tile=T, out=O, grid=[nr, nc], lines=L, **({'ben_added': added} if added is not None else {})), open(os.path.join(d, 'lines.json'), 'w', encoding='utf8'), indent=0)
    print(N, f'{len(L)} lines, grid {nr}x{nc}, tiles drawn {len(want)}')


if __name__ == '__main__':
    main()
