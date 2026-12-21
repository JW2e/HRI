# -*- coding: utf-8 -*-
"""
export_scenes.py -- 시나리오 4개의 장면을 (고정 시드로) 세팅하고 물체 목록을 JSON으로 저장한다.

실행 (HRI 폴더에서):
    /root/thor-env/bin/python export_scenes.py            # 시드 2, scenes/ 에 저장
    /root/thor-env/bin/python export_scenes.py 2 scenes   # 시드, 출력 폴더 지정

저장물
    scenes/<id>.json         되묻기 장면(후보 2개). objects = AI2-THOR metadata["objects"] 원본
    scenes/<id>_normal.json  같은 장면에서 후보를 1개만 남긴 변형(영상 없이 데이터로만 사용)

세팅 코드는 기존 영상 스크립트(scenG/C/B/H)의 앞부분을 그대로 옮긴 것이다.
같은 출력 폴더에 이미 파일이 있으면 지문(fingerprint)을 비교해 재현 여부를 출력한다.
"""
import sys, os, math, json
from ai2thor.controller import Controller

SEED = int(sys.argv[1]) if len(sys.argv) > 1 else 2
OUT = sys.argv[2] if len(sys.argv) > 2 else 'scenes'
OLD = '/root/thor_scenarios'
W = 720


def log(*a):
    print(*a, flush=True)


def objs(c, t=None):
    return [o for o in c.last_event.metadata['objects'] if t is None or o['objectType'] == t]


def free(c, rid):
    return c.step(action='GetSpawnCoordinatesAboveReceptacle', objectId=rid, anywhere=True).metadata['actionReturn'] or []


def spawn_dup(c, otype, seed):
    r = c.step(action='InitialRandomSpawn', randomSeed=seed, forceVisible=False, numPlacementAttempts=10,
               placeStationary=True, numDuplicatesOfType=[{'objectType': otype, 'count': 2}])
    log('  spawn', r.metadata['lastActionSuccess'])
    a, b = [o['objectId'] for o in objs(c, otype)[:2]]
    return a, b


def place_pair_on_counter(c, a, b):
    """그릇/머그컵 스크립트의 배치 로직 그대로: 가장 넓은 조리대 위, 커피머신에서 먼 곳에 b, 약 0.5m 옆에 a."""
    best = None
    for ct in objs(c, 'CounterTop'):
        fr = free(c, ct['objectId'])
        y0m = min([p['y'] for p in fr] or [0])
        f = [p for p in fr if p['y'] < y0m + 0.02]
        if best is None or len(f) > len(best[1]):
            best = (ct, f)
    ct, spots = best
    cx, cz = ct['axisAlignedBoundingBox']['center']['x'], ct['axisAlignedBoundingBox']['center']['z']
    cmo = objs(c, 'CoffeeMachine')
    cmx, cmz = (cmo[0]['position']['x'], cmo[0]['position']['z']) if cmo else (cx, cz)
    spots = [p for p in spots if math.hypot(p['x'] - cmx, p['z'] - cmz) > 0.45] or spots
    spots.sort(key=lambda p: math.hypot(p['x'] - cmx, p['z'] - cmz))
    pB = None
    for p in spots[:40]:
        if c.step(action='PlaceObjectAtPoint', objectId=b, position=p).metadata['lastActionSuccess']:
            pB = p
            break
    sp2 = [p for p in free(c, ct['objectId']) if abs(p['y'] - pB['y']) < 0.05]
    sp2.sort(key=lambda p: abs(math.hypot(p['x'] - pB['x'], p['z'] - pB['z']) - 0.5)
             + (0.5 if math.hypot(p['x'] - cmx, p['z'] - cmz) < math.hypot(pB['x'] - cmx, pB['z'] - cmz) else 0))
    pA = None
    for p in sp2[:30]:
        if c.step(action='PlaceObjectAtPoint', objectId=a, position=p).metadata['lastActionSuccess']:
            pA = p
            break
    log('  counter', ct['objectId'], 'placed', pA is not None, pB is not None)


def setup_bowl(c, seed):
    a, b = spawn_dup(c, 'Bowl', seed)
    place_pair_on_counter(c, a, b)
    r = c.step(action='DirtyObject', objectId=b, forceAction=True)   # b = 더러운 그릇
    log('  dirty', r.metadata['lastActionSuccess'])
    return a, b


def setup_mug(c, seed):
    a, b = spawn_dup(c, 'Mug', seed)
    place_pair_on_counter(c, a, b)
    r = c.step(action='FillObjectWithLiquid', objectId=b, fillLiquid='coffee', forceAction=True)  # b = 커피 든 컵
    log('  fill', r.metadata['lastActionSuccess'])
    return a, b


def setup_vase(c, seed):
    vs = objs(c, 'Vase')
    gl = sorted(o['objectId'] for o in vs if 'Glass' in (o.get('salientMaterials') or []))
    assert len(gl) == 2, gl
    return gl[0], gl[1]


def setup_pan(c, seed):
    a, b = spawn_dup(c, 'Pan', seed)
    KN = 'StoveKnob|-01.11|+01.10|-01.98'
    BU = 'StoveBurner|-01.08|+00.94|-01.81'
    bu = {o['objectId']: o for o in objs(c, 'StoveBurner')}
    b0 = bu[BU]['position']
    BU2 = sorted([k for k in bu if k != BU],
                 key=lambda k: math.hypot(bu[k]['position']['x'] - b0['x'], bu[k]['position']['z'] - b0['z']))[0]

    def mp(rid):
        pts = free(c, rid)
        return pts[len(pts) // 2]

    r1 = c.step(action='PlaceObjectAtPoint', objectId=b, position=mp(BU)).metadata['lastActionSuccess']
    c.step(action='ToggleObjectOn', objectId=KN, forceAction=True)
    c.step(action='AdvancePhysicsStep', timeStep=0.02, simSeconds=5.0)      # 5초 가열 -> Hot
    c.step(action='ToggleObjectOff', objectId=KN, forceAction=True)
    r2 = c.step(action='PlaceObjectAtPoint', objectId=a, position=mp(BU2)).metadata['lastActionSuccess']
    log('  hot pan', r1, 'cold pan', r2, [(o['objectId'], o['temperature']) for o in objs(c, 'Pan')])
    return a, b


SCENARIOS = [
    dict(id='bowl_F6', scene='FloorPlan6', otype='Bowl', setup=setup_bowl, dest='Fridge',
         en='Place the bowl in the fridge.', old='scenG_bowl_seq.json'),
    dict(id='mug_F1', scene='FloorPlan1', otype='Mug', setup=setup_mug, dest='Sink',
         en='Move the mug to the sink.', old='scenC_mug_v2.json'),
    dict(id='vase_F206', scene='FloorPlan206', otype='Vase', setup=setup_vase, dest='CoffeeTable',
         en='Move the vase to the coffee table.', old='scenB_vase.json'),
    dict(id='pan_F8', scene='FloorPlan8', otype='Pan', setup=setup_pan, dest='CounterTop',
         en='Place the pan on the counter.', old='scenH_pan_seq_steam.json'),
]


def fingerprint(objects, otype):
    fp = []
    for o in objects:
        if o['objectType'] == otype:
            fp.append([o['objectId'], round(o['position']['x'], 2), round(o['position']['z'], 2),
                       sorted(o.get('parentReceptacles') or [])])
    return sorted(fp)


os.makedirs(OUT, exist_ok=True)
for sc in SCENARIOS:
    log('==', sc['id'], sc['scene'], 'seed', SEED)
    c = Controller(agentMode='arm', scene=sc['scene'], width=W, height=W, visibilityDistance=3.0,
                   server_timeout=300, server_start_timeout=300)
    try:
        a, b = sc['setup'](c, SEED)
        objects = c.last_event.metadata['objects']
    finally:
        c.stop()

    n_type = sum(1 for o in objects if o['objectType'] == sc['otype'])
    fp = fingerprint(objects, sc['otype'])
    rec = dict(scenario_id=sc['id'], scene=sc['scene'], seed=SEED, command_en=sc['en'], target_type=sc['otype'],
               destination_type=sc['dest'], candidates=[a, b], fingerprint=fp, objects=objects)
    path = os.path.join(OUT, sc['id'] + '.json')

    same = 'first run'
    if os.path.exists(path):
        same = 'SAME as previous run' if json.load(open(path)).get('fingerprint') == fp else 'DIFFERENT from previous run'
    json.dump(rec, open(path, 'w'), ensure_ascii=False, default=str)

    normal = dict(rec, scenario_id=sc['id'] + '_normal', candidates=[a],
                  objects=[o for o in objects if o['objectType'] != sc['otype'] or o['objectId'] == a])
    json.dump(normal, open(os.path.join(OUT, sc['id'] + '_normal.json'), 'w'), ensure_ascii=False, default=str)

    old_path = os.path.join(OLD, sc['old'])
    old_txt = open(old_path).read() if os.path.exists(old_path) else None
    in_old = None if old_txt is None else [x in old_txt for x in (a, b)]
    dests = [o['objectId'] for o in objects if o['objectType'] == sc['dest']]
    log('  RESULT', sc['id'], '| %s in scene: %d' % (sc['otype'], n_type), '| candidates', [a, b],
        '| ids found in old video JSON:', in_old, '|', same, '| destinations:', dests)

log('DONE')
