"""The line editor: Ben marks up a plate's street edges himself (15 November 2026).

    python tools/sanborn/unet/edit_server.py [PORT]            (default 8770; then open http://localhost:8770)
    python tools/sanborn/unet/edit_server.py [PORT] --remote   (other computers too, behind a key: see "From other computers")

Ben, 15 November 2026: "you need to invent a way for me to edit these lines, because some are correct and some are not
and I cannot markup your current versions." And: "the edges of the sheets themselves are almost always streets."
The page (edit_page.html) shows a plate's scan at full size (tiles cut here on demand) with every edge of its label
(unet_data/N_edges.json, edges.py) and the outline of the sheet itself. Each line can be marked correct, wrong, or
"street side with no printed line" (the sheet's edge); its ends can be dragged; new lines can be drawn. Every change is
saved at once to picks22_guided/22-N/edges_ben.json (only the lines Ben touched, each with its original position), which
make_labels.py reads.
  GET  /                    the page
  GET  /plates              the plates that have an edges file
  GET  /data/N              size, edges, sheet outline, and what Ben has saved
  GET  /tile/N/Z/X/Y.jpg    a 512 px tile of the scan at 1 / 2^Z
  POST /save/N              write edges_ben.json
  GET  /bins/N              the ink bins of the plate (unet_data/N_bins.json, ink_bins.py), or {} if there are none
  GET  /bintile/N/Z/X/Y.png?on=1,4,5   a 512 px see-through tile of the ink in those bins, each in its colour
  POST /saverail/N          write rail_ben.json: the tracks Ben drew (railroad, streetcar), each a line through points
  POST /runbins/N           run ink_bins.py on the plate again (it reads rail_ben.json) and give back what it printed

Ben, 18 November 2026: "i need to tell you where they are, you're missing a lot" (the railroad tracks). The tracks are
kept in their own file, picks22_guided/22-N/rail_ben.json, never in edges_ben.json: that one is the street lines only.

Ben, 10 December 2026, on the bridges of plate 51 and the Ludlow viaduct of 44: a bridge or viaduct "is not technically
part of the blocks and it isn't a part of the streets either". Key D marks a line as the edge of a deck (a street or
track on a level above the ground); it is saved in edges_ben.json as "deck": true on that line. street_map.editor_lines
leaves deck lines out of the street sides (so they never close a block or cut a street) unless asked for them.

Ben, 11 December 2026, on the south edge of 51, which the plate cuts off: "we need another category of the lines to mark
the edge of the plate, which does not correspond to the edge of a road or block". Key 4 marks a line as the edge of the
map: saved as "verdict": "mapedge". street_map.editor_lines gives it kind map_edge: it closes a cut-off block but is no
printed line and no street side.

Ben, 11 December 2026: "separate 'my rail' from found rail" and "separate confirmed/drawn lines (1/pink) from found
lines (green/orange)". The page alone: boxes in the bar for my lines (marked, moved or drawn), found lines (green and
orange, not touched), my rail and found rail (the rules' tracks not checked). Nothing that is saved changes.

Ben, 12 December 2026, on Claude's own checks of the plates (data/sanborn/claude_check/N/edges_claude.json, apply.py):
"Just a starting point for me". A plate with no edges_ben.json opens from Claude's check when there is one (and it was
made from the plate's present lines): Claude's lines come in as the saved state, each with "claude": true, drawn yellow
on the page until Ben moves or marks it. Nothing is written until Ben changes something; his first save writes
edges_ben.json as always (lines he has not touched keep "claude": true there), and from then on his file is what opens.

From other computers. Ben, 21 December 2026: "Can you make changes to the line editor in order to have it be remote
accessible (not just localhost, but able to be accessed and worked on by me using other computers)?" Without --remote
the server listens on this computer only (127.0.0.1) and asks for nothing, as before. With --remote it listens on every
network the computer is on, and every request needs the key (this computer's own too): the page asks for it once per
browser and keeps it as a cookie for a year. The key is in ~/.sanborn_editor_key (made at the first --remote start;
--key-file PATH reads another file; write your own words, 14 characters or more, into the file and restart to change it,
which logs every browser out). Wrong keys are answered one a second, for all comers together, and each is printed with
the address it came from. Plain HTTP: use it on the home network or over a private network such as Tailscale, never
forwarded to the open internet. A POST must come from the editor's own page (header X-Editor, or an Origin that is the
editor's own address), so another web site open in the same browser cannot save into it, and no other site may show the
editor inside its own page. The server answers only to names of this computer (localhost; with --remote also its name,
NAME.local, NAME.<tailnet>.ts.net, any --host NAME, or a bare IP address), so a web site cannot reach it by pointing a
name of its own at this computer (DNS rebinding). A second start on a port that is in use fails at once.
  GET  /login, POST /login  the page that asks for the key (served at / too, until the browser has the cookie)

Two computers on one plate: /data gives a version of edges_ben.json and of rail_ben.json (a hash of the file, or "none"),
and each save names the version it was made from. If the file has changed since (a save from another computer), the
save is not written over it: it goes to edges_ben.conflict_ID.json (rail_ben.conflict_ID.json) beside it, ID being that
page's own, and the page says so. Nothing is lost; reloading the page shows the newer file. A save that names no version
comes from a tab opened before this change: without --remote it is written as before; with --remote it is kept apart in
the same way (such a tab says NOT SAVED; reload it). Tabs open across a restart of the server should be reloaded.
"""
import hashlib, hmac, ipaddress, json, os, re, secrets, shutil, socket, subprocess, sys, threading, time, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import numpy as np
import cv2
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, '..'))
import _ws  # noqa: E402
SP = _ws.DATA; U = SP + 'unet_data/'; T = 512; CACHE = {}; LOCK = threading.RLock()
DRYRUN = os.environ.get('SANBORN_EDIT_DRYRUN') == '1' or '--dry-run' in sys.argv   # a test copy of the server (edit_server.py PORT --dry-run): saves are answered, never written
REMOTE = '--remote' in sys.argv   # other computers may open it: every network, behind the key (see the note above)
KEYFILE = sys.argv[sys.argv.index('--key-file') + 1] if '--key-file' in sys.argv[:-1] else os.path.expanduser('~/.sanborn_editor_key')
HOSTS = [sys.argv[i + 1].lower() for i, a in enumerate(sys.argv[:-1]) if a == '--host']   # more names this computer is reached by
KEY = SESSION = None; COOKIE = 'sanborn_editor'   # the port is added at the start: a cookie is sent to every port of a host
SAVE_LOCK = threading.Lock()   # a save's check of the file's version and its write are one step
LOGIN_LOCK = threading.Lock()   # one try of the key at a time, for all comers: a wrong one holds it for a second

def load_key():
    """the key of --remote: KEYFILE's text, made (14 letters and digits that are easy to tell apart) if there is no file"""
    if not os.path.exists(KEYFILE):
        k = ''.join(secrets.choice('abcdefghjkmnpqrstuvwxyz23456789') for _ in range(14))
        with open(KEYFILE, 'x', encoding='utf8') as f: f.write(k + '\n')
    k = open(KEYFILE, encoding='utf8').read().strip()
    if len(k) < 14: sys.exit(f'the key in {KEYFILE} is shorter than 14 characters: write a longer one, or delete the file to have one made')
    return k

def host_name_ok(h):
    """the Host a request names is this computer: localhost, a bare IP address (a web site's own name is never one), or with
    --remote this computer's name, NAME.local, NAME.<tailnet>.ts.net or a --host name"""
    h = h.lower(); name = h[1:].split(']')[0] if h.startswith('[') else h.rsplit(':', 1)[0] if h.count(':') == 1 else h
    if name in ('localhost', '127.0.0.1', '::1'): return True
    if not REMOTE: return False
    try: ipaddress.ip_address(name); return True
    except ValueError: pass
    me = socket.gethostname().lower()
    return name in HOSTS or name in (me, me + '.local', socket.getfqdn().lower()) or (name.startswith(me + '.') and name.endswith('.ts.net'))

class Server(ThreadingHTTPServer):
    """fails at once if the port is taken: on Windows the default (SO_REUSEADDR) lets a second server take the same port
    beside the first, so a restarted editor could run while the old one still answers some tabs"""
    allow_reuse_address = False
    def server_bind(self):
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'): self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

def ver_of(b):
    """the version of a saved file as the page saw it: a hash of its bytes, or 'none' when there is no file"""
    return 'none' if b is None else hashlib.sha1(b).hexdigest()[:16]

def read_bytes(f):
    with SAVE_LOCK: return open(f, 'rb').read() if os.path.exists(f) else None

LOGIN = '''<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>line editor: key</title>
<style>body{font:16px system-ui,sans-serif;background:#222;color:#eee;display:flex;align-items:center;justify-content:center;height:100vh;margin:0}
form{background:#333;padding:24px 28px;border-radius:8px}input{font:inherit;padding:6px 8px;margin:8px 0;width:16em}button{font:inherit;padding:6px 14px}.bad{color:#ff8080}</style></head>
<body><form method="post" action="/login"><div>Sanborn line editor</div>MSG<input name="key" type="password" autocomplete="current-password" autofocus placeholder="key"><input type="hidden" name="next" id="next" value="NEXT"><br><button>open</button>
<div style="font-size:12px;color:#aaa;margin-top:10px">The key is in .sanborn_editor_key in your user folder on the computer that runs the editor.</div></form>
<script>document.forms[0].onsubmit = () => { if (location.hash) document.getElementById('next').value = location.hash.slice(1); };</script></body></html>'''

def claude_start(n):
    """Claude's check of plate n as a starting state (see the note above), or (None, why)"""
    d = SP + f'claude_check/{n}/'; cf = d + 'edges_claude.json'; lf = d + 'lines.json'; ef = U + f'{n}_edges.json'
    if not os.path.exists(cf): return None, ''
    if os.path.exists(ef) and (not os.path.exists(lf) or os.path.getmtime(ef) > os.path.getmtime(lf)): return None, 'stale'   # the plate's lines were made again since: the check no longer fits them
    c = json.load(open(cf, encoding='utf8'))
    return dict(plate=n, saved_at=c.get('saved_at'), lines=[dict(l, claude=True) for l in c['lines']]), ''

def scan(n, z):
    """one plate's scan is held at a time; the lock stops two requests (a tile of the last plate, the data of the next)
    from clearing it under each other, which dropped the connection and left the page blank"""
    with LOCK: return _scan(n, z)

def _scan(n, z):
    if CACHE.get('n') != n:
        CACHE.clear(); CACHE['n'] = n; CACHE[0] = cv2.imread(SP + f'cufp/22-{n}.jpg')
    if z not in CACHE:
        prev = _scan(n, z - 1); CACHE[z] = cv2.resize(prev, (max(1, prev.shape[1] // 2), max(1, prev.shape[0] // 2)), interpolation=cv2.INTER_AREA)
    return CACHE[z]

BINS = {}

def bins(n, z):
    """the bin of every pixel (ink_bins.py) at 1 / 2^Z; a smaller level keeps a pixel if any of the four under it is ink"""
    with LOCK:
        key = (n, os.path.getmtime(U + f'{n}_bins.png'))   # a new run of ink_bins.py is picked up without a restart
        if BINS.get('n') != key:
            BINS.clear(); BINS['n'] = key; BINS[0] = cv2.imread(U + f'{n}_bins.png', 0)
            BINS['pal'] = np.zeros((256, 4), np.uint8)
            for k, v in json.load(open(U + f'{n}_bins.json', encoding='utf8'))['bins'].items(): BINS['pal'][int(k)] = [v['rgb'][2], v['rgb'][1], v['rgb'][0], 255]
        if z not in BINS:
            q = bins(n, z - 1)[0]; q = np.pad(q, ((0, q.shape[0] % 2), (0, q.shape[1] % 2)))
            BINS[z] = q.reshape(q.shape[0] // 2, 2, q.shape[1] // 2, 2).max(axis=(1, 3))
        return BINS[z], BINS['pal']

def sheet(n, W, H):
    """the sheet's own outline as straight pieces (full-size px): the trimmed paper edge, almost always a street side"""
    a = np.load(SP + f'cufp/{n}/png_alpha_s4.npy').astype(np.float32); m = (a > 0.5).astype(np.uint8)
    sx, sy = W / m.shape[1], H / m.shape[0]; out = []
    for c in cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]:
        if cv2.contourArea(c) < 500: continue
        p = cv2.approxPolyDP(c, 2.0, True)[:, 0, :].astype(float) * [sx, sy]
        for k in range(len(p)):
            q0, q1 = p[k], p[(k + 1) % len(p)]
            if np.hypot(*(q1 - q0)) >= 40: out.append(dict(src='sheet', state='sheet', a=q0.round(1).tolist(), b=q1.round(1).tolist()))
    return out

def clean(edges, ang=2.5, off=5.0, gap=25.0):
    """Ben, 15 November 2026: "why are there so many overlapping and broken lines? it's impossible to build like this."
    The label's edges are stored as working pieces: every street side cut into 120 px pieces, and the same side twice
    where today's block side and a reading both lie on it. Here they become one line per straight run: pieces of the
    same state that lie on one straight line (within `ang` degrees and `off` px) and touch, overlap or are within `gap`
    px of each other are joined into a single line from the first end to the last."""
    out = []; cosang = np.cos(np.radians(ang))
    for state in sorted({e['state'] for e in edges}):
        segs = sorted([e for e in edges if e['state'] == state], key=lambda e: -np.hypot(e['b'][0] - e['a'][0], e['b'][1] - e['a'][1])); tracks = []
        for e in segs:
            a, b = np.array(e['a'], float), np.array(e['b'], float); L = np.hypot(*(b - a))
            if L < 1: continue
            hit = None
            for t in tracks:
                d, p0 = t['d'], t['p']; n = np.array([-d[1], d[0]])
                if abs(((b - a) / L) @ d) < cosang or abs((a - p0) @ n) > off or abs((b - p0) @ n) > off: continue
                lo, hi = sorted(((a - p0) @ d, (b - p0) @ d))
                if any(lo <= i1 + gap and hi >= i0 - gap for i0, i1 in t['iv']): hit = (t, lo, hi); break
            if hit: hit[0]['iv'].append((hit[1], hit[2])); hit[0]['names'].add(e.get('name', '')); hit[0]['src'].add(e['src'])
            else: tracks.append(dict(d=(b - a) / L, p=a, iv=[(0.0, L)], names={e.get('name', '')}, src={e['src']}))
        for t in tracks:
            iv = sorted(t['iv']); runs = [list(iv[0])]
            for i0, i1 in iv[1:]:
                if i0 <= runs[-1][1] + gap: runs[-1][1] = max(runs[-1][1], i1)
                else: runs.append([i0, i1])
            nm = sorted(x for x in t['names'] if x and not x.startswith(('Junction', 'Street between')))
            for i0, i1 in runs:
                if i1 - i0 >= 12: out.append(dict(src='read' if 'read' in t['src'] else sorted(t['src'])[0], state=state, name=nm[0] if nm else '', a=(t['p'] + t['d'] * i0).round(1).tolist(), b=(t['p'] + t['d'] * i1).round(1).tolist()))
    # a line with no printed line under it (blue) or not settled (orange) that lies along a green one says nothing more: drop it
    G = [(np.array(o['a']), np.array(o['b'])) for o in out if o['state'] == 'green']; keep = []
    for o in out:
        if o['state'] in ('blue', 'orange', 'grey'):
            m = (np.array(o['a']) + np.array(o['b'])) / 2; dup = False
            for p0, p1 in G:
                d = p1 - p0; L = np.hypot(*d); t_ = ((m - p0) @ d) / L ** 2
                if 0 <= t_ <= 1 and abs((m - p0) @ np.array([-d[1], d[0]])) / L < off + 2 and abs((np.array(o['b']) - np.array(o['a'])) @ d) / (L * np.hypot(*(np.array(o['b']) - np.array(o['a'])))) > cosang: dup = True; break
            if dup: continue
        keep.append(o)
    return keep

def plates():
    """every plate the editor can open: one with read lines (N_edges.json) or with sorted ink (N_bins.png, run_plates.py), in plate order"""
    s = {f[:-len(e)] for f in os.listdir(U) for e in ('_edges.json', '_bins.png') if f.endswith(e)}
    return sorted((n for n in s if os.path.exists(SP + f'cufp/22-{n}.jpg') and os.path.exists(SP + f'cufp/{n}/png_alpha_s4.npy')), key=lambda n: (int(re.match(r'\d+', n).group()) if re.match(r'\d+', n) else 0, n))

class Hd(BaseHTTPRequestHandler):
    timeout = 30   # a request that stalls half-sent is dropped after 30 s, not held for ever
    def log_message(self, *a): pass
    def send(self, body, ctype, code=200, extra=()):
        self.send_response(code); self.send_header('Content-Type', ctype); self.send_header('Content-Length', str(len(body))); self.send_header('Cache-Control', 'private, max-age=3600' if code == 200 and ctype.startswith('image/') else 'no-store')
        self.send_header('X-Frame-Options', 'DENY'); self.send_header('Content-Security-Policy', "frame-ancestors 'none'")   # no other site shows the editor inside its own page
        for k, v in extra: self.send_header(k, v)
        self.end_headers(); self.wfile.write(body)
    def host_ok(self):
        """the request names this computer (host_name_ok): a web page that points a name of its own at this computer (DNS
        rebinding) is turned away"""
        return host_name_ok(self.headers.get('Host') or '')
    def same_site(self):
        """a POST from the editor's own page: it sends X-Editor (another site cannot without the server's leave), and a page
        loaded before that header existed is known by its Origin, which a browser always sends with a POST"""
        if self.headers.get('X-Editor') == '1': return True
        o = self.headers.get('Origin')
        return bool(o) and urllib.parse.urlsplit(o).netloc.lower() == (self.headers.get('Host') or '').lower()
    def authed(self):
        """without --remote every request is let in (this computer only); with it, only a browser that has the key's cookie"""
        if not REMOTE: return True
        for part in (self.headers.get('Cookie') or '').split(';'):
            k, _, v = part.strip().partition('=')
            if k == COOKIE and hmac.compare_digest(v.encode('utf8', 'replace'), SESSION.encode()): return True
        return False
    def login_page(self, msg='', code=200, nxt=''):   # nxt: the plate asked for, kept through a wrong try (letters and digits only)
        return self.send(LOGIN.replace('MSG', msg).replace('NEXT', nxt).encode(), 'text/html; charset=utf-8', code)
    def do_GET(self):
        p = self.path.split('?')[0]
        if not self.host_ok(): return self.send(NOT_HOST, 'text/plain', 403)
        if p == '/login': return self.login_page()
        if not self.authed():
            if p == '/': return self.login_page()
            return self.send(b'{"error": "login"}', 'application/json', 401)
        if p == '/': return self.send(open(os.path.join(HERE, 'edit_page.html'), 'rb').read(), 'text/html; charset=utf-8')
        if p == '/plates':
            return self.send(json.dumps(plates()).encode(), 'application/json')
        if p == '/railstate':   # how far Ben's rail check of each plate is: done (he ticked that his tracks are all the rail), begun, or nothing
            st = {}
            for n in plates():
                rf = SP + f'picks22_guided/22-{n}/rail_ben.json'
                if os.path.exists(rf): st[n] = 'done' if json.load(open(rf, encoding='utf8')).get('complete') else 'begun'
            return self.send(json.dumps(st).encode(), 'application/json')
        m = re.fullmatch(r'/data/([0-9A-Za-z]+)', p)
        if m:
            n = m.group(1); im = scan(n, 0); H, W = im.shape[:2]; bf = SP + f'picks22_guided/22-{n}/edges_ben.json'
            rf = SP + f'picks22_guided/22-{n}/rail_ben.json'
            ef = U + f'{n}_edges.json'; rr = U + f'{n}_rail_rule.json'   # a plate that was never placed has no read lines: only the sheet's outline
            bb, rb = read_bytes(bf), read_bytes(rf)   # each read once: what the page gets and the version it saves against are the same file
            d = dict(plate=n, W=W, H=H, edges=(clean(json.load(open(ef, encoding='utf8'))) if os.path.exists(ef) else []) + sheet(n, W, H), rail_rule=json.load(open(rr, encoding='utf8')) if os.path.exists(rr) else None, saved=json.loads(bb.decode('utf8')) if bb is not None else None,
                     rail=json.loads(rb.decode('utf8')) if rb is not None else None, ver=ver_of(bb), rver=ver_of(rb))
            if d['saved'] is None:   # no check of Ben's yet: start from Claude's, if there is one that fits
                st, why = claude_start(n); d['saved'] = st; d['start'] = 'claude' if st else ('claude_stale' if why else None)
            return self.send(json.dumps(d).encode(), 'application/json')
        m = re.fullmatch(r'/bins/([0-9A-Za-z]+)', p)
        if m:
            bf = U + f'{m.group(1)}_bins.json'
            return self.send(open(bf, 'rb').read() if os.path.exists(bf) and os.path.exists(bf[:-4] + 'png') else b'{}', 'application/json')
        m = re.fullmatch(r'/bintile/([0-9A-Za-z]+)/(\d)/(\d+)/(\d+)\.png', p)
        if m:
            n, z, x, y = m.group(1), *map(int, m.groups()[1:]); cm, pal = bins(n, z); t = cm[y * T:(y + 1) * T, x * T:(x + 1) * T]
            if t.size == 0: return self.send(b'', 'text/plain', 404)
            q = self.path.split('on=')[1].split('&')[0] if 'on=' in self.path else ''; on = np.zeros(256, bool); on[[int(v) for v in q.split(',') if v.isdigit()]] = True; on[0] = False
            return self.send(cv2.imencode('.png', (pal * on[:, None])[t])[1].tobytes(), 'image/png')
        m = re.fullmatch(r'/tile/([0-9A-Za-z]+)/(\d)/(\d+)/(\d+)\.jpg', p)
        if m:
            n, z, x, y = m.group(1), *map(int, m.groups()[1:]); im = scan(n, z); t = im[y * T:(y + 1) * T, x * T:(x + 1) * T]
            if t.size == 0: return self.send(b'', 'text/plain', 404)
            return self.send(cv2.imencode('.jpg', t, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes(), 'image/jpeg')
        self.send(b'not found', 'text/plain', 404)
    def do_POST(self):
        # The refusals below are plain text, not JSON: a tab opened before 21 December 2026 reads any JSON answer as "saved",
        # but plain text makes it say NOT SAVED and keep its warning on closing.
        if not self.host_ok(): return self.send(NOT_HOST, 'text/plain', 403)
        cl = self.headers.get('Content-Length') or '0'
        size = int(cl) if cl.strip().isdigit() else -1   # a negative or odd length would make the read run to the end of the connection
        if self.path == '/login':
            if not 0 <= size <= 4096: return self.send(b'bad length', 'text/plain', 413)
            form = urllib.parse.parse_qs(self.rfile.read(size).decode('utf8', 'replace')); k = (form.get('key') or [''])[0].strip()
            nxt = re.sub(r'[^0-9A-Za-z]', '', (form.get('next') or [''])[0])[:16]   # the plate the address asked for (/#53)
            if not REMOTE: return self.send(b'', 'text/plain', 303, [('Location', '/' + ('#' + nxt if nxt else ''))])
            with LOGIN_LOCK:   # tries queue here, from every connection: a wrong key holds the lock for its second
                ok = hmac.compare_digest(k.encode('utf8'), KEY.encode('utf8'))
                if not ok:
                    print(time.strftime('%Y-%m-%d %H:%M:%S'), 'a wrong key from', self.client_address[0], flush=True); time.sleep(1.0)
            if ok: return self.send(b'', 'text/plain', 303, [('Set-Cookie', f'{COOKIE}={SESSION}; Path=/; HttpOnly; SameSite=Lax; Max-Age=31536000'), ('Location', '/' + ('#' + nxt if nxt else ''))])
            return self.login_page('<div class="bad">That is not the key.</div>', 401, nxt)
        if not self.authed(): return self.send(b'NOT SAVED: log in again', 'text/plain', 401)   # before the body is read
        if not self.same_site(): return self.send(b'NOT SAVED: only the editor page saves', 'text/plain', 403)
        if not 0 <= size <= 64 << 20: return self.send(b'NOT SAVED: bad length', 'text/plain', 413)
        body = self.rfile.read(size)
        m = re.fullmatch(r'/saverail/([0-9A-Za-z]+)', self.path)
        if m:
            d = json.loads(body.decode('utf8')); n = m.group(1); tr = []
            for t in d.get('tracks', []):
                pts = [[round(float(p[0]), 1), round(float(p[1]), 1)] for p in t.get('pts', [])]
                if t.get('kind') in ('railroad', 'streetcar') and len(pts) >= 2: tr.append(dict(kind=t['kind'], pts=pts, **({'src': 'rule'} if t.get('src') == 'rule' else {})))   # src rule: found by the rules, not yet checked by Ben
            f = SP + f'picks22_guided/22-{n}/rail_ben.json'
            with SAVE_LOCK:
                cur = open(f, 'rb').read() if os.path.exists(f) else None; oldj = json.loads(cur.decode('utf8')) if cur else {}
                done = bool(d['complete']) if 'complete' in d else bool(oldj.get('complete'))   # complete: these tracks are all the rail on the plate (ink_bins.py)
                out = dict(plate=n, saved_at=d.get('saved_at'), note='tracks drawn by Ben in the line editor; full-size px of the scan', complete=done, tracks=tr)
                if ('base' in d and d['base'] != ver_of(cur)) or ('base' not in d and REMOTE):   # changed by another computer since this page loaded it (or, with --remote, a tab from before versions)
                    g = self.conflict(f, d, out, lambda o, h: json.dump(o, h, indent=None, separators=(',', ':')))
                    res = (409, dict(ok=False, conflict=True, kept=g, tracks=len(tr)))
                elif DRYRUN: res = (200, dict(ok=True, tracks=len(tr), dryrun=True, rver=ver_of(cur)))
                else:
                    os.makedirs(os.path.dirname(f), exist_ok=True)
                    if oldj:   # a save that drops many tracks at once: the old file is copied apart first, so nothing Ben drew is lost to a slip
                        old = oldj.get('tracks', [])   # (a copy, not a move: if the write below fails, rail_ben.json is still there)
                        if len(old) >= 4 and len(tr) < len(old) / 2: shutil.copy2(f, f[:-5] + time.strftime('.before_%Y%m%d_%H%M%S.json'))
                    with open(f + '.tmp', 'w', encoding='utf8', newline='\n') as h: json.dump(out, h, indent=None, separators=(',', ':'))
                    os.replace(f + '.tmp', f); res = (200, dict(ok=True, tracks=len(tr), rver=ver_of(open(f, 'rb').read())))
            if res[0] == 409 and 'base' not in d: return self.send(f'NOT SAVED: reload this page. Kept apart in {res[1]["kept"]}'.encode(), 'text/plain', 409)
            return self.send(json.dumps(res[1]).encode(), 'application/json', res[0])
        m = re.fullmatch(r'/runbins/([0-9A-Za-z]+)', self.path)
        if m:
            r = subprocess.run([sys.executable, os.path.join(HERE, 'ink_bins.py'), m.group(1)], cwd=SP, capture_output=True, text=True, encoding='utf8', errors='replace')
            return self.send(json.dumps(dict(ok=r.returncode == 0, out=(r.stdout + r.stderr)[-4000:])).encode(), 'application/json')
        m = re.fullmatch(r'/save/([0-9A-Za-z]+)', self.path)
        if not m: return self.send(b'not found', 'text/plain', 404)
        d = json.loads(body.decode('utf8')); n = m.group(1); base = d.pop('base', None); cid = d.pop('client', '')
        f = SP + f'picks22_guided/22-{n}/edges_ben.json'
        with SAVE_LOCK:
            cur = open(f, 'rb').read() if os.path.exists(f) else None
            if (base is not None and base != ver_of(cur)) or (base is None and REMOTE):   # changed by another computer since this page loaded it (or, with --remote, a tab from before versions)
                g = self.conflict(f, dict(client=cid), d, lambda o, h: json.dump(o, h, indent=1))
                res = (409, dict(ok=False, conflict=True, kept=g, lines=len(d.get('lines', []))))
            elif DRYRUN: res = (200, dict(ok=True, lines=len(d.get('lines', [])), dryrun=True, ver=ver_of(cur)))
            else:
                os.makedirs(os.path.dirname(f), exist_ok=True)
                with open(f + '.tmp', 'w', encoding='utf8', newline='\n') as h: json.dump(d, h, indent=1)
                os.replace(f + '.tmp', f); res = (200, dict(ok=True, lines=len(d.get('lines', [])), ver=ver_of(open(f, 'rb').read())))
        if res[0] == 409 and base is None: return self.send(f'NOT SAVED: reload this page. Kept apart in {res[1]["kept"]}'.encode(), 'text/plain', 409)
        self.send(json.dumps(res[1]).encode(), 'application/json', res[0])
    def conflict(self, f, d, out, dump):
        """a save made from an older version of f: kept beside it (one file per page, the page's latest), never over it"""
        cid = re.sub(r'[^0-9A-Za-z]', '', str(d.get('client', '')))[:24] or time.strftime('%Y%m%d_%H%M%S')
        g = f[:-5] + f'.conflict_{cid}.json'
        if DRYRUN: return os.path.basename(g) + ' (dry run: not written)'
        os.makedirs(os.path.dirname(g), exist_ok=True)
        with open(g + '.tmp', 'w', encoding='utf8', newline='\n') as h: dump(out, h)
        os.replace(g + '.tmp', g); return os.path.basename(g)

def addresses():
    """this computer's IPv4 addresses other computers may reach it on (home network, Tailscale ...)"""
    try: return sorted({a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)} - {'127.0.0.1'})
    except OSError: return []

NOT_HOST = b'This editor answers only to names of its own computer (start it with --remote for other computers, and --host NAME for another name)'

if __name__ == '__main__':
    port = next((int(a) for a in sys.argv[1:] if a.isdigit()), 8770); COOKIE = f'sanborn_editor_{port}'
    bind = sys.argv[sys.argv.index('--bind') + 1] if REMOTE and '--bind' in sys.argv[:-1] else '0.0.0.0' if REMOTE else '127.0.0.1'   # --bind ADDR: one network only (its address, e.g. Tailscale's)
    if REMOTE: KEY = load_key(); SESSION = hmac.new(KEY.encode('utf8'), b'sanborn line editor session', 'sha256').hexdigest()
    try: srv = Server((bind, port), Hd)
    except OSError as e: sys.exit(f'port {port} is in use (is the editor already running? stop it first): {e}')
    if REMOTE:
        print(f'line editor for other computers too, on port {port}' + (' (dry run: nothing is saved)' if DRYRUN else '') + ':', flush=True)
        for a in [socket.gethostname()] + addresses(): print(f'    http://{a}:{port}', flush=True)
        print(f'the key is in {KEYFILE}. Reload any editor tab that was open before this start.', flush=True)
    else: print(f'line editor on http://localhost:{port}' + (' (dry run: nothing is saved)' if DRYRUN else ''), flush=True)
    srv.serve_forever()
