"""Tests of edit_server.py's --remote mode and its save guard, on a throwaway data folder (never Ben's files).
    python test_remote.py PATH_TO_edit_server.py"""
import importlib.util, json, os, sys, tempfile, threading, time, http.client, urllib.parse
from http.server import ThreadingHTTPServer

src = sys.argv[1]
sys.argv = [src]   # no --dry-run, no --remote from the command line: set below
spec = importlib.util.spec_from_file_location('es', src); es = importlib.util.module_from_spec(spec); spec.loader.exec_module(es)
tmp = tempfile.mkdtemp(prefix='edtest_'); es.SP = tmp + '/'; es.U = tmp + '/unet_data/'; os.makedirs(es.U)
real = os.path.normcase(os.path.abspath(os.path.join(os.path.dirname(src), '..', '..', '..', 'data', 'sanborn')))
assert not os.path.normcase(es.SP).startswith(real), 'test data folder must not be the real one'
fails = []
def check(name, ok, info=''):
    print(('PASS ' if ok else 'FAIL ') + name + ('' if ok else f'   {info}')); (None if ok else fails.append(name))

def serve(remote, dry=False):
    es.REMOTE = remote; es.DRYRUN = dry
    if remote:
        kf = tmp + '/key.txt'; es.KEYFILE = kf
        if os.path.exists(kf): os.remove(kf)
        es.KEY = es.load_key(); es.SESSION = es.hmac.new(es.KEY.encode(), b'sanborn line editor session', 'sha256').hexdigest()
    s = ThreadingHTTPServer(('127.0.0.1', 0), es.Hd); threading.Thread(target=s.serve_forever, daemon=True).start(); return s

def req(port, method, path, body=None, headers=None, host=None):
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
    h = dict(headers or {});
    if host: c.putrequest(method, path, skip_host=True); c.putheader('Host', host)
    else: c.putrequest(method, path)
    b = body.encode() if isinstance(body, str) else body
    for k, v in h.items(): c.putheader(k, v)
    if b is not None: c.putheader('Content-Length', str(len(b)))
    c.endheaders(b); r = c.getresponse(); data = r.read(); c.close()
    return r.status, dict(r.getheaders()), data

# ---------- remote mode: the key ----------
s = serve(True); P = s.server_address[1]
key = open(tmp + '/key.txt', encoding='utf8').read().strip()
check('key file made, 14 characters', len(key) == 14)
st, h, b = req(P, 'GET', '/'); check('GET / without cookie gives the key page', st == 200 and b'name="key"' in b, (st, b[:80]))
st, h, b = req(P, 'GET', '/plates'); check('GET /plates without cookie: 401', st == 401, st)
st, h, b = req(P, 'GET', '/tile/5/0/0/0.jpg'); check('GET a tile without cookie: 401', st == 401, st)
st, h, b = req(P, 'POST', '/save/5', '{"lines":[]}', {'X-Editor': '1'}); check('POST /save without cookie: 401, nothing written', st == 401 and not os.path.exists(tmp + '/picks22_guided/22-5/edges_ben.json'), st)
st, h, b = req(P, 'POST', '/save/5', '{"lines":[]}', {'X-Editor': '1', 'Cookie': 'sanborn_editor=' + 'f' * 64}); check('POST /save with a forged cookie: 401', st == 401, st)
t0 = time.time(); st, h, b = req(P, 'POST', '/login', 'key=wrongwrong&next=53', {'Content-Type': 'application/x-www-form-urlencoded'})
check('wrong key: 401 after a pause, no cookie', st == 401 and 'Set-Cookie' not in h and time.time() - t0 >= 0.9, (st, h))
st, h, b = req(P, 'POST', '/login', 'key=' + urllib.parse.quote(key) + '&next=53%3Cscript%3E', {'Content-Type': 'application/x-www-form-urlencoded'})
ck = h.get('Set-Cookie', '')
check('right key: 303 to /#53script with the cookie', st == 303 and h.get('Location') == '/#53script' and 'HttpOnly' in ck and 'SameSite=Lax' in ck, (st, h))
cookie = ck.split(';')[0]
st, h, b = req(P, 'GET', '/plates', headers={'Cookie': cookie}); check('GET /plates with cookie: 200', st == 200, (st, b[:100]))
st, h, b = req(P, 'POST', '/login', 'key=' + 'x' * 5000, {'Content-Type': 'application/x-www-form-urlencoded'}); check('a login body over 4 KB: 413', st == 413, st)
st, h, b = req(P, 'POST', '/save/5', 'x', {'Cookie': cookie, 'Content-Length': '999999999999'}) if False else (None, None, None)

# ---------- saves only from the page ----------
f = tmp + '/picks22_guided/22-5/edges_ben.json'
st, h, b = req(P, 'POST', '/save/5', '{"lines":[1]}', {'Cookie': cookie}); check('save with no X-Editor and no Origin: 403', st == 403 and not os.path.exists(f), st)
st, h, b = req(P, 'POST', '/save/5', '{"lines":[1]}', {'Cookie': cookie, 'Origin': 'http://evil.example'}); check('save from another site\'s Origin: 403', st == 403 and not os.path.exists(f), st)
st, h, b = req(P, 'POST', '/save/5', '{"plate":"5","lines":[1]}', {'Cookie': cookie, 'Origin': f'http://127.0.0.1:{P}'})
check('remote: a save with no version (a tab from before the change): kept apart, plain-text 409, file not written', st == 409 and h.get('Content-Type') == 'text/plain' and not os.path.exists(f) and any(x.startswith('edges_ben.conflict_') for x in os.listdir(tmp + '/picks22_guided/22-5')), (st, h.get('Content-Type'), b))
for x in os.listdir(tmp + '/picks22_guided/22-5'): os.remove(tmp + '/picks22_guided/22-5/' + x)

# ---------- the version guard ----------
st, h, b = req(P, 'POST', '/save/5', json.dumps(dict(plate='5', lines=[1], base='none', client='aaa')), {'Cookie': cookie, 'X-Editor': '1'}); r = json.loads(b)
v1 = r.get('ver'); saved = json.load(open(f, encoding='utf8'))
check('first save from "none": written, gives a version, base and client left out of the file', st == 200 and v1 and 'base' not in saved and 'client' not in saved and saved['lines'] == [1], (st, r, saved))
st, h, b = req(P, 'POST', '/save/5', json.dumps(dict(plate='5', lines=[1, 2], base=v1, client='aaa')), {'Cookie': cookie, 'X-Editor': '1'}); r = json.loads(b); v2 = r.get('ver')
check('next save from the version it was given: written, new version', st == 200 and v2 and v2 != v1 and json.load(open(f, encoding='utf8'))['lines'] == [1, 2], (st, r))
st, h, b = req(P, 'POST', '/save/5', json.dumps(dict(plate='5', lines=[9], base=v1, client='bbb')), {'Cookie': cookie, 'X-Editor': '1'}); r = json.loads(b)
cf = tmp + '/picks22_guided/22-5/edges_ben.conflict_bbb.json'
check('save from an old version (another computer): 409, file untouched, kept apart', st == 409 and r.get('kept') == 'edges_ben.conflict_bbb.json' and json.load(open(f, encoding='utf8'))['lines'] == [1, 2] and json.load(open(cf, encoding='utf8'))['lines'] == [9], (st, r))
st, h, b = req(P, 'POST', '/save/5', json.dumps(dict(plate='5', lines=[9, 10], base=v1, client='bbb')), {'Cookie': cookie, 'X-Editor': '1'})
check('the stale page saves again: its one conflict file holds the latest', st == 409 and json.load(open(cf, encoding='utf8'))['lines'] == [9, 10] and json.load(open(f, encoding='utf8'))['lines'] == [1, 2], st)
st, h, b = req(P, 'POST', '/save/5', json.dumps(dict(plate='5', lines=[7], base='none', client='../../x')), {'Cookie': cookie, 'X-Editor': '1'}); r = json.loads(b)
check('a client id with path characters is cleaned', st == 409 and r.get('kept') == 'edges_ben.conflict_x.json', r)
st, h, b = req(P, 'POST', '/save/5', json.dumps(dict(plate='5', lines=[3], base=json.loads(req(P, 'POST', '/save/5', json.dumps(dict(plate='5', lines=[3], base=v2, client='aaa')), {'Cookie': cookie, 'X-Editor': '1'})[2])['ver'], client='aaa')), {'Cookie': cookie, 'X-Editor': '1'})
check('a save from the version just given back is written', st == 200 and json.load(open(f, encoding='utf8'))['lines'] == [3], (st, b))
st, h, b = req(P, 'POST', '/save/..%2F..%2Fx', '{}', {'Cookie': cookie, 'X-Editor': '1'}); check('a plate name with path characters: 404', st == 404, st)

# ---------- review fixes (21 Dec): lengths, throttle, host names, frames ----------
for cl in ('-1', 'abc', ' -5', '1e3'):
    c = http.client.HTTPConnection('127.0.0.1', P, timeout=5); c.putrequest('POST', '/login'); c.putheader('Content-Length', cl); c.putheader('Content-Type', 'application/x-www-form-urlencoded'); c.endheaders(b'key=' + key.encode())
    r = c.getresponse(); check(f'login with Content-Length {cl!r}: 413, no cookie', r.status == 413 and not r.getheader('Set-Cookie'), r.status); r.read(); c.close()
c = http.client.HTTPConnection('127.0.0.1', P, timeout=5); c.putrequest('POST', '/save/5'); c.putheader('Content-Length', '-1'); c.putheader('Cookie', cookie); c.putheader('X-Editor', '1'); c.endheaders(b'{}')
r = c.getresponse(); check('save with Content-Length -1: 413', r.status == 413, r.status); r.read(); c.close()
t0 = time.time(); ths = [threading.Thread(target=req, args=(P, 'POST', '/login', 'key=bad' + str(i), {'Content-Type': 'application/x-www-form-urlencoded'})) for i in range(4)]
[t.start() for t in ths]; [t.join() for t in ths]
check('4 wrong keys at once take 4 s (one try a second for all comers)', time.time() - t0 >= 3.9, round(time.time() - t0, 2))
for host, want in (('evil.example:%d' % P, 403), ('127.0.0.1:%d' % P, 200), ('192.168.0.99:%d' % P, 200), ('[::1]:%d' % P, 200), (es.socket.gethostname() + ':%d' % P, 200), (es.socket.gethostname().lower() + '.tail1234.ts.net:%d' % P, 200), (es.socket.gethostname() + '.evil.com:%d' % P, 403), ('localhost', 200)):
    st, h, b = req(P, 'GET', '/plates', headers={'Cookie': cookie}, host=host); check(f'remote: Host {host} -> {want}', st == want, st)
st, h, b = req(P, 'POST', '/login', 'key=' + key, {'Content-Type': 'application/x-www-form-urlencoded'}, host='evil.example:%d' % P); check('remote: a login sent to another name (DNS rebinding): 403, no cookie', st == 403 and 'Set-Cookie' not in h, st)
st, h, b = req(P, 'GET', '/', headers={'Cookie': cookie}); check('every page says no to frames', h.get('X-Frame-Options') == 'DENY' and "frame-ancestors 'none'" in h.get('Content-Security-Policy', ''), h)
st, h, b = req(P, 'POST', '/save/5', '{}', {'Cookie': 'x=1', 'X-Editor': '1'}); check('a save without the cookie: 401 in plain text (an old tab says NOT SAVED)', st == 401 and h.get('Content-Type') == 'text/plain', (st, h.get('Content-Type')))
st, h, b = req(P, 'POST', '/save/5', '{}', {'Cookie': cookie}); check('a save from elsewhere: 403 in plain text', st == 403 and h.get('Content-Type') == 'text/plain', (st, h.get('Content-Type')))

# ---------- rail ----------
rf = tmp + '/picks22_guided/22-5/rail_ben.json'
T = lambda k: [dict(kind='railroad', pts=[[i, 0], [i, 10]]) for i in range(k)]
st, h, b = req(P, 'POST', '/saverail/5', json.dumps(dict(plate='5', tracks=T(6), complete=True, base='none', client='aaa')), {'Cookie': cookie, 'X-Editor': '1'}); r = json.loads(b); rv1 = r.get('rver')
j = json.load(open(rf, encoding='utf8'))
check('rail save: written, gives a version, no base or client in the file', st == 200 and rv1 and len(j['tracks']) == 6 and j['complete'] and 'base' not in j and 'client' not in j, (st, r, j))
st, h, b = req(P, 'POST', '/saverail/5', json.dumps(dict(plate='5', tracks=T(2), base='0000', client='ccc')), {'Cookie': cookie, 'X-Editor': '1'}); r = json.loads(b)
rc = tmp + '/picks22_guided/22-5/rail_ben.conflict_ccc.json'
check('rail save from an old version: 409, kept apart, file untouched', st == 409 and len(json.load(open(rf, encoding='utf8'))['tracks']) == 6 and len(json.load(open(rc, encoding='utf8'))['tracks']) == 2, (st, r))
st, h, b = req(P, 'POST', '/saverail/5', json.dumps(dict(plate='5', tracks=T(2), base=rv1, client='aaa')), {'Cookie': cookie, 'X-Editor': '1'}); r = json.loads(b)
bk = [x for x in os.listdir(tmp + '/picks22_guided/22-5') if x.startswith('rail_ben.before_')]
check('rail save dropping most tracks: written, the old file copied to .before_ (as before)', st == 200 and len(json.load(open(rf, encoding='utf8'))['tracks']) == 2 and len(bk) == 1 and json.load(open(rf, encoding='utf8'))['complete'], (st, r, bk))

# the backup is a copy: if the write after it fails, rail_ben.json is still there
real_dump = es.json.dump
def boom(o, h, **k):
    if isinstance(o, dict) and 'tracks' in o and h.name.endswith('rail_ben.json.tmp'): raise OSError('disk full (test)')
    return real_dump(o, h, **k)
st6, _, _ = req(P, 'POST', '/saverail/5', json.dumps(dict(plate='5', tracks=T(6), base=es.ver_of(open(rf, 'rb').read()), client='aaa')), {'Cookie': cookie, 'X-Editor': '1'})
nb = len([x for x in os.listdir(tmp + '/picks22_guided/22-5') if x.startswith('rail_ben.before_')])
time.sleep(1.1)   # a new .before_ name
es.json.dump = boom
try: st1 = req(P, 'POST', '/saverail/5', json.dumps(dict(plate='5', tracks=T(1), base=es.ver_of(open(rf, 'rb').read()), client='aaa')), {'Cookie': cookie, 'X-Editor': '1'})[0]
except Exception: st1 = 'dropped'
es.json.dump = real_dump
nb2 = len([x for x in os.listdir(tmp + '/picks22_guided/22-5') if x.startswith('rail_ben.before_')])
check('rail write fails after the backup: rail_ben.json still there with its 6 tracks, the backup made', st6 == 200 and st1 == 'dropped' and len(json.load(open(rf, encoding='utf8'))['tracks']) == 6 and nb2 == nb + 1, (st6, st1, nb, nb2))
s.shutdown()
s = serve(True); P = s.server_address[1]

# ---------- dry run: nothing written, conflicts too ----------
s = serve(True, dry=True); P = s.server_address[1]; key2 = open(tmp + '/key.txt', encoding='utf8').read().strip()
st, h, b = req(P, 'POST', '/login', 'key=' + key2, {'Content-Type': 'application/x-www-form-urlencoded'}); cookie = h.get('Set-Cookie', '').split(';')[0]
before = {x: open(tmp + '/picks22_guided/22-5/' + x, 'rb').read() for x in os.listdir(tmp + '/picks22_guided/22-5')}
st1, _, b1 = req(P, 'POST', '/save/5', json.dumps(dict(plate='5', lines=[5], base='none', client='ddd')), {'Cookie': cookie, 'X-Editor': '1'})
st2, _, b2 = req(P, 'POST', '/save/5', json.dumps(dict(plate='5', lines=[5], base=es.ver_of(open(f, 'rb').read()))), {'Cookie': cookie, 'X-Editor': '1'})
st3, _, b3 = req(P, 'POST', '/saverail/5', json.dumps(dict(plate='5', tracks=T(1), base=es.ver_of(open(rf, 'rb').read()))), {'Cookie': cookie, 'X-Editor': '1'})
after = {x: open(tmp + '/picks22_guided/22-5/' + x, 'rb').read() for x in os.listdir(tmp + '/picks22_guided/22-5')}
check('dry run: conflict answered, saves answered, nothing written', st1 == 409 and st2 == 200 and st3 == 200 and before == after and b'dryrun' in b2, (st1, st2, st3, before.keys() ^ after.keys()))
s.shutdown()

# ---------- without --remote ----------
s = serve(False); P = s.server_address[1]
st, h, b = req(P, 'POST', '/save/5', json.dumps(dict(plate='5', lines=[3])), {'X-Editor': '1'}); check('local: a save that names no version is written as before', st == 200 and json.load(open(f, encoding='utf8'))['lines'] == [3], st)
st, h, b = req(P, 'GET', '/plates', host='192.168.0.99:%d' % P); check('local: a bare LAN address is turned away', st == 403, st)
st, h, b = req(P, 'GET', '/plates'); check('local: GET /plates with no key at all', st == 200, st)
st, h, b = req(P, 'GET', '/plates', host='evil.example:%d' % P); check('local: a request named for another host (DNS rebinding): 403', st == 403, st)
st, h, b = req(P, 'GET', '/plates', host='[::1]:%d' % P); check('local: [::1] is let in', st == 200, st)
st, h, b = req(P, 'GET', '/plates', host='localhost:%d' % P); check('local: localhost is let in', st == 200, st)
st, h, b = req(P, 'POST', '/save/5', json.dumps(dict(plate='5', lines=[4])), {'Origin': 'http://evil.example'}); check('local: a save from another site: 403', st == 403 and json.load(open(f, encoding='utf8'))['lines'] == [3], st)
st, h, b = req(P, 'POST', '/save/5', json.dumps(dict(plate='5', lines=[4])), {'Origin': f'http://127.0.0.1:{P}'}); check('local: a save from an old page of the editor: written', st == 200 and json.load(open(f, encoding='utf8'))['lines'] == [4], st)
s.shutdown()

# ---------- a second start on a port in use fails ----------
from http.server import ThreadingHTTPServer as TS
a = TS(('127.0.0.1', 0), es.Hd); p0 = a.server_address[1]
try: es.Server(('127.0.0.1', p0), es.Hd); check('a second server on a port in use fails', False, 'it bound')
except OSError: check('a second server on a port in use fails', True)
a.server_close()
print(f'\n{len(fails)} failed' + (': ' + '; '.join(fails) if fails else ''), '| test folder', tmp)
