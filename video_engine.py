# -*- coding: utf-8 -*-
"""
video_engine.py -- 공통 영상 엔진.

파이프라인이 저장한 로그(logs/run_ours_*.json)를 읽어서, decision == 'ask' 인 시나리오마다
    1) 장면을 같은 시드로 다시 세팅하고 로봇 이동(3인칭 관찰 -> 1인칭)을 한 번만 시뮬레이션해 프레임을 캐시에 저장하고
    2) 그 프레임에 자막만 바꿔 plain / grounded 두 영상을 만든다.
두 영상은 같은 프레임을 쓰므로 움직임·길이·하이라이트가 완전히 같고, 로봇이 되묻는 문장(자막)만 다르다.

실행 (HRI 폴더에서, AI2-THOR 때문에 xvfb 래퍼로):
    bash /root/thor_scenarios/run_thor.sh video_engine.py --log logs/run_ours_stub_XXXX.json --only bowl_F6
    옵션: --only id,id  --resim(캐시 무시하고 다시 시뮬레이션)  --no-hl  --outdir videos  --cache sim_cache
"""
import sys, os, math, json, time, heapq, argparse
import numpy as np
import imageio
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W = 720          # 시뮬레이터 해상도
O = 720          # 출력 해상도
FPS = 8
NI = int(__import__('os').environ.get('HRI_NI', '8'))          # 첫 장면 정지(명령 읽는 시간)
NH = 48          # 도착 후 되묻기 문장을 보여주는 구간
ZMAX = 1.8
FONTS = ['/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf', '/usr/share/fonts/truetype/nanum/NanumGothic.ttf']
FP = next((f for f in FONTS if os.path.exists(f)), None)

# caption / badge language (HRI_LANG=en -> English)
_EN = os.environ.get('HRI_LANG', 'ko') == 'en'
P_CMD = 'Command: ' if _EN else '명령: '
P_BOT = 'Robot: ' if _EN else '로봇: '
B_3P = '3rd-person (observer)' if _EN else '3인칭 (관찰)'
B_1P = '1st-person (robot view)' if _EN else '1인칭 (로봇 시점)'

# 시나리오별 설정: 기존 스크립트의 값을 그대로 옮김
#   dist=(최소, 최대, 목표) 후보 중간점까지 로봇 거리 범위 / hors=시도할 카메라 각도 / yoff=후보 위 하이라이트 높이
CFG = {
    'bowl_F6': dict(scene='FloorPlan6', setup='bowl', otype='Bowl', dest='Fridge',
                    dist=(0.7, 1.8, 1.1), hors=(30, 40), yoff=0.05),
    'mug_F1': dict(scene='FloorPlan1', setup='mug', otype='Mug', dest='Sink', vis_start=False,
                   dist=(0.7, 1.8, 1.1), hors=(30, 40), yoff=0.05),
    'vase_F206': dict(scene='FloorPlan206', setup='vase', otype='Vase', dest='CoffeeTable', vis_start=False,
                      dist=(1.2, 3.5, 2.2), hors=(10, 20, 30), yoff=0.1),
    'pan_F8': dict(scene='FloorPlan8', setup='pan', otype='Pan', dest='CounterTop',
                   dist=(0.7, 1.8, 1.1), hors=(30, 40), yoff=0.05,
                   tp_fixed=(-0.75, 0.62), reheat='StoveKnob|-01.11|+01.10|-01.98', steam=True,
                   vis_start=False, bad_start=(-1, -2)),
}

# per-scenario overrides: cfg_override/<sid>.json  (lets several people tune different scenarios without editing this file)
_OV_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'cfg_override')
for _sid in CFG:
    _p = os.path.join(_OV_DIR, _sid + '.json')
    if os.path.exists(_p):
        for _k, _v in json.load(open(_p, encoding='utf-8')).items():
            CFG[_sid][_k] = tuple(_v) if isinstance(_v, list) else _v

T0 = time.time()


def log(*a):
    print(round(time.time() - T0), 's', *a, flush=True)


# ----------------------------------------------------------------------------------------------
# 1) 시뮬레이션 (한 시나리오당 1회)
# ----------------------------------------------------------------------------------------------
class Sim:
    def __init__(self, c):
        self.c = c
        self.FB = 0

    def objs(self, t):
        return [o for o in self.c.last_event.metadata['objects'] if o['objectType'] == t]

    def tele(self, p, yaw, hor):
        c = self.c
        log('  tele', round(p['x'] * 4), round(p['z'] * 4), round(yaw), hor)
        pos = dict(x=p['x'], y=p['y'], z=p['z']); rot = dict(x=0, y=yaw, z=0)
        r = c.step(action='Teleport', position=pos, rotation=rot, horizon=hor, forceAction=True)
        if not r.metadata['lastActionSuccess']:
            r = c.step(action='Teleport', position=pos, rotation=rot, horizon=hor)
        if not r.metadata['lastActionSuccess']:
            r = c.step(action='Teleport', position=pos, rotation=rot)
        if not r.metadata['lastActionSuccess']:
            r = c.step(action='Teleport', position=pos, rotation=rot, forceAction=True)
        return r

    def proj(self, P):
        md = self.c.last_event.metadata
        cp = md.get('cameraPosition')
        if cp is None:
            g = md['agent']['position']; cp = dict(x=g['x'], y=g['y'] + 0.675, z=g['z'])
        yaw = math.radians(md['agent']['rotation']['y']); pit = math.radians(md['agent']['cameraHorizon'])
        f = (math.sin(yaw) * math.cos(pit), -math.sin(pit), math.cos(yaw) * math.cos(pit))
        rt = (math.cos(yaw), 0, -math.sin(yaw))
        u = (f[1] * rt[2] - f[2] * rt[1], f[2] * rt[0] - f[0] * rt[2], f[0] * rt[1] - f[1] * rt[0])
        d = (P['x'] - cp['x'], P['y'] - cp['y'], P['z'] - cp['z'])
        z = sum(p * q for p, q in zip(d, f))
        if z <= 0.05:
            return None
        x = sum(p * q for p, q in zip(d, rt)); y = sum(p * q for p, q in zip(d, u))
        t = math.tan(math.radians(md.get('fov', 90)) / 2)
        return (0.5 + 0.5 * x / z / t, 0.5 - 0.5 * y / z / t)

    def set_h(self, h):
        cur = self.c.last_event.metadata['agent']['cameraHorizon']
        if abs(cur - h) > 0.5:
            self.c.step(action='LookDown' if h > cur else 'LookUp', degrees=abs(h - cur))


def simulate(sid, seed, rec_cands, cache):
    from ai2thor.controller import Controller
    import scene_setup
    cfg = CFG[sid]
    c = Controller(agentMode='arm', scene=cfg['scene'], width=W, height=W, visibilityDistance=3.0,
                   server_timeout=300, server_start_timeout=300)
    try:
        return _simulate(c, sid, cfg, seed, rec_cands, cache, scene_setup)
    finally:
        c.stop()


def _simulate(c, sid, cfg, seed, rec_cands, cache, scene_setup):
    S = Sim(c)
    a, b = scene_setup.SETUPS[cfg['setup']](c, seed)
    if rec_cands is not None and set(rec_cands) != {a, b}:
        raise RuntimeError('장면 후보 불일치: 로그 %s vs 재현 %s' % (rec_cands, [a, b]))
    log(sid, 'setup ok', a, b)
    mm = {o['objectId']: o for o in S.objs(cfg['otype'])}
    mA, mB = mm[a]['position'], mm[b]['position']
    yoff = cfg['yoff']
    PA = dict(x=mA['x'], y=mA['y'] + yoff, z=mA['z']); PB = dict(x=mB['x'], y=mB['y'] + yoff, z=mB['z'])
    R = c.step(action='GetReachablePositions').metadata['actionReturn']
    bad_path = os.path.join(cache, sid + '_bad.json')
    bad = set(tuple(x) for x in json.load(open(bad_path))) if os.path.exists(bad_path) else set()
    R = [p for p in R if (round(p['x'] * 4), round(p['z'] * 4)) not in bad]
    log('blacklisted cells', sorted(bad))
    mid = ((mA['x'] + mB['x']) / 2, (mA['z'] + mB['z']) / 2)
    L = (mB['x'] - mA['x'], mB['z'] - mA['z']); ln = math.hypot(*L); L = (L[0] / ln, L[1] / ln)

    # --- 3인칭 카메라 ---
    dests = sorted(S.objs(cfg['dest']), key=lambda o: math.hypot(o['position']['x'] - mid[0], o['position']['z'] - mid[1]))
    dpos = dests[0]['position'] if dests else dict(x=mid[0], y=0.9, z=mid[1])
    tgt = ((mA['x'] + mB['x'] + dpos['x']) / 3, (mA['y'] + mB['y'] + dpos['y']) / 3, (mA['z'] + mB['z'] + dpos['z']) / 3)
    xs = [p['x'] for p in R]; zs = [p['z'] for p in R]
    x0, x1, z0, z1 = min(xs), max(xs), min(zs), max(zs)
    xm, zm = (x0 + x1) / 2, (z0 + z1) / 2
    if cfg.get('tp_fixed'):
        tp_c = [cfg['tp_fixed']]
    else:
        tp_c = [(x, z) for x in (x0, xm, x1) for z in (z0, zm, z1) if not (x == xm and z == zm)]
    cy = 2.3

    def tp_set(cx, cz, first):
        hz = math.hypot(tgt[0] - cx, tgt[2] - cz)
        rot = dict(x=math.degrees(math.atan2(cy - tgt[1], max(hz, 0.1))),
                   y=math.degrees(math.atan2(tgt[0] - cx, tgt[2] - cz)) % 360, z=0)
        pos = dict(x=cx, y=cy, z=cz)
        return c.last_event, pos, rot   # 카메라는 구도 탐색이 끝난 뒤(이동 녹화 직전)에 추가한다

    tp_best = None; tp_log = []
    for i, (cx, cz) in enumerate(tp_c):
        ev, pos, rot = tp_set(cx, cz, i == 0)
        ob = {o['objectId']: o['position'] for o in ev.metadata['objects']}
        yw = math.radians(rot['y']); pt = math.radians(rot['x'])
        fx, fy, fz = math.sin(yw) * math.cos(pt), -math.sin(pt), math.cos(yw) * math.cos(pt)

        def vis(P):
            dx, dy, dz = P['x'] - pos['x'], P['y'] - pos['y'], P['z'] - pos['z']
            d = math.sqrt(dx * dx + dy * dy + dz * dz)
            cs = (dx * fx + dy * fy + dz * fz) / max(d, 1e-6)
            return d, math.degrees(math.acos(max(-1.0, min(1.0, cs))))
        vs = [vis(P) for P in (ob[a], ob[b], dpos)]
        sc = (1000 if all(v[1] < 38 for v in vs) else 0) - max(v[0] for v in vs) - sum(v[1] for v in vs) / 10
        tp_log.append((round(cx, 2), round(cz, 2), [round(v[0], 1) for v in vs], [round(v[1]) for v in vs]))
        if tp_best is None or sc > tp_best[0]:
            tp_best = (sc, cx, cz, pos, rot)
    TPINFO = dict(pos=tp_best[3], rot=tp_best[4], candidates=tp_log)
    log('3rd-person camera', TPINFO['pos'], 'cands', tp_log)

    # --- 로봇이 서 있을 위치(둘이 함께 보이는 구도) 탐색 ---
    key = lambda p: (round(p['x'] * 4), round(p['z'] * 4))
    RK = {key(q) for q in R}
    D8 = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1))
    D4 = ((1, 0), (-1, 0), (0, 1), (0, -1))

    def clr(p):
        k = key(p); return sum(1 for dx, dz in D8 for r in (1, 2) if (k[0] + dx * r, k[1] + dz * r) in RK)
    dmin, dmax, dgoal = cfg['dist']
    fb = None
    for thr in (12, 9, 6):
        cands = []
        for p in R:
            d = math.hypot(p['x'] - mid[0], p['z'] - mid[1])
            if dmin < d < dmax and clr(p) >= thr:
                v = ((mid[0] - p['x']) / d, (mid[1] - p['z']) / d); ca = abs(v[0] * L[0] + v[1] * L[1])
                if ca < 0.75:
                    cands.append((abs(d - dgoal) + ca * 0.5, p, ca))
        cands.sort(key=lambda t: t[0])
        log('clearance thr', thr, 'framing candidates', len(cands))
        for _, p, ca in cands[:40]:
            yaw = math.degrees(math.atan2(mid[0] - p['x'], mid[1] - p['z'])) % 360
            for hor in cfg['hors']:
                log('  try', key(p), hor); S.tele(p, yaw, 0); S.set_h(hor)
                vis_ = {o['objectId']: o['visible'] for o in S.objs(cfg['otype'])}
                if not (vis_.get(a) and vis_.get(b)):
                    continue
                ua, ub = S.proj(PA), S.proj(PB)
                if ua is None or ub is None:
                    continue
                ins = all(0.2 < q[0] < 0.8 and 0.2 < q[1] < 0.8 for q in (ua, ub))
                sc = (0 if ins else 10) + abs((ua[0] + ub[0]) / 2 - 0.5) + abs((ua[1] + ub[1]) / 2 - 0.5) \
                    + abs(abs(ua[0] - ub[0]) - 0.3) + ca * 0.5
                if fb is None or sc < fb[0]:
                    fb = (sc, p, yaw, hor, ua, ub)
        if fb is not None:
            break
    if fb is None:
        raise RuntimeError('구도를 찾지 못함')
    _, FPOS, FYAW, FHOR, _, _ = fb
    log('best framing', round(fb[0], 3), 'yaw', round(FYAW), 'hor', FHOR)
    # optional manual override of the final pose: cfg final=[kx,kz] (grid key = round(x*4), round(z*4)), final_yaw, final_hor
    if cfg.get('final'):
        _fk = tuple(cfg['final']); _rk = {key(p): p for p in R}
        if _fk not in _rk:
            raise RuntimeError('final cell not reachable: %s' % (_fk,))
        FPOS = _rk[_fk]
        if cfg.get('final_yaw') is not None:
            FYAW = float(cfg['final_yaw'])
        if cfg.get('final_hor') is not None:
            FHOR = cfg['final_hor']
        log('final pose override', _fk, 'yaw', round(FYAW), 'hor', FHOR)

    # --- 격자 경로 (0.25m, 여유 공간이 큰 길 선호) ---
    node = {key(p): p for p in R}
    fk = key(FPOS)
    clear = {k: sum(1 for dx, dz in D8 for r in (1, 2) if (k[0] + dx * r, k[1] + dz * r) in node) for k in node}
    steps = {fk: 0}; dist = {fk: 0.0}; hq = [(0.0, fk)]
    while hq:
        dd, k = heapq.heappop(hq)
        if dd > dist.get(k, 1e9):
            continue
        for dx, dz in D4:
            n = (k[0] + dx, k[1] + dz)
            if n in node:
                nd = dd + 1 + 0.6 * (16 - clear[n])
                if nd < dist.get(n, 1e9):
                    dist[n] = nd; steps[n] = steps[k] + 1; heapq.heappush(hq, (nd, n))
    log('dijkstra done', len(steps))
    scored = []
    for k in sorted([k for k in steps if 6 <= steps[k] <= 18], key=lambda k: abs(steps[k] - 12))[:8]:
        p = node[k]; y0 = math.degrees(math.atan2(mid[0] - p['x'], mid[1] - p['z'])) % 360
        if cfg.get('vis_start', True):
            log('  start cand', k, steps[k]); S.tele(p, y0, 0); S.set_h(0); log('  tele ok')
            nv = sum(1 for o in c.last_event.metadata['objects'] if o['visible'])
            nv -= 50 if all(o['visible'] for o in S.objs(cfg['otype']) if o['objectId'] in (a, b)) else 0
            scored.append((nv, k, y0))
        else:   # 팬 스크립트와 동일: 가시성 점수 없이 격자 좌표 순
            nv = -999 if k == cfg.get('bad_start') else 0
            scored.append((nv - 50, k, y0))
    scored.sort(reverse=True)
    log('start candidates', [(t[0], steps[t[1]]) for t in scored])
    if cfg.get('start'):
        _sk = tuple(cfg['start'])
        if _sk not in node:
            raise RuntimeError('start cell not reachable: %s' % (_sk,))
        scored = [(0, _sk, math.degrees(math.atan2(mid[0] - node[_sk]['x'], mid[1] - node[_sk]['z'])) % 360)]
        log('start override', _sk)
    # NOTE: 기존 스크립트(mug/vase/bowl)는 (보이는 물체 수 - 50*둘다보임) 의 내림차순. 위 nv 계산은 그 부호를 따른다.

    c.step(action='AddThirdPartyCamera', position=TPINFO['pos'], rotation=TPINFO['rot'], fieldOfView=100)
    # --- 이동 (프레임 기록) ---
    F1, F3, UVA, UVB, order = [], [], [], [], []
    blocked = set()

    def snap():
        ev = c.last_event
        F1.append(ev.frame.copy())
        tp = ev.third_party_camera_frames
        F3.append(tp[0][:, :, :3].copy())
        UVA.append(S.proj(PA)); UVB.append(S.proj(PB))
        order.append(len(F1) - 1)

    def heading(k1, k2):
        return math.degrees(math.atan2(k2[0] - k1[0], k2[1] - k1[1])) % 360

    def rot_to(yaw):
        for _ in range(60):
            cur = c.last_event.metadata['agent']['rotation']['y']
            diff = (yaw - cur + 540) % 360 - 180
            if abs(diff) < 1:
                return True
            r = c.step(action='RotateRight' if diff > 0 else 'RotateLeft', degrees=min(10, abs(diff)))
            if not r.metadata['lastActionSuccess']:
                md = c.last_event.metadata['agent']; ny = (cur + (1 if diff > 0 else -1) * min(10, abs(diff))) % 360
                r = S.tele(md['position'], ny, md['cameraHorizon']); S.FB += 1
                if not r.metadata['lastActionSuccess']:
                    log('rot fail', r.metadata['errorMessage'][:80]); return False
            snap()
        return True

    def plan(k0):
        if not cfg.get('waypoints'):
            return plan_seg(k0, fk)
        pts = [k0] + [tuple(w) for w in cfg['waypoints']] + [fk]
        full = [k0]
        for u, v in zip(pts[:-1], pts[1:]):
            seg = seg_path(u, v)
            if seg is None:
                return None
            full += seg[1:]
        return full

    def seg_path(u, v):
        # straight line along a grid row/column when every cell is walkable; otherwise shortest path
        if u[0] == v[0] or u[1] == v[1]:
            n = max(abs(u[0] - v[0]), abs(u[1] - v[1]))
            sx = (v[0] > u[0]) - (v[0] < u[0]); sz = (v[1] > u[1]) - (v[1] < u[1])
            cells = [(u[0] + sx * i, u[1] + sz * i) for i in range(n + 1)]
            if all(c in node for c in cells) and all((cells[i], cells[i + 1]) not in blocked for i in range(n)):
                return cells
        return plan_seg(u, v)

    def plan_seg(k0, fk):
        d2 = {k0: 0.0}; pv = {}; hq = [(0.0, k0)]
        while hq:
            dd, k = heapq.heappop(hq)
            if k == fk:
                break
            if dd > d2.get(k, 1e9):
                continue
            for dx, dz in D4:
                n = (k[0] + dx, k[1] + dz)
                if n in node and (k, n) not in blocked:
                    nd = dd + 1 + 0.6 * (16 - clear[n])
                    if nd < d2.get(n, 1e9):
                        d2[n] = nd; pv[n] = k; heapq.heappush(hq, (nd, n))
        if fk not in pv:
            return None
        p = [fk]
        while p[-1] != k0:
            p.append(pv[p[-1]])
        return p[::-1]

    ok = False; attempts = 0; k0 = y0 = ks = None
    for attempt in range(14):
        attempts = attempt + 1
        sc0, k0, y0 = scored[attempt % min(6, len(scored))]
        ks = plan(k0)
        if ks is None:
            log('no path from', k0); continue
        F1.clear(); F3.clear(); UVA.clear(); UVB.clear(); order.clear(); S.FB = 0
        S.tele(node[k0], heading(ks[0], ks[1]), 0); S.set_h(0); snap(); order += [0] * 14
        ok = True
        for i in range(1, len(ks)):
            if not rot_to(heading(ks[i - 1], ks[i])):
                blocked.add((ks[i - 1], ks[i])); blocked.add((ks[i], ks[i - 1])); ok = False; break
            log('  step', ks[i])
            r = c.step(action='MoveAhead', moveMagnitude=0.25)
            if not r.metadata['lastActionSuccess']:
                md = c.last_event.metadata['agent']
                r = S.tele(node[ks[i]], md['rotation']['y'], md['cameraHorizon']); S.FB += 1
                if not r.metadata['lastActionSuccess']:
                    log('move fail', i, r.metadata['errorMessage'][:60])
                    blocked.add((ks[i - 1], ks[i])); blocked.add((ks[i], ks[i - 1])); ok = False; break
            snap()
        if ok and rot_to(FYAW):
            break
        ok = False
    log('fallback teleports', S.FB, 'attempts', attempts, 'path ok', ok, 'steps', len(ks) - 1 if ks else None)
    if not ok:
        raise RuntimeError('충돌 없는 경로를 찾지 못함')

    if cfg.get('reheat'):   # 팬: 뜨거움 상태는 약 2분 뒤 식으므로 도착 직전에 다시 가열
        KN = cfg['reheat']
        c.step(action='ToggleObjectOn', objectId=KN, forceAction=True)
        c.step(action='AdvancePhysicsStep', timeStep=0.02, simSeconds=5.0)
        c.step(action='ToggleObjectOff', objectId=KN, forceAction=True)
    ARR = len(order)
    for _ in range(int(FHOR // 10)):
        c.step(action='LookDown', degrees=10); snap()
    uv = (S.proj(PA), S.proj(PB))
    log('final uv', uv, 'agent', c.last_event.metadata['agent']['position'])

    def arr(L_):
        return np.array([[np.nan, np.nan] if q is None else [q[0], q[1]] for q in L_], dtype=float)
    os.makedirs(cache, exist_ok=True)
    np.savez_compressed(os.path.join(cache, sid + '.npz'), F1=np.stack(F1), F3=np.stack(F3),
                        UVA=arr(UVA), UVB=arr(UVB), order=np.array(order))
    meta = dict(sid=sid, scene=cfg['scene'], seed=seed, candidates=[a, b], fps=FPS, size=W,
                third_person_camera=TPINFO, start=node[k0], start_yaw=y0, final=FPOS, final_yaw=FYAW, camera_horizon=FHOR,
                final_uv=uv, path_steps=len(ks) - 1, arrival=ARR, n_timeline=len(order), unique_frames=len(F1),
                fallback_teleports=S.FB, attempts=attempts, all_moves_ok=ok)
    json.dump(meta, open(os.path.join(cache, sid + '_sim.json'), 'w'), indent=1)
    return meta


# ----------------------------------------------------------------------------------------------
# 2) 합성: 같은 프레임 + 조건별 자막
# ----------------------------------------------------------------------------------------------
def font(size):
    return ImageFont.truetype(FP, size) if FP else ImageFont.load_default()


def wrap(d, text, f, maxw):
    lines = []; cur = ''
    for w in text.split(' '):
        t = (cur + ' ' + w).strip()
        if d.textlength(t, font=f) <= maxw:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
            while d.textlength(cur, font=f) > maxw:
                j = len(cur)
                while j > 1 and d.textlength(cur[:j], font=f) > maxw:
                    j -= 1
                lines.append(cur[:j]); cur = cur[j:]
    if cur:
        lines.append(cur)
    return lines


def caption(im, text):
    d = ImageDraw.Draw(im, 'RGBA'); f = font(int(O * 0.042))
    lines = wrap(d, text, f, O * 0.92); lh = int(f.size * 1.4); pad = int(O * 0.03)
    bh = len(lines) * lh + pad
    d.rectangle([0, O - bh, O, O], fill=(0, 0, 0, 175))
    for i, ln in enumerate(lines):
        d.text(((O - d.textlength(ln, font=f)) / 2, O - bh + pad / 2 + i * lh), ln, font=f, fill=(255, 255, 255, 255))


def badge(im, label):
    d = ImageDraw.Draw(im, 'RGBA'); f = font(int(O * 0.04))
    w_ = d.textlength(label, font=f); hh = int(O * 0.065)
    d.rounded_rectangle([12, 12, 12 + w_ + 24, 12 + hh], radius=10, fill=(0, 0, 0, 150))
    d.text((24, 12 + hh * 0.12), label, font=f, fill=(255, 255, 255, 255))


def steam(im, uvb, x0, y0, Sz, t):
    if uvb is None or np.isnan(uvb[0]):
        return im
    sx, sy, rr0 = (uvb[0] * W - x0) / Sz * O, (uvb[1] * W - y0) / Sz * O, 0.045 * W * O / Sz
    ly = Image.new('RGBA', (O, O), (0, 0, 0, 0)); dl = ImageDraw.Draw(ly)
    for kk in range(3):
        pts = []
        for tt in range(21):
            u = tt / 20.0
            pts.append((sx + (kk - 1) * rr0 * 0.8 + rr0 * 0.35 * math.sin(6.0 * u + t * 0.45 + kk * 2.1) * (0.5 + u),
                        sy - rr0 * 0.4 - u * rr0 * 3.2))
        for a0 in range(20):
            dl.line([pts[a0], pts[a0 + 1]], fill=(255, 255, 255, int(170 * (1 - a0 / 20.0))), width=max(3, int(rr0 * 0.28)))
    ly = ly.filter(ImageFilter.GaussianBlur(max(2, rr0 * 0.12)))
    im = im.convert('RGBA'); im.paste(ly.convert('RGB'), (0, 0), ly.split()[3])
    return im


def compose(sid, cache, cmd_text, ask_text, out_mp4, hl=True):
    cfg = CFG[sid]
    d = np.load(os.path.join(cache, sid + '.npz'))
    meta = json.load(open(os.path.join(cache, sid + '_sim.json')))
    F1, F3, UVB, order = d['F1'], d['F3'], d['UVB'], [int(x) for x in d['order']]
    ARR = meta['arrival']; uv = meta['final_uv']
    # trim idle frames the robot spends standing still before walking (command stays NI frames = 1 s, then the robot moves)
    k_idle = 0
    while k_idle < len(order) - 1 and order[k_idle] == order[0]:
        k_idle += 1
    order = order[k_idle:]; ARR = max(ARR - k_idle, 0)
    mu = ((uv[0][0] + uv[1][0]) / 2, (uv[0][1] + uv[1][1]) / 2) if None not in uv else (0.5, 0.5)
    # 타임라인: (프레임 번호, 구간, 구간 내 순번)
    tl = [(order[0], '3p', -1)] * NI + [(o, '3p' if i < ARR else '1p', -1) for i, o in enumerate(order)] \
        + [(order[-1], 'hold', k) for k in range(NH)]
    out = []
    for t, (fi, ph, k) in enumerate(tl):
        if ph == '3p':
            im = Image.fromarray(F3[fi]).resize((O, O), Image.LANCZOS).convert('RGBA')
            caption(im, P_CMD + cmd_text); badge(im, B_3P)
        else:
            z = 1.0 if k < 0 else 1.0 + (cfg.get('zmax', ZMAX) - 1.0) * min(1.0, (k + 1) / 8.0)
            Sz = W / z
            x0 = min(max(mu[0] * W - Sz / 2, 0), W - Sz); y0 = min(max(mu[1] * W - Sz / 2, 0), W - Sz)
            im = Image.fromarray(F1[fi]).crop((int(x0), int(y0), int(x0 + Sz), int(y0 + Sz))).resize((O, O), Image.LANCZOS)
            if cfg.get('steam'):
                im = steam(im, UVB[fi], x0, y0, Sz, t - (NI - 8))
            im = im.convert('RGBA')
            if ph == 'hold' and hl and None not in uv:
                dd = ImageDraw.Draw(im, 'RGBA')
                for q in uv:
                    x, y, rr = (q[0] * W - x0) / Sz * O, (q[1] * W - y0) / Sz * O, 0.045 * W * O / Sz
                    dd.ellipse([x - rr, y - rr, x + rr, y + rr], outline=(255, 220, 0, 255), width=max(3, O // 150))
            caption(im, (P_BOT + ask_text) if ph == 'hold' else (P_CMD + cmd_text))
            badge(im, B_1P)
        out.append(np.array(im.convert('RGB')))
    imageio.mimsave(out_mp4, out, fps=FPS, quality=8, macro_block_size=1)
    imageio.imwrite(out_mp4.replace('.mp4', '_last.png'), out[-1])
    imageio.imwrite(out_mp4.replace('.mp4', '_arrive.png'), out[NI + ARR])
    imageio.imwrite(out_mp4.replace('.mp4', '_first.png'), out[0])
    imageio.imwrite(out_mp4.replace('.mp4', '_move.png'), out[NI + ARR // 2])
    return len(out)


# ----------------------------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--log', required=True)
    ap.add_argument('--only', default='')
    ap.add_argument('--resim', action='store_true')
    ap.add_argument('--no-hl', action='store_true')
    ap.add_argument('--hl', action='store_true', help='draw yellow circles on the two candidates (off by default)')
    ap.add_argument('--outdir', default='videos')
    ap.add_argument('--cache', default='sim_cache')
    a = ap.parse_args()
    recs = json.load(open(a.log))
    only = set(x for x in a.only.split(',') if x)
    os.makedirs(a.outdir, exist_ok=True)
    for rec in recs:
        sid = rec['id']
        if rec.get('decision') != 'ask' or sid not in CFG or (only and sid not in only):
            continue
        sm = rec['scene_meta']
        npz = os.path.join(a.cache, sid + '.npz')
        if a.resim or not os.path.exists(npz):
            log('== simulate', sid)
            simulate(sid, sm['seed'], sm['candidates'], a.cache)
        else:
            sim = json.load(open(os.path.join(a.cache, sid + '_sim.json')))
            assert set(sim['candidates']) == set(sm['candidates']), '캐시와 로그의 후보가 다름: 다시 시뮬레이션 필요(--resim)'
        for cond, txt in [(c, rec.get(f)) for c, f in (('plain', 'utterance_plain'), ('grounded', 'utterance_grounded'), ('attr', 'utterance_attr')) if rec.get(f)]:
            out = os.path.join(a.outdir, '%s_%s.mp4' % (sid, cond))
            n = compose(sid, a.cache, rec['command'], txt, out, hl=a.hl and not a.no_hl)
            log('video', out, n, 'frames')
        json.dump(dict(id=sid, log=os.path.basename(a.log), planner=rec.get('planner'), command=rec['command'],
                       decision=rec['decision'], issue_reason=rec.get('issue_reason'), witness=rec.get('witness'),
                       utterance_plain=rec['utterance_plain'], utterance_grounded=rec['utterance_grounded'],
                       sim=json.load(open(os.path.join(a.cache, sid + '_sim.json')))),
                  open(os.path.join(a.outdir, sid + '_meta.json'), 'w'), ensure_ascii=False, indent=1)
    log('DONE')


if __name__ == '__main__':
    main()
