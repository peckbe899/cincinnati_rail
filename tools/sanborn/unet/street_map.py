"""The street map of a plate: Ben's finished lines, saved as the plate's street sides (17 November 2026).

    cd data/sanborn
    python ../../tools/sanborn/unet/street_map.py N [--tol 1.5] [--edge 60]

Ben, 17 November 2026, on plate 44: "I have given the ground truth for 44" and "Let's save this is the street map".
Reads the plate's lines as the line editor shows them (unet_data/N_edges.json, cleaned by edit_server.clean, plus the
sheet's outline) with Ben's edits applied (picks22_guided/22-N/edges_ben.json): a line he deleted is gone, a line he
moved is where he put it, a line he drew is added, and a line he never touched stands if it was shown to him (on a
printed line, not settled, or sheet edge; the pieces hidden by default are not part of the truth).

Writes streetmap/22-N.json:
  lines      every street side: a, b (plate px), kind (printed | sheet_edge | drawn | no_printed_line | map_edge), name
  blocks     the shapes the lines close into (ends within --tol px count as meeting: "1px on this is a rounding error");
             cut: true when the edge of the map runs along part of it (a block the plate cuts off, carried on elsewhere)
  open_ends  line ends that meet no other line, each marked sheet_edge (within --edge px of the paper's edge) or inside
  decks      the edges of bridge and viaduct decks Ben marked (key D in the line editor, 10 December 2026): a street or
             track on a level above the ground. They are not street sides: they close no block and cut no street, and
             the streets and blocks under a deck are the ground's own lines

Ben, 11 December 2026, on the south edge of 51, which the plate cuts off: "we need another category of the lines to mark
the edge of the plate, which does not correspond to the edge of a road or block". Key 4 in the line editor marks a line
as the edge of the map (verdict "mapedge", kind map_edge here). It closes the block it cuts through, as the plate does
(the block is marked cut), but it is not a printed line, not a street side and not a block side: no street is found
beside it and nothing is taught as a line along it.

Open ends are meant. Ben: "I did not close any streets that continue on other sheets. if we close them, it only makes
it so that the road 'ends' on this sheet. Any road that continues is kept open." The same holds where a street stops at
the creek, the canal or the railway ("Yes, leave open"), and Ludlow's two sides do not line up because it is a viaduct.
Nothing here closes a street. A picture goes to unet_data/N_streetmap.jpg (blocks tinted, open ends ringed).

21 November 2026: the lines as the editor shows them with Ben's edits applied are editor_lines(), one function that
ink_bins.py uses too (a plate without a street map: its block lines are then the networks' lines as Ben sees them in
the editor, with whatever edits he has made). This script does what it did before.
"""
import json, os, sys
import numpy as np
import cv2
from shapely.geometry import LineString, Point
from shapely.ops import unary_union, polygonize_full
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, '..'))
import edit_server as es  # noqa: E402

def arg(name, default):
    return float(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv else default

def editor_lines(N, W, H, edges, ben=None, deck=False):
    """the plate's lines as the line editor shows them (edit_server.clean of `edges`, the plate's N_edges.json, plus the
    sheet's outline) with Ben's edits applied (`ben`, his edges_ben.json, or None): a line he deleted is gone, a line he
    moved is where he put it, a line he drew is added, and a line he never touched stands if it was shown to him (on a
    printed line, not settled, or sheet edge). Returns (lines, sheet): every line as dict(a, b, kind, name, moved) with
    kind printed | sheet_edge | drawn | no_printed_line | map_edge (key 4, verdict "mapedge": the edge of the map, where
    the plate cuts it off; 11 December 2026), and the sheet outline's pieces (edit_server.sheet).
    A line he marked as the edge of a bridge or viaduct deck (key D, "deck": true; 10 December 2026) is neither a block
    nor a street side: it is left out, unless deck=True, when it comes back with kind 'deck'"""
    SH = es.sheet(N, W, H); E = es.clean(edges) + SH; B = ben or dict(lines=[])
    key = lambda a, b: tuple(round(v) for v in a + b); by = {key(l['a0'], l['b0']): l for l in B['lines'] if not l.get('added')}
    KIND = dict(green='printed', orange='printed', sheet='sheet_edge'); L = []
    for e in E:
        s = by.get(key(e['a'], e['b']))
        if s:
            if s.get('verdict') == 'wrong': continue
            L.append(dict(a=s['a'], b=s['b'], kind='map_edge' if s.get('verdict') == 'mapedge' else 'deck' if s.get('deck') else 'no_printed_line' if s.get('verdict') == 'none' else KIND.get(e['state'], 'printed'), name=e.get('name', ''), moved=bool(s.get('moved'))))
        elif e['state'] in KIND: L.append(dict(a=e['a'], b=e['b'], kind=KIND[e['state']], name=e.get('name', ''), moved=False))
    L += [dict(a=l['a'], b=l['b'], kind='map_edge' if l.get('verdict') == 'mapedge' else 'deck' if l.get('deck') else 'no_printed_line' if l.get('verdict') == 'none' else 'drawn', name='', moved=False) for l in B['lines'] if l.get('added') and l.get('verdict') != 'wrong']
    return [l for l in L if np.hypot(l['b'][0] - l['a'][0], l['b'][1] - l['a'][1]) > 0.05 and (deck or l['kind'] != 'deck')], SH

def cut_faces(P, L, tol, min_px=20.0):
    """for each face in P: True when an edge-of-the-map line (kind map_edge) runs along at least min_px of its outline,
    i.e. a block the plate cuts off (11 December 2026)"""
    me = [LineString([l['a'], l['b']]) for l in L if l['kind'] == 'map_edge']
    if not me: return [False] * len(P)
    band = unary_union(me).buffer(tol + 1.0)
    return [p.exterior.intersection(band).length >= min_px for p in P]

def main():
    N = sys.argv[1]; TOL = arg('--tol', 1.5); EDGE = arg('--edge', 60.0)
    bf = f'picks22_guided/22-{N}/edges_ben.json'; B = json.load(open(bf, encoding='utf8'))
    im = cv2.imread(f'cufp/22-{N}.jpg'); H, W = im.shape[:2]
    L, SH = editor_lines(N, W, H, json.load(open(f'unet_data/{N}_edges.json', encoding='utf8')), B, deck=True)
    D = [l for l in L if l['kind'] == 'deck']; L = [l for l in L if l['kind'] != 'deck']   # deck edges: kept apart, never closing a block
    def ext(l):
        a, b = np.array(l['a'], float), np.array(l['b'], float); d = (b - a) / np.hypot(*(b - a)); return LineString([a - d * TOL, b + d * TOL])
    ls = [LineString([l['a'], l['b']]) for l in L]; paper = unary_union([LineString([s['a'], s['b']]) for s in SH])
    P = sorted(polygonize_full(unary_union([ext(l) for l in L]))[0].geoms, key=lambda p: (round(p.centroid.y / 400), p.centroid.x))
    P = [p for p in P if p.area >= 400]   # slivers where three lines cross within the tolerance
    blocks = []; CUT = cut_faces(P, L, TOL)
    for i, p in enumerate(P):
        (cx, cy), (w, h), _ = cv2.minAreaRect(np.array(p.exterior.coords, np.float32))
        blocks.append(dict(id=i + 1, area_px=round(p.area), narrow_px=round(min(w, h)), ring=[[round(x, 1), round(y, 1)] for x, y in p.exterior.coords[:-1]], **({'cut': True} if CUT[i] else {})))
    ends = []
    for i, l in enumerate(L):
        for p in (l['a'], l['b']):
            g = min(o.distance(Point(p)) for j, o in enumerate(ls) if j != i)
            if g > TOL: d = paper.distance(Point(p)); ends.append(dict(at=[round(p[0], 1), round(p[1], 1)], gap_px=round(g, 1), where='sheet_edge' if d <= EDGE else 'inside', paper_edge_px=round(d)))
    kinds = {k: [sum(1 for l in L if l['kind'] == k), round(sum(ls[i].length for i, l in enumerate(L) if l['kind'] == k))] for k in ('printed', 'drawn', 'sheet_edge', 'no_printed_line', 'map_edge')}
    out = dict(plate=N, size=[W, H], source=bf, source_saved_at=B.get('saved_at'), tolerance_px=TOL, sheet_edge_px=EDGE,
               note="Ben's ground truth street sides. Open ends are meant: a street that carries on to another sheet, or stops at the creek, canal or railway, is left open.",
               counts=dict(lines=len(L), length_px=round(sum(l.length for l in ls)), by_kind=kinds, blocks=len(blocks), blocks_cut=sum(CUT), open_ends=len(ends), open_at_sheet_edge=sum(e['where'] == 'sheet_edge' for e in ends), open_inside=sum(e['where'] == 'inside' for e in ends), deck_edges=len(D)),
               lines=[dict(a=[round(v, 1) for v in l['a']], b=[round(v, 1) for v in l['b']], kind=l['kind'], name=l['name']) for l in L], blocks=blocks, open_ends=ends,
               decks=[dict(a=[round(v, 1) for v in l['a']], b=[round(v, 1) for v in l['b']], kind='deck', name=l['name']) for l in D])
    os.makedirs('streetmap', exist_ok=True); f = f'streetmap/22-{N}.json'
    json.dump(out, open(f, 'w', encoding='utf8', newline='\n'), separators=(',', ':')); print(f, json.dumps(out['counts']))
    print('blocks under 60 px across (alleys closed at both ends, or slivers):', [(b['id'], b['narrow_px'], b['area_px']) for b in blocks if b['narrow_px'] < 60])
    sc = 0.25; c = cv2.resize(im, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA); ov = c.copy(); rng = np.random.default_rng(3)
    for p in P: cv2.fillPoly(ov, [(np.array(p.exterior.coords) * sc).astype(np.int32)], tuple(int(v) for v in rng.integers(60, 230, 3)))
    c = (c * 0.5 + ov * 0.5).astype(np.uint8); COL = dict(printed=(0, 90, 0), drawn=(200, 0, 200), sheet_edge=(180, 140, 0), no_printed_line=(255, 90, 0), map_edge=(20, 20, 20))
    for l in L: cv2.line(c, tuple((np.array(l['a']) * sc).astype(int).tolist()), tuple((np.array(l['b']) * sc).astype(int).tolist()), COL[l['kind']], 2, cv2.LINE_AA)
    for l in D: cv2.line(c, tuple((np.array(l['a']) * sc).astype(int).tolist()), tuple((np.array(l['b']) * sc).astype(int).tolist()), (255, 110, 190), 3, cv2.LINE_AA)   # deck edges: violet
    for b, p in zip(blocks, P): q = p.representative_point(); cv2.putText(c, str(b['id']), (int(q.x * sc) - 8, int(q.y * sc) + 5), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 2, cv2.LINE_AA)
    for e in ends: cv2.circle(c, (int(e['at'][0] * sc), int(e['at'][1] * sc)), 8, (200, 120, 0) if e['where'] == 'sheet_edge' else (0, 0, 255), 2)
    cv2.imwrite(f'unet_data/{N}_streetmap.jpg', c, [cv2.IMWRITE_JPEG_QUALITY, 88])

if __name__ == '__main__':
    main()
