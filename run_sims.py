import subprocess, time, os, re, json, sys
LOG = sys.argv[1]
def kill():
    os.system('pkill -9 -f video_engine; pkill -9 -f ai2thor/releases; pkill -9 Xvfb; pkill -9 -f xvfb-run')
for sid in sys.argv[2:]:
    badp = 'sim_cache/%s_bad.json' % sid
    for attempt in range(30):
        kill(); time.sleep(2)
        out = '/root/sim_%s.txt' % sid
        f = open(out, 'w')
        p = subprocess.Popen(['bash', '/root/thor_scenarios/run_thor.sh', 'video_engine.py', '--log', LOG, '--only', sid], stdout=f, stderr=subprocess.STDOUT)
        last = time.time(); size = 0
        while p.poll() is None:
            time.sleep(5)
            s = os.path.getsize(out)
            if s != size:
                size = s; last = time.time()
            elif time.time() - last > 80:
                break
        txt = open(out).read()
        if p.poll() is not None:
            print(sid, 'attempt', attempt, 'ended rc', p.returncode, 'DONE' if 'DONE' in txt else 'NOT DONE', flush=True)
            if 'DONE' in txt:
                break
            continue
        hits = [(m.start(), (int(m.group(1)), int(m.group(2)))) for m in re.finditer(r'tele (-?\d+) (-?\d+) ', txt)]
        hits += [(m.start(), (int(m.group(1)), int(m.group(2)))) for m in re.finditer(r'step \((-?\d+), (-?\d+)\)', txt)]
        hits.sort()
        if not hits:
            print(sid, 'hang before any cell; retry', flush=True); continue
        cell = hits[-1][1]
        bad = json.load(open(badp)) if os.path.exists(badp) else []
        if list(cell) not in bad:
            bad.append(list(cell))
        json.dump(bad, open(badp, 'w'))
        print(sid, 'attempt', attempt, 'hang at cell', cell, 'blacklist size', len(bad), flush=True)
    kill()
print('ALL FINISHED', flush=True)
