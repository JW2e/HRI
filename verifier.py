# -*- coding: utf-8 -*-
"""
verifier.py — 기호적 검증기.

입력:  plan(JSON)  +  objects(AI2-THOR metadata["objects"] 원본)
출력:  술어 평가 결과 목록  [{predicate, args, value, witness, reason}, ...]

값(value)은 세 가지:
  OK        전제가 확정됨
  UNKNOWN   확정할 수 없음  → 보류하고 되묻기
  CONFLICT  장면과 충돌      → 실행 불가 (영상 시나리오에는 사용하지 않음)

시나리오/장면 번호를 코드에 넣지 않는다. 새 시나리오는 scenarios.json에만 추가.
"""

from tables import ACTION_SCHEMA, SUPPORTED_ACTIONS, LABEL_KO, ATTR_DIFF_ORDER, attr_value

OK, UNKNOWN, CONFLICT = "OK", "UNKNOWN", "CONFLICT"


def _r(predicate, args, value, witness=None, reason="", **extra):
    out = {"predicate": predicate, "args": args, "value": value,
           "witness": witness or [], "reason": reason}
    out.update(extra)
    return out


def differs_on(cand):
    """후보들이 서로 다른 첫 속성(ATTR_DIFF_ORDER 순서). 없으면 None."""
    if len(cand) < 2:
        return None
    for attr in ATTR_DIFF_ORDER:
        vals = [attr_value(o, attr) for o in cand]
        if len(set(str(x) for x in vals)) > 1:
            return {"attr": attr, "values": {o["objectId"]: x for o, x in zip(cand, vals)}}
    return None


def _surface_type(receptacle_id):
    """'Shelf|+01.75|+00.55|-02.56' -> 'Shelf'"""
    return receptacle_id.split("|")[0]


# ── 슬롯 해소: 참조(ref)에 맞는 장면 물체 후보를 구한다 ──────────
def resolve(objects, ref):
    types = ref.get("types") or ([ref["type"]] if ref.get("type") else [])
    cand = [o for o in objects if o["objectType"] in types]

    for key, val in (ref.get("attrs") or {}).items():
        cand = [o for o in cand if o.get(key) == val]

    loc = ref.get("location")
    if loc:
        cand = [o for o in cand
                if any(_surface_type(p) == loc for p in (o.get("parentReceptacles") or []))]
    return cand


# ── 술어 1: 지원하는 동작인가 ────────────────────────────────
def known_action(plan):
    a = plan.get("action")
    if a in SUPPORTED_ACTIONS:
        return _r("known_action", [a], OK)
    return _r("known_action", [a], UNKNOWN, reason="unknown_action")


# ── 술어 2: 필수 슬롯이 채워졌는가 ───────────────────────────
def specified(plan, slot):
    ref = plan.get(slot)
    if ref is not None and ref.get("noun"):
        return _r("specified", [slot], OK)
    return _r("specified", [slot], UNKNOWN, reason="missing", slot=slot)


# ── 술어 3: 로봇이 아는 말인가 (사전 접지 성공 여부) ─────────
def known_term(ref, slot):
    """LLM이 뽑은 표층 표현이 기호 사전에 접지되었는지 확인."""
    if ref.get("types"):
        return _r("known_term", [slot, ref.get("noun")], OK)
    return _r("known_term", [slot, ref.get("noun")], UNKNOWN,
              reason="unknown_term", term=ref.get("noun"), slot=slot)


# ── 술어 3: 대상이 하나로 특정되는가 ─────────────────────────
def unique(objects, ref, slot):
    cand = resolve(objects, ref)
    ids = [o["objectId"] for o in cand]
    types = ref.get("types") or [ref.get("type")]
    args = [slot, "/".join(t for t in types if t)]

    if len(ids) == 1:
        return _r("unique", args, OK, witness=ids)
    if len(ids) == 0:
        return _r("unique", args, CONFLICT, reason="none", types=types)
    return _r("unique", args, UNKNOWN, witness=ids, reason="ambiguous", types=types, n=len(ids),
              differs_on=differs_on(cand))


# ── 술어 4: 닫힌 수납장 안이 아닌가 (관계를 따라가는 술어) ────
def accessible(objects, obj_id):
    by_id = {o["objectId"]: o for o in objects}
    obj = by_id.get(obj_id)
    if obj is None:
        return _r("accessible", [obj_id], CONFLICT, reason="none")

    for p in (obj.get("parentReceptacles") or []):
        parent = by_id.get(p)
        if parent and parent.get("openable") and not parent.get("isOpen"):
            return _r("accessible", [obj_id], UNKNOWN, witness=[p],
                      reason="inaccessible", types=[obj["objectType"]],
                      place=_surface_type(p))
    return _r("accessible", [obj_id], OK, witness=[obj_id])


# ── 전체 검증 ────────────────────────────────────────────────
def verify(objects, plan):
    """plan은 표층 표현(noun 등). 여기서 기호 사전으로 접지한 뒤 술어를 평가한다."""
    from grounding import ground
    gplan = ground(plan)

    results = [known_action(gplan)]
    if results[0]["value"] != OK:
        return results                      # 동작을 모르면 슬롯 검사 의미 없음

    for slot in ACTION_SCHEMA[gplan["action"]]:
        s = specified(gplan, slot)
        results.append(s)
        if s["value"] != OK:
            continue

        k = known_term(gplan[slot], slot)
        results.append(k)
        if k["value"] != OK:
            continue

        u = unique(objects, gplan[slot], slot)
        results.append(u)
        if u["value"] == OK and slot == "target":
            results.append(accessible(objects, u["witness"][0]))

    return results


def decide(results):
    """판정 목록 → 로봇의 결정."""
    if any(r["value"] == UNKNOWN for r in results):
        return "ask"
    if any(r["value"] == CONFLICT for r in results):
        return "refuse"
    return "execute"


def first_issue(results):
    """되묻는 근거가 되는 첫 술어(UNKNOWN 우선, 없으면 CONFLICT)."""
    for r in results:
        if r["value"] == UNKNOWN:
            return r
    for r in results:
        if r["value"] == CONFLICT:
            return r
    return None
