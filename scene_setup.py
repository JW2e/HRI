# -*- coding: utf-8 -*-
"""
scene_setup.py -- 시나리오별 장면 세팅(후보 물체 2개를 같은 방식으로 배치). export_scenes.py 와 video_engine.py 가 공유한다.
기존 영상 스크립트(scenG/C/B/H)의 앞부분을 그대로 옮긴 것이므로, 같은 시드면 같은 장면이 만들어진다.
각 setup_*(c, seed) -> (a, b)  : a = 속성 없는 후보, b = 속성 있는 후보(그릇 더러움 / 머그 커피 / 팬 가열 / 꽃병은 둘 다 유리)
"""
import math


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


SETUPS = {'bowl': setup_bowl, 'mug': setup_mug, 'vase': setup_vase, 'pan': setup_pan}
