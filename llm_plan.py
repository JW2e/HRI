# -*- coding: utf-8 -*-
"""
llm_plan.py — 명령 텍스트 → plan(JSON).

두 가지 모드
  stub : 사전(lexicon) 기반 규칙 파서. LLM 없이 파이프라인 전체를 돌려볼 때 사용.
  llm  : 실제 모델 호출. call_model()만 채우면 된다.

설계 원칙: LLM에 **장면 정보를 주지 않는다**. 명령에 적힌 것만 슬롯으로 옮기고,
명령에 없는 값은 null로 둔다. 장면과의 대조는 전적으로 검증기의 몫이다.
"""

import json
import re
from tables import TYPE_LEXICON, LOCATION_LEXICON, ATTR_LEXICON, SUPPORTED_ACTIONS

PLAN_SCHEMA = {
    "action": "fetch | move | unknown",
    "target": {"types": ["<objectType>"], "attrs": {}, "location": "<surfaceType> | null"},
    "destination": {"types": ["<surfaceType>"]},
}

SYSTEM_PROMPT = """You convert a household command into a JSON plan.
Rules:
- Output ONLY JSON. No prose, no markdown fence.
- Use the fields: action, target, destination.
- action must be one of: fetch, move, unknown. Use "unknown" if the command does
  not clearly name a supported action.
- Fill a slot ONLY from what the command literally says.
  If the command does not say it, set the slot to null. Never guess.
- You cannot see the room. Do not invent objects, counts, or places.
Schema: """ + json.dumps(PLAN_SCHEMA, ensure_ascii=False)

FEW_SHOT = [
    ("사과 가져다줘",
     {"action": "fetch", "target": {"types": ["Apple"], "attrs": {}, "location": None},
      "destination": None}),
    ("식탁 위 꽃병 가져다줘",
     {"action": "fetch", "target": {"types": ["Vase"], "attrs": {}, "location": "DiningTable"},
      "destination": None}),
    ("썬 사과를 접시에 올려줘",
     {"action": "move", "target": {"types": ["Apple"], "attrs": {"isSliced": True}, "location": None},
      "destination": {"types": ["Plate"]}}),
    ("이거 좀 치워줘",
     {"action": "move", "target": None, "destination": None}),
    ("방 좀 정리해줘",
     {"action": "unknown", "target": None, "destination": None}),
]


# ── stub: 사전 기반 규칙 파서 ────────────────────────────────
_MOVE_PAT = re.compile(r"(치워|올려|옮겨|넣어|갖다\s?놔|놓아|놔)")
_FETCH_PAT = re.compile(r"(가져|가져다|줘|주세요|집어)")


def _find_types(text):
    for word, types in TYPE_LEXICON.items():
        if word in text:
            return word, list(types)
    return None, None


def _find_location(text, before_word):
    """물체 단어 앞에 나온 위치 표현만 대상 위치로 인정."""
    head = text.split(before_word)[0] if before_word and before_word in text else ""
    for word, surface in LOCATION_LEXICON.items():
        if word in head:
            return surface
    return None


def _find_attrs(text):
    attrs = {}
    for word, (key, val) in ATTR_LEXICON.items():
        if word in text:
            attrs[key] = val
    return attrs


def stub_plan(command):
    word, types = _find_types(command)
    action = "move" if _MOVE_PAT.search(command) else ("fetch" if _FETCH_PAT.search(command) else "unknown")

    target = None
    if types:
        target = {"types": types, "attrs": _find_attrs(command),
                  "location": _find_location(command, word)}

    destination = None
    if action == "move":
        # "~에/~로 올려줘" 형태에서 목적지 추출
        m = re.search(r"([가-힣]+)\s?(?:에|으로|로)\s", command)
        if m:
            w = m.group(1)
            for key, surface in LOCATION_LEXICON.items():
                if key in w:
                    destination = {"types": [surface]}
                    break
            if destination is None:
                _, dtypes = _find_types(w)
                if dtypes:
                    destination = {"types": dtypes}

    return {"action": action, "target": target, "destination": destination}


# ── llm: 실제 모델 호출 ──────────────────────────────────────
def _build_messages(command):
    """instruct 모델이므로 few-shot을 대화 턴으로 준다(평문 이어쓰기보다 안정적)."""
    msgs = [{"role": "system", "content": SYSTEM_PROMPT}]
    for c, p in FEW_SHOT:
        msgs.append({"role": "user", "content": c})
        msgs.append({"role": "assistant", "content": json.dumps(p, ensure_ascii=False)})
    msgs.append({"role": "user", "content": command})
    return msgs


def call_model(command):
    from llm_backend import chat
    return chat(_build_messages(command))


def _extract_json(text):
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    start, depth = text.find("{"), 0
    for i in range(start, len(text)):
        depth += (text[i] == "{") - (text[i] == "}")
        if depth == 0:
            return json.loads(text[start:i + 1])
    raise ValueError("JSON을 찾지 못함")


def llm_plan(command, retries=2):
    last = None
    for _ in range(retries + 1):
        try:
            plan = _extract_json(call_model(command))
            if plan.get("action") in SUPPORTED_ACTIONS | {"unknown"}:
                return plan
            last = f"지원하지 않는 action: {plan.get('action')}"
        except Exception as e:                      # 파싱 실패 → 재시도
            last = str(e)
    return {"action": "unknown", "target": None, "destination": None,
            "_parse_error": last}


def make_plan(command, mode="stub"):
    return stub_plan(command) if mode == "stub" else llm_plan(command)
