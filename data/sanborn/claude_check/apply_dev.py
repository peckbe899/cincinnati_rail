"""Claude's check of plate N, from its verdicts to finished lines (12 December 2026; see render.py).

    python apply.py N [--review] [--tiles r,c ...]

Reads claude_check/N/lines.json (render.py) and claude_check/N/verdicts.json:
    {"wrong": [ids], "none": [ids], "add": [{"tile": "r0_c1", "p": [x, y], "q": [x, y]}, ...]}
  wrong: found lines that are no block or street side (lot lines, numbers, pipes, dimension lines, building lines ...)
  none:  street sides with no printed line under them (kept, marked "no printed line")
  add:   missing sides, drawn in a tile image's own pixels; each is snapped onto the dark ink near it
  Every other found line is kept. Sheet-outline lines are kept as they are.
Then, as Ben finishes a side: pieces of one side are joined into one line (within 2.5 degrees, 6 px across, 80 px
apart), and every end is carried to where it meets a crossing line within REACH px (extended or trimmed), so blocks close.
Writes claude_check/N/edges_claude.json, in the format of edges_ben.json (a0, b0 the found line, a, b where it ends up,
verdict ok / wrong / none, moved, added), never edges_ben.json; and with --review, review tiles of the finished lines
(claude_check/N/review/rR_cC.png, each line numbered by its index in edges_claude.json's "final" list).
"""
import json, os, sys, time
import numpy as np, cv2
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import render as R  # noqa: E402
ANG, OFF, GAP, GAP_INK, INK_SHARE, REACH, SNAP_OFF, SNAP_ANG = 2.5, 6.0, 25.0, 400.0, 0.75, 110.0, 14, 2.0
KEEP_SNAP_OFF, KEEP_SNAP_ANG = 8, 1.0   # a kept found line is moved onto the ink when that lies up to 8 px across
# 12 Dec 2026 (dev): street and alley mouths. Checkers on plates 10, 54A, 58, 66 found sides running straight across
# alley and street mouths: found lines that span a mouth, and pieces joined across one. A mouth is a blank stretch of
# the side (MOUTH_MIN..MOUTH_MAX px, at most BLANK of it dark) with a dark stroke leaving each end on the same side for
# STROKE px (the two sides of the alley or street running into the block). Sides are never joined across one, and a
# finished side that runs over one is split there (its ends at the mouth stay put in the corner step).
MOUTH_MIN, MOUTH_MAX, BLANK, STROKE, STROKE_INK = 12, 250, 0.15, 20, 0.8
CONT = 12.0   # px: a line starting this close to an end, at a small angle, carries the side on round a bend


def unit(a, b):
    d = np.asarray(b, float) - np.asarray(a, float); L = np.hypot(*d); return d / max(L, 1e-9), L


def ink_share(a, b, dark):
    a, b = np.asarray(a, float), np.asarray(b, float); L = np.hypot(*(b - a)); k = max(4, int(L / 3)); H, W = dark.shape
    pts = np.round(a + (b - a) * np.linspace(0, 1, k)[:, None]).astype(int); ok = (pts[:, 0] >= 0) & (pts[:, 0] < W) & (pts[:, 1] >= 0) & (pts[:, 1] < H)
    return float(dark[pts[ok, 1], pts[ok, 0]].mean()) if ok.any() else 0.0


def snap(a, b, dark, off_max=None, ang_max=None):
    """the line near a-b that lies most on dark ink: offsets up to SNAP_OFF px across, turns up to SNAP_ANG degrees"""
    off_max = SNAP_OFF if off_max is None else off_max; ang_max = SNAP_ANG if ang_max is None else ang_max
    a, b = np.asarray(a, float), np.asarray(b, float); u, L = unit(a, b); m = (a + b) / 2; H, W = dark.shape; best = (-1, a, b)
    for da in np.linspace(-ang_max, ang_max, 9):
        t = np.radians(da); v = np.array([u[0] * np.cos(t) - u[1] * np.sin(t), u[0] * np.sin(t) + u[1] * np.cos(t)]); n = np.array([-v[1], v[0]])
        for off in range(-off_max, off_max + 1):
            c = m + n * off; k = max(8, int(L / 3)); pts = np.round(c + v * np.linspace(-L / 2, L / 2, k)[:, None]).astype(int)
            ok = (pts[:, 0] >= 0) & (pts[:, 0] < W) & (pts[:, 1] >= 0) & (pts[:, 1] < H)
            sc = dark[pts[ok, 1], pts[ok, 0]].mean() if ok.any() else 0
            if sc > best[0]: best = (sc, c - v * L / 2, c + v * L / 2)
    return best[1].round(1).tolist(), best[2].round(1).tolist(), round(float(best[0]), 3)


def stroke_side(e, u, n, dark):
    """+1 or -1 when a dark stroke leaves point e across the line (along +n or -n) for STROKE px, within 4 px along u; else 0"""
    for sh in (0, -2, 2, -4, 4):
        p = e + u * sh
        for sg in (1, -1):
            if ink_share(p + n * sg * 3, p + n * sg * STROKE, dark) >= STROKE_INK: return sg
    return 0


def mouth(p, q, dark):
    """is the stretch p..q of a side a street or alley mouth (see MOUTH_MIN)"""
    if '--no-split' in sys.argv: return False
    p, q = np.asarray(p, float), np.asarray(q, float); u, g = unit(p, q)
    if not (MOUTH_MIN <= g <= MOUTH_MAX) or ink_share(p + u * 3, q - u * 3, dark) > BLANK: return False
    n = np.array([-u[1], u[0]]); s0 = stroke_side(p, u, n, dark)
    return s0 != 0 and stroke_side(q, u, n, dark) == s0


def split_mouths(F, dark):
    """split each finished line where it runs over a mouth; the ends made at a mouth are locked (corners leaves them)"""
    out = []; nsplit = 0
    for f in F:
        a, b = np.array(f['a'], float), np.array(f['b'], float); u, L = unit(a, b); H, W = dark.shape
        ts = np.arange(0, int(L) + 1); pts = np.round(a + u * ts[:, None]).astype(int)
        ok = (pts[:, 0] >= 0) & (pts[:, 0] < W) & (pts[:, 1] >= 0) & (pts[:, 1] < H); v = np.ones(len(ts))
        v[ok] = dark[pts[ok, 1], pts[ok, 0]]
        cuts = []; t = 0
        while t < len(v):
            if v[t] == 0:
                t1 = t
                while t1 < len(v) and v[t1] == 0: t1 += 1
                if t > 5 and t1 < len(v) - 5 and mouth(a + u * (t - 2), a + u * (t1 + 1), dark): cuts.append((t - 1, t1))
                t = t1
            else: t += 1
        if not cuts: out.append(dict(f, lock=f.get('lock', [False, False]))); continue
        nsplit += len(cuts); edges = [0.0] + [x for c in cuts for x in c] + [L]
        for k in range(0, len(edges), 2):
            t0, t1 = edges[k], edges[k + 1]
            if t1 - t0 < 10: continue
            piece = dict(f, a=(a + u * t0).round(1).tolist(), b=(a + u * t1).round(1).tolist(), lock=[k > 0, k + 2 < len(edges)])
            if k > 0: piece = dict(piece, src='split', id=f"{f['id']}~{k // 2}", merged=[])
            out.append(piece)
    return out, nsplit


def join(lines, dark):
    """pieces of one side -> one line: groups of lines within ANG degrees and OFF px across that are GAP px apart along,
    or up to GAP_INK px apart where the ink runs through the gap (INK_SHARE of it dark: the printed side goes on)"""
    cos = np.cos(np.radians(ANG)); n = len(lines); parent = list(range(n))
    def f(i):
        while parent[i] != i: parent[i] = parent[parent[i]]; i = parent[i]
        return i
    for i in range(n):
        ai, bi = np.array(lines[i]['a']), np.array(lines[i]['b']); ui, Li = unit(ai, bi); ni = np.array([-ui[1], ui[0]])
        for j in range(i + 1, n):
            aj, bj = np.array(lines[j]['a']), np.array(lines[j]['b']); uj, Lj = unit(aj, bj)
            if abs(ui @ uj) < cos or abs((aj - ai) @ ni) > OFF or abs((bj - ai) @ ni) > OFF: continue
            lo, hi = sorted(((aj - ai) @ ui, (bj - ai) @ ui))
            if lo > Li + 6 and mouth(ai + ui * Li, ai + ui * lo, dark) or hi < -6 and mouth(ai + ui * hi, ai, dark): continue   # never across a mouth
            if lo <= Li + GAP and hi >= -GAP: parent[f(j)] = f(i); continue
            if lo > Li and lo - Li <= GAP_INK and ink_share(ai + ui * Li, ai + ui * lo, dark) >= INK_SHARE: parent[f(j)] = f(i)
            elif hi < 0 and -hi <= GAP_INK and ink_share(ai + ui * hi, ai, dark) >= INK_SHARE: parent[f(j)] = f(i)
    groups = {}
    for i in range(n): groups.setdefault(f(i), []).append(i)
    out = []
    for g in groups.values():
        k = max(g, key=lambda i: np.hypot(*(np.array(lines[i]['b']) - lines[i]['a'])))   # the longest piece carries the side
        a, b = np.array(lines[k]['a'], float), np.array(lines[k]['b'], float); u, _ = unit(a, b); nrm = np.array([-u[1], u[0]])
        ts = [((np.array(lines[i][e]) - a) @ u) for i in g for e in ('a', 'b')]
        out.append(dict(keep=k, merged=[i for i in g if i != k], a=(a + u * min(ts)).tolist(), b=(a + u * max(ts)).tolist()))
    return out


def corners(F, fixed):
    """carry each end of each line in F to the nearest crossing (> 25 degrees) with another line of F or of `fixed`
    (the sheet outline), when that crossing is within REACH px of the end and on (or within REACH of) the other line"""
    allL = [(np.array(l['a'], float), np.array(l['b'], float)) for l in F] + [(np.array(l['a'], float), np.array(l['b'], float)) for l in fixed]
    res = []
    for i, l in enumerate(F):
        a, b = np.array(l['a'], float), np.array(l['b'], float); u, L = unit(a, b); new = [a, b]
        for e, p in ((0, a), (1, b)):
            best = None
            if l.get('lock', [False, False])[e]: continue
            # 12 Dec 2026 (dev): a side that goes on as a curve (another line starts within CONT px of this end, turning
            # less than 25 degrees) keeps its end: the corner step used to carry it past the bend to the next crossing
            # (plate 68 Highland, Glenwood; plate 10 line 130)
            if any(min(np.hypot(*(c - p)), np.hypot(*(d - p))) <= CONT and abs(u @ unit(c, d)[0]) > np.cos(np.radians(25)) and abs(u @ unit(c, d)[0]) < np.cos(np.radians(1.0))
                   for j, (c, d) in enumerate(allL) if j != i): continue
            for j, (c, d) in enumerate(allL):
                if j == i: continue
                v, M = unit(c, d)
                if abs(u @ v) > np.cos(np.radians(25)): continue
                den = u[0] * v[1] - u[1] * v[0]; w = c - a; t = (w[0] * v[1] - w[1] * v[0]) / den; s = (w[0] * u[1] - w[1] * u[0]) / den
                x = a + u * t
                if not (-REACH <= s <= M + REACH): continue
                dist = abs(t - (0 if e == 0 else L))
                if dist > REACH: continue
                if e == 0 and t > L / 2 or e == 1 and t < L / 2: continue   # never past the middle of the line
                if best is None or dist < best[0]: best = (dist, x)
            if best is not None: new[e] = best[1]
        res.append(dict(l, a=np.round(new[0], 1).tolist(), b=np.round(new[1], 1).tolist()))
    return res


def main():
    N = sys.argv[1].upper(); d = os.path.join(HERE, N); J = json.load(open(os.path.join(d, 'lines.json'), encoding='utf8'))
    V = dict(wrong=[], none=[], add=[])   # every N/verdicts*.json (one per checker when several share a plate)
    for fn in sorted(f for f in os.listdir(d) if f.startswith('verdicts') and f.endswith('.json') and '--no-verdicts' not in sys.argv):
        v = json.load(open(os.path.join(d, fn), encoding='utf8'))
        for k in V: V[k] += v.get(k, [])
    T, O = J['tile'], J['out']; s = O / T
    im = cv2.imread(R.SP + f'cufp/22-{N}.jpg'); g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    dark = cv2.dilate((g < 110).astype(np.uint8), np.ones((3, 3), np.uint8)).astype(np.float32)
    L = {l['id']: l for l in J['lines']}; wrong = set(V.get('wrong', [])); none = set(V.get('none', []))
    bad = sorted((wrong | none) - set(L))
    if bad: sys.exit(f'verdicts name lines that do not exist: {bad}')
    sheet = [l for l in J['lines'] if l['state'] == 'sheet']
    work = [dict(src='found', id=l['id'], a=l['a'], b=l['b'], none=l['id'] in none) for l in J['lines'] if l['state'] != 'sheet' and l['id'] not in wrong]
    adds = []
    for k, ad in enumerate(V.get('add', [])):
        r, c = [int(x[1:]) for x in ad['tile'].split('_')]; x0, y0 = c * T, r * T
        p = [x0 + ad['p'][0] / s, y0 + ad['p'][1] / s]; q = [x0 + ad['q'][0] / s, y0 + ad['q'][1] / s]
        La = np.hypot(q[0] - p[0], q[1] - p[1])   # a long add may turn only so far that its ends move 8 px (a checker saw a 9 px drift)
        a, b, sc = (p, q, None) if ad.get('nosnap') else snap(p, q, dark, None, min(SNAP_ANG, float(np.degrees(np.arctan2(16, max(La, 1))))))
        adds.append(dict(src='add', id=f'add{k}', a=a, b=b, ink=sc, none=bool(ad.get('none')))); work.append(adds[-1])
    for w in work:   # Ben moves almost every line he keeps onto the printed line: a kept found line goes onto the ink near it
        if w['src'] == 'found':
            a, b, sc = snap(w['a'], w['b'], dark, KEEP_SNAP_OFF, KEEP_SNAP_ANG)
            if sc > ink_share(w['a'], w['b'], dark) + 0.05: w['a'], w['b'] = a, b
    J2 = join(work, dark); F = []
    for gr in J2:
        w = work[gr['keep']]; F.append(dict(w, a=gr['a'], b=gr['b'], merged=[work[i]['id'] for i in gr['merged']]))
    F = corners(F, sheet)
    # a short piece lying along a longer kept line (within 8 px all along) is a duplicate of it: joined away
    fm = [None] * len(F); keep = []
    order_ = sorted(range(len(F)), key=lambda i: -np.hypot(*(np.array(F[i]['b']) - F[i]['a'])))
    for i in order_:
        a, b = np.array(F[i]['a']), np.array(F[i]['b']); u, Li = unit(a, b); dup = None
        for j in keep:
            c, e = np.array(F[j]['a']), np.array(F[j]['b']); v, Lj = unit(c, e); nv = np.array([-v[1], v[0]])
            if all(abs((x - c) @ nv) <= 8 and -8 <= (x - c) @ v <= Lj + 8 for x in (a, b, (a + b) / 2)): dup = j; break
        if dup is None: keep.append(i)
        else: F[dup]['merged'] = F[dup]['merged'] + [F[i]['id']] + F[i]['merged']
    F = [F[i] for i in sorted(keep)]
    F, nsplit = split_mouths(F, dark); F = corners(F, sheet)
    merged_away = {m for f in F for m in f['merged'] if not str(m).startswith('add')}
    out = []
    for f in F:
        if f['src'] == 'found':
            l = L[f['id']]; out.append(dict(a0=l['a'], b0=l['b'], a=f['a'], b=f['b'], verdict='none' if f['none'] else 'ok', moved=bool(np.abs(np.array(f['a'] + f['b']) - (l['a'] + l['b'])).sum() > 0.5), added=False, src='read', state=l['state'], name=''))
        else: out.append(dict(a0=f['a'], b0=f['b'], a=f['a'], b=f['b'], verdict='none' if f['none'] else 'ok', moved=False, added=True, src='claude' if f['src'] == 'add' else 'claude-split', state='new', name=''))
    for i in sorted(wrong | merged_away):
        l = L[i]; out.append(dict(a0=l['a'], b0=l['b'], a=l['a'], b=l['b'], verdict='wrong', moved=False, added=False, src='read', state=l['state'], name=''))
    res = dict(plate=N, saved_at=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), by='Claude (claude_check/apply.py), not Ben: for his review', lines=out,
               final=[dict(a=f['a'], b=f['b'], src=f['src'], id=f['id']) for f in F] + [dict(a=l['a'], b=l['b'], src='sheet', id=l['id']) for l in sheet],
               counts=dict(found=len(J['lines']), wrong=len(wrong), joined_away=len(merged_away), added=len(adds), final=len(F), split_at_mouths=nsplit, weak_adds=[a['id'] for a in adds if a['ink'] is not None and a['ink'] < 0.5]))
    OUTF = sys.argv[sys.argv.index('--out') + 1] if '--out' in sys.argv else 'edges_claude.json'
    json.dump(res, open(os.path.join(d, OUTF), 'w', encoding='utf8'), indent=0)
    print(N, json.dumps(res['counts']))
    if '--review' in sys.argv:
        os.makedirs(os.path.join(d, 'review'), exist_ok=True)
        want = [tuple(map(int, t.split(','))) for t in sys.argv[sys.argv.index('--tiles') + 1:] if ',' in t] if '--tiles' in sys.argv else [(r, c) for r in range(J['grid'][0]) for c in range(J['grid'][1])]
        for r, c in want:
            x0, y0 = c * T, r * T; crop = im[y0:y0 + T, x0:x0 + T]
            if crop.size == 0: continue
            base = cv2.resize(crop, (int(crop.shape[1] * s), int(crop.shape[0] * s)), interpolation=cv2.INTER_AREA); ov = base.copy(); labels = []
            for i, f in enumerate(res['final']):
                a = (np.array(f['a']) - [x0, y0]) * s; b = (np.array(f['b']) - [x0, y0]) * s
                ok, p, q = cv2.clipLine((0, 0, base.shape[1], base.shape[0]), tuple(np.round(a).astype(int)), tuple(np.round(b).astype(int)))
                if not ok or np.hypot(q[0] - p[0], q[1] - p[1]) < 6: continue
                cv2.line(ov, p, q, (216, 200, 0) if f['src'] == 'sheet' else ((255, 0, 200) if f['src'] == 'add' else (0, 170, 0)), 2)
                m = (np.array(p) + np.array(q)) / 2; dv = np.array(q, float) - p; nv = np.array([-dv[1], dv[0]]) / max(1e-6, np.hypot(*dv)); labels.append((i, tuple(np.round(m + nv * 9).astype(int))))
            outi = cv2.addWeighted(ov, 0.6, base, 0.4, 0)
            for i, (x, y) in labels:
                cv2.putText(outi, str(i), (x - 8, y + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (255, 255, 255), 3, cv2.LINE_AA); cv2.putText(outi, str(i), (x - 8, y + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (200, 0, 200), 1, cv2.LINE_AA)
            cv2.imwrite(os.path.join(d, 'review', f'r{r}_c{c}.png'), outi)


if __name__ == '__main__':
    main()
