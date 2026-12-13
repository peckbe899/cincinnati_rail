"""diff picture of Claude's finished lines against Ben's on a checked plate: red = Ben's not matched, blue = Claude's not matched"""
import json, os, sys
import numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import render as R, street_map as SM, score as S
N, r, c = sys.argv[1].upper(), int(sys.argv[2]), int(sys.argv[3]); d = os.path.join(R.HERE, N)
J = json.load(open(os.path.join(d, 'lines.json'))); H, W, T, O = J['H'], J['W'], J['tile'], J['out']; s = O / T
B = json.load(open(R.SP + f'picks22_guided/22-{N}/edges_ben.json', encoding='utf8'))
fin, _ = SM.editor_lines(N, W, H, json.load(open(R.U + f'{N}_edges.json', encoding='utf8')), B, deck=True)
ben = S.mask([l for l in fin if l['kind'] != 'sheet_edge'], H, W, 3); mine = S.mask([l for l in json.load(open(os.path.join(d, 'edges_claude.json')))['final'] if l['src'] != 'sheet'], H, W, 3)
k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13)); nb = cv2.dilate(ben.astype(np.uint8), k) > 0; nm = cv2.dilate(mine.astype(np.uint8), k) > 0
im = cv2.imread(R.SP + f'cufp/22-{N}.jpg')[r * T:(r + 1) * T, c * T:(c + 1) * T].copy(); y0, x0 = r * T, c * T
sl = (slice(y0, y0 + im.shape[0]), slice(x0, x0 + im.shape[1]))
im[(ben & ~nm)[sl]] = (0, 0, 255); im[(mine & ~nb)[sl]] = (255, 0, 0); im[(ben & nm)[sl]] = (0, 160, 0)
cv2.imwrite(os.path.join(d, f'diff_r{r}_c{c}.png'), cv2.resize(im, (int(im.shape[1] * s), int(im.shape[0] * s)), interpolation=cv2.INTER_AREA))
