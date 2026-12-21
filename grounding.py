# -*- coding: utf-8 -*-
"""
grounding.py — 표층 표현(한국어) → 기호 표현(objectType, 속성) 접지.

LLM은 objectType을 정하지 않는다. 명령에 나온 말을 그대로 뽑을 뿐이고,
그 말이 장면의 어떤 타입에 해당하는지는 기호 사전(tables.py)이 결정한다.

이 분리의 효과
  - LLM이 'Chopstick' 같은 타입명을 지어낼 수 없다
  - '컵 → Cup/Mug' 같은 범주 모호성이 기호 계층에 남는다
  - 사전에 없는 말은 known_term 술어가 잡아낸다
"""

from tables import TYPE_LEXICON, LOCATION_LEXICON, ATTR_LEXICON


def _lookup(term, table):
    """정확히 일치 → 부분 포함 순으로 사전을 찾는다."""
    if not term:
        return None
    term = term.strip()
    if term in table:
        return table[term]
    for key, val in table.items():
        if key in term or term in key:
            return val
    return None


def ground_ref(ref):
    """{noun, modifiers, location} → {types, attrs, location, unknown_terms}"""
    if ref is None:
        return None

    noun = ref.get("noun")
    types = _lookup(noun, TYPE_LEXICON)
    if types is None:
        # 목적지가 수납면("냉장고", "싱크대")인 경우: 위치 사전에서 objectType을 찾는다
        place = _lookup(noun, LOCATION_LEXICON)
        types = [place] if place else None

    attrs, unknown = {}, []
    for m in (ref.get("modifiers") or []):
        hit = _lookup(m, ATTR_LEXICON)
        if hit:
            attrs[hit[0]] = hit[1]
        else:
            unknown.append(m)          # 사전에 없는 수식어는 무시하고 기록만

    loc_term = ref.get("location")
    location = _lookup(loc_term, LOCATION_LEXICON)
    if loc_term and location is None:
        unknown.append(loc_term)

    return {"noun": noun, "types": types, "attrs": attrs,
            "location": location, "unknown_terms": unknown}


def ground(plan):
    """plan 전체를 접지. 원본 표층 표현은 noun에 남겨 둔다."""
    out = dict(plan)
    for slot in ("target", "destination"):
        if plan.get(slot) is not None:
            out[slot] = ground_ref(plan[slot])
    return out
