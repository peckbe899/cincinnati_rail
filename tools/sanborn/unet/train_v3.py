"""Fine-tune the batch pair (area_ng1, lines_ng1) on Ben's checked plates and score each pair on plate 44 (12 December 2026).

    From the repo folder (3D):
        python tools/sanborn/unet/train_v3.py              every step not yet finished (about 1.5 h of GPU)
        python tools/sanborn/unet/train_v3.py --dry-run    print the steps, run nothing
        python tools/sanborn/unet/train_v3.py --summary    rewrite the summary from what is there

Ben, 12 December 2026: "plates 5, 7, and 51 are done. Can you try retraining the models for the other plates that we are
trying to use as the basis for the full retraining?" The aim is better first lines on the training set's plates he has
not checked yet (54A, 79, 53, 66, 68, 76, 58, 89), so his check of them goes faster.

Why fine-tuning and not a new draw: round 1 (train_v2, 24 Nov) trained new pairs from scratch and none beat the batch
pair on 44 (-0.03 to -0.14 PQ); its two seeds of one recipe differed by 0.10 PQ, and the loss was the area net's
(docs/sanborn/bench_2026-11-25/diag/round2.md). Here both nets start from the batch pair's weights (--init) with a
lower peak learning rate (--lr 3e-4, cosine), for ITERS iterations, on:
  - the four labelled plates 43, 45, 80, 82A, labels as today (make_labels_v2.py label: data/sanborn/train_v3/);
  - Ben's checked plates 1A, 5, 7, 51, whole (make_labels_v2.py map --no-val), from his edges_ben.json (frozen copies
    and their sha256 in data/sanborn/train_v3_src/frozen_2026-12-12/). Deleted lines are negatives along their length
    (WRONG_PX strip) and every ink pixel on taught ground that is not his line (numbers included) is a negative.
Plates are drawn in proportion to the square root of their taught pixels (round2.md section 3). 44 and 90 are never
trained on. The last weights are kept (round 1: choosing a checkpoint gained nothing).

Steps: area_ft_s1, area_ft_s2 (seeds 1, 2), lines_ft_s1; then eval_v2.py on 44 (6 tile grids, the merged outline step,
paired with area_ng1 + lines_ng1 grid by grid) for E1 area_ft_s1 + lines_ng1, E2 area_ft_s2 + lines_ng1,
E3 area_ft_s1 + lines_ft_s1, E4 area_ft_s2 + lines_ft_s1.

THE RULE (written before the run). A pair qualifies when, on 44 over the 6 grids:
  - its mean paired PQ gain over area_ng1 + lines_ng1 is above 0, and
  - it gains PQ on at least 4 of the 6 grids, and
  - its mean false blocks (fp) are no more than the baseline's + 2.
Of the pairs that qualify, the one with the largest mean paired PQ gain is used to redo the first lines of the plates
above; if none qualifies, nothing changes on any plate. 44 then has chosen between four pairs, so the chosen pair's 44
numbers are a little optimistic; Ben's check of the next plate is the real test.

The whole run holds the machine-wide GPU lock (data/sanborn/bench_2026-11-28/text_f5/common/gpu.lock, as gpu_guard.py)
and logs to its gpu_jobs.log; unet.py picks the RX 7900 XTX by name. Nothing is written into unet_data/ or
picks22_guided/: models, logs and evals go into data/sanborn/train_v3_runs/.
"""
import json, msvcrt, os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
SP = os.path.join(REPO, 'data', 'sanborn'); PY = os.path.join(HERE, '.venv', 'Scripts', 'python.exe')
DATA = os.path.join(SP, 'train_v3'); OUT = os.path.join(SP, 'train_v3_runs'); MODELS = os.path.join(OUT, 'models'); LOGS = os.path.join(OUT, 'logs')
COMMON = os.path.join(SP, 'bench_2026-11-28', 'text_f5', 'common')
PLATES = ['43', '45', '80', '82A', '1A', '5', '7', '51']
ITERS, LR = 2000, 3e-4
BASE = {'area': os.path.join(SP, 'unet_data', 'models', 'area_ng1.pt'), 'lines': os.path.join(SP, 'unet_data', 'models', 'lines_ng1.pt')}
NETS = [('area_ft_s1', 'area', 1), ('area_ft_s2', 'area', 2), ('lines_ft_s1', 'lines', 1)]
EVALS = [('E1', 'area_ft_s1', None), ('E2', 'area_ft_s2', None), ('E3', 'area_ft_s1', 'lines_ft_s1'), ('E4', 'area_ft_s2', 'lines_ft_s1')]


def log(*a):
    s = time.strftime('%Y-%m-%d %H:%M:%S') + ' ' + ' '.join(str(x) for x in a); print(s, flush=True)
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, 'train_v3.log'), 'a', encoding='utf8', newline='\n') as f: f.write(s + '\n')


def gpu_log(rec):
    rec['t'] = time.strftime('%Y-%m-%d %H:%M:%S')
    with open(os.path.join(COMMON, 'gpu_jobs.log'), 'a', encoding='utf8') as f: f.write(json.dumps(rec) + '\n')


def weights():
    """plate -> weight in proportion to the square root of its taught pixels (label.png != 255)"""
    import cv2, numpy as np
    w = {p: float(np.sqrt((cv2.imread(os.path.join(DATA, p, 'label.png'), 0) != 255).sum())) for p in PLATES}
    m = sum(w.values()) / len(w); return {p: round(v / m, 4) for p, v in w.items()}


def run(cmd, logfile, dry):
    log('RUN', ' '.join(f'"{c}"' if ' ' in c else c for c in cmd))
    if dry: return True
    t0 = time.time(); env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
    with open(logfile, 'a', encoding='utf8', newline='\n') as f:
        f.write(f'===== {time.strftime("%Y-%m-%d %H:%M:%S")} {" ".join(cmd)}\n'); f.flush()
        rc = subprocess.run(cmd, cwd=SP, stdout=f, stderr=subprocess.STDOUT, env=env).returncode
    log(f'  exit {rc} after {(time.time() - t0) / 60:.1f} min'); return rc == 0


def net_done(name):
    j = os.path.join(MODELS, name + '.json')
    if not (os.path.exists(os.path.join(MODELS, name + '_last.pt')) and os.path.exists(j)): return False
    h = json.load(open(j, encoding='utf8')).get('history') or []
    return bool(h) and h[-1].get('iter') == ITERS


def pt(name): return BASE['lines'] if name is None else os.path.join(MODELS, name + '_last.pt')


def g(d, *ks):
    for k in ks: d = d.get(k) if isinstance(d, dict) else None
    return d


def summary():
    rows = []
    for step, an, ln in EVALS:
        f = os.path.join(OUT, 'eval', step, 'eval_v2.json')
        if not os.path.exists(f): rows.append(dict(step=step, area=an, lines=ln or 'lines_ng1')); continue
        E = json.load(open(f, encoding='utf8')); A = g(E, 'bench44', 'v2', 'all') or {}; P = g(E, 'bench44', 'paired', 'all') or {}; B = g(E, 'bench44', 'baseline', 'all') or {}
        r = dict(step=step, area=an, lines=ln or 'lines_ng1', **{k: (A.get(k) or {}).get('mean') for k in ('PQ', 'PQ_decided', 'recall_interior', 'precision', 'merges', 'fp', 'ben_blocks_closed')},
                 base_fp=(B.get('fp') or {}).get('mean'), gain=(P.get('PQ') or {}).get('mean'), up=(P.get('PQ') or {}).get('gains'), of=(P.get('PQ') or {}).get('of'))
        base_fp = r['base_fp'] if r['base_fp'] is not None else 10.8   # train_v2's baseline row, if eval_v2 gives none
        r['qualifies'] = bool(r['gain'] is not None and r['gain'] > 0 and (r['up'] or 0) >= 4 and r['fp'] is not None and r['fp'] <= base_fp + 2)
        rows.append(r)
    q = [r for r in rows if r.get('qualifies')]; pick = max(q, key=lambda r: r['gain']) if q else None
    S = dict(made=time.strftime('%Y-%m-%d %H:%M:%S'), iters=ITERS, lr=LR, plates=PLATES, rows=rows, pick=pick and dict(step=pick['step'], area=pick['area'], lines=pick['lines']),
             rule='qualifies: mean paired PQ gain > 0, PQ up on >= 4 of 6 grids, mean fp <= baseline + 2; the largest gain of those that qualify is used; none: nothing changes')
    json.dump(S, open(os.path.join(OUT, 'summary.json'), 'w', encoding='utf8', newline='\n'), indent=1)
    fm = lambda v, n=3: '-' if v is None else (f'{v:.{n}f}' if isinstance(v, float) else str(v))
    L = ['# train_v3: the batch pair fine-tuned on Ben\'s checked plates', '', f'Made {S["made"]}; {ITERS} iterations at peak lr {LR} from area_ng1 / lines_ng1; plates {", ".join(PLATES)}. '
         'Plate 44, 6 tile grids, the merged outline step; paired gain = this pair minus area_ng1 + lines_ng1, grid by grid (baseline 44 PQ 0.511).', '',
         '| step | area | lines | 44 PQ | paired gain (grids up) | PQ decided | recall | precision | merges | fp (baseline) | qualifies |', '|---|---|---|---|---|---|---|---|---|---|---|']
    for r in rows:
        L.append(f"| {r['step']} | {r['area']} | {r['lines']} | {fm(r.get('PQ'))} | {fm(r.get('gain'))} ({fm(r.get('up'))}/{fm(r.get('of'))}) | {fm(r.get('PQ_decided'))} | {fm(r.get('recall_interior'))} | "
                 f"{fm(r.get('precision'))} | {fm(r.get('merges'), 1)} | {fm(r.get('fp'), 1)} ({fm(r.get('base_fp'), 1)}) | {'yes' if r.get('qualifies') else ('no' if 'gain' in r else '-')} |")
    L += ['', f"The rule (written before the run): {S['rule']}.", '', f"Pick: {S['pick']['area'] + ' + ' + S['pick']['lines'] + ' (' + S['pick']['step'] + ')' if pick else 'none: the batch pair stays'}"]
    open(os.path.join(OUT, 'summary.md'), 'w', encoding='utf8', newline='\n').write('\n'.join(L) + '\n'); return S


def main():
    dry = '--dry-run' in sys.argv
    if '--summary' in sys.argv: print(open(os.path.join(OUT, 'summary.md'), encoding='utf8').read() if summary() else ''); return
    bad = [a for a in sys.argv[1:] if a not in ('--dry-run',)]
    if bad: sys.exit(f'unknown option {bad}')
    man = json.load(open(os.path.join(DATA, 'manifest.json'), encoding='utf8'))
    if sorted(man['plates']) != sorted(PLATES): sys.exit(f'train_v3/manifest.json has {sorted(man["plates"])}, not {sorted(PLATES)}')
    for p in PLATES:
        if os.path.exists(os.path.join(DATA, p, 'valmask.png')): sys.exit(f'{p} has a valmask.png: the plates train whole here')
    os.makedirs(MODELS, exist_ok=True); os.makedirs(LOGS, exist_ok=True)
    W = weights(); ws = ','.join(f'{p}={w}' for p, w in W.items()); log('weights (sqrt of taught px):', ws)
    fh = open(os.path.join(COMMON, 'gpu.lock'), 'a+'); t0 = time.time(); waited = False
    while not dry:
        try: fh.seek(0); msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1); break
        except OSError:
            if not waited: log('waiting for the GPU lock'); gpu_log(dict(job='train_v3', pid=os.getpid(), event='waiting')); waited = True
            time.sleep(15)
    if not dry: gpu_log(dict(job='train_v3', pid=os.getpid(), event='start', waited_s=round(time.time() - t0, 1)))
    state = 'ok'; T = time.time()
    try:
        for name, kind, seed in NETS:
            if net_done(name): log(name, 'done already'); continue
            script = os.path.join(HERE, 'unet.py' if kind == 'area' else 'edgenet.py')
            ok = run([PY, '-B', '-W', 'ignore', script, 'train', name, '--data', DATA] + PLATES + ['--seed', str(seed), '--iters', str(ITERS), '--out', MODELS, '--weights', ws,
                      '--init', BASE[kind], '--lr', str(LR)], os.path.join(LOGS, name + '.log'), dry)
            if not ok: state = f'{name} failed'
        BR = os.path.join(OUT, 'eval', 'runs_baseline44')
        for step, an, ln in EVALS:
            d = os.path.join(OUT, 'eval', step)
            if os.path.exists(os.path.join(d, 'eval_v2.json')): log(step, 'done already'); continue
            if not dry and not (net_done(an) and (ln is None or net_done(ln))): log(step, 'skipped: a model is missing'); continue
            ok = run([PY, '-B', '-W', 'ignore', os.path.join(HERE, 'eval_v2.py'), '--area-model', pt(an), '--lines-model', pt(ln), '--out', d, '--grids', '0,1,2,3,4,5', '--no-1a',
                      '--baseline-runs', BR], os.path.join(LOGS, step + '_eval.log'), dry)
            if not ok: state = f'{step} eval failed'
            elif not dry: summary()
    except BaseException as e:
        state = f'error: {type(e).__name__}: {e}'[:300]; raise
    finally:
        if not dry:
            gpu_log(dict(job='train_v3', pid=os.getpid(), event='end', seconds=round(time.time() - T, 1), state=state))
            fh.seek(0); msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1); fh.close()
    if not dry: S = summary(); log('finished in', f'{(time.time() - T) / 3600:.2f} h;', 'pick:', S['pick'])


if __name__ == '__main__':
    main()
