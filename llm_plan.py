# -*- coding: utf-8 -*-
"""
llm_plan.py — 명령 텍스트 → plan(JSON).

중요: LLM은 objectType을 정하지 않는다. 명령에 나온 **한국어 표현 그대로**를
noun / modifiers / location에 담을 뿐이고, 기호 사전(grounding.py)이 그 말을
장면의 타입으로 접지한다. 이렇게 해야 LLM이 타입명이나 속성 키를 지어낼 수 없다.

두 가지 모드
  stub : 사전 기반 규칙 파서. LLM 없이 파이프라인 전체를 돌려볼 때 사용.
  llm  : 실제 모델 호출(llm_backend).

설계 원칙: LLM에 **장면 정보를 주지 않는다**. 명령에 적힌 것만 옮기고,
명령에 없는 값은 null로 둔다. 장면과의 대조는 전적으로 검증기의 몫이다.
"""

import json
import re
from tables import TYPE_LEXICON, LOCATION_LEXICON, ATTR_LEXICON, SUPPORTED_ACTIONS

PLAN_SCHEMA = {
    "action": "fetch | move | unknown",
    "target": {"noun": "<명령에 나온 물건 이름 그대로>",
               "modifiers": ["<물건을 꾸미는 말 그대로>"],
               "location": "<물건이 있다고 말한 장소 그대로> | null"},
    "destination": {"noun": "<물건을 둘 곳 이름 그대로>"},
}

SYSTEM_PROMPT = """You convert a Korean household command into a JSON plan.

Rules:
- Output ONLY JSON. No prose, no markdown fence.
- Fields: action, target, destination.
- action is one of: fetch (bring something), move (put something somewhere),
  unknown (the command does not clearly name either).
- Copy words from the command AS THEY APPEAR in Korean.
  Do NOT translate. Do NOT use English object class names.
- Fill a slot ONLY from what the command literally says.
  If the command does not say it, use null. Never guess.
- modifiers: only words that modify the object (e.g. 썬, 익힌). Empty list if none.
- location: only a place the command says the object IS AT. null otherwise.
- destination: only where the command says to PUT the object. null otherwise.
- You cannot see the room. Do not invent objects, counts, or places.

Schema: """ + json.dumps(PLAN_SCHEMA, ensure_ascii=False)

FEW_SHOT = [
    ("사과 가져다줘",
     {"action": "fetch", "target": {"noun": "사과", "modifiers": [], "location": None},
      "destination": None}),
    ("식탁 위 꽃병 가져다줘",
     {"action": "fetch", "target": {"noun": "꽃병", "modifiers": [], "location": "식탁"},
      "destination": None}),
    ("썬 사과를 접시에 올려줘",
     {"action": "move", "target": {"noun": "사과", "modifiers": ["썬"], "location": None},
      "destination": {"noun": "접시"}}),
    ("국자 좀 주세요",
     {"action": "fetch", "target": {"noun": "국자", "modifiers": [], "location": None},
      "destination": None}),
    ("이거 좀 치워줘",
     {"action": "move", "target": None, "destination": None}),
    ("방 좀 정리해줘",
     {"action": "unknown", "target": None, "destination": None}),
]


# ── stub: 사전 기반 규칙 파서 (LLM과 동일한 표층 형식을 출력) ──
_MOVE_PAT = re.compile(r"(치워|올려|옮겨|넣어|갖다\s?놔|놓아|놔)")
_FETCH_PAT = re.compile(r"(가져|집어|주세요|줘)")
_TIDY_PAT = re.compile(r"(정리|청소|치우기)")


def _find_noun(text):
    for word in TYPE_LEXICON:
        if word in text:
            return word
    return None


def _find_location(text, noun):
    head = text.split(noun)[0] if noun and noun in text else ""
    for word in LOCATION_LEXICON:
        if word in head:
            return word
    return None


def _find_modifiers(text):
    return [w for w in ATTR_LEXICON if w in text]


def stub_plan(command):
    noun = _find_noun(command)

    if _TIDY_PAT.search(command) and noun is None:
        action = "unknown"
    elif _MOVE_PAT.search(command):
        action = "move"
    elif _FETCH_PAT.search(command):
        action = "fetch"
    else:
        action = "unknown"

    target = None
    if noun:
        target = {"noun": noun, "modifiers": _find_modifiers(command),
                  "location": _find_location(command, noun)}

    destination = None
    if action == "move":
        m = re.search(r"([가-힣]+)\s?(?:에|으로|로)\s", command)
        if m and (m.group(1) in LOCATION_LEXICON or m.group(1) in TYPE_LEXICON):
            destination = {"noun": m.group(1), "modifiers": [], "location": None}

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
