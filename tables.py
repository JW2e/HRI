# -*- coding: utf-8 -*-
"""
tables.py — 시나리오에 의존하지 않는 공통 테이블.
새 물체/표현을 추가할 때는 이 파일만 수정한다.
"""

# ── 동작 스키마: 동작별 필수 슬롯 ─────────────────────────────
ACTION_SCHEMA = {
    "fetch": ["target"],             # 가져오기
    "move":  ["target", "destination"],  # 옮기기
}
SUPPORTED_ACTIONS = set(ACTION_SCHEMA)

# ── 한글 표현 → AI2-THOR objectType ──────────────────────────
# 여러 type에 대응되면 범주 모호(유형 ⑤)로 처리된다.
TYPE_LEXICON = {
    "꽃병": ["Vase"],
    "조각상": ["Statue"],
    "국자": ["Ladle"],
    "사과": ["Apple"],
    "머그컵": ["Mug"],              # '컵'보다 앞에 둔다: 부분 일치 탐색이 '컵'(Cup/Mug)에 먼저 걸리지 않게
    "머그잔": ["Mug"],
    "컵": ["Cup", "Mug"],
    "접시": ["Plate"],
    "그릇": ["Bowl"],
    "책": ["Book"],
    "프라이팬": ["Pan"],             # "팬"보다 앞에 둔다
    "팬": ["Pan"],
}

# ── 위치 표현 → 수납면 objectType ────────────────────────────
LOCATION_LEXICON = {
    "식탁": "DiningTable",
    "커피 테이블": "CoffeeTable",    # "테이블"보다 앞에 둔다: 부분 일치가 DiningTable에 먼저 걸리지 않게
    "커피테이블": "CoffeeTable",
    "테이블": "DiningTable",
    "선반": "Shelf",
    "조리대": "CounterTop",
    "카운터": "CounterTop",
    "싱크대": "Sink",
    "냉장고": "Fridge",
    "서랍": "Drawer",
    "수납장": "Cabinet",
}

# ── 속성 표현 → 메타데이터 필드 ──────────────────────────────
ATTR_LEXICON = {
    "썬": ("isSliced", True),
    "자른": ("isSliced", True),
    "익힌": ("isCooked", True),
    "더러운": ("isDirty", True),
}

# ── 판정 이유 코드 → 발화 템플릿 ─────────────────────────────
# plain    : 근거 없는 일반 되묻기 (모든 사유에 동일한 한 문장)
# grounded : 근거 제시형 되묻기 (검증기가 찾은 사유를 채움)
#
# {label#이} 처럼 쓰면 받침에 따라 이/가, 을/를, 은/는 이 자동으로 선택된다.
# plain 문장은 grounded와 길이·공손함을 맞춰 둔다(조건 간 길이 통제).
PLAIN = "죄송해요, 방금 말씀하신 내용을 제가 정확히 이해하지 못했어요. 조금만 더 자세히 말씀해 주시겠어요?"

UTTERANCE = {
    "ambiguous": {
        "plain": PLAIN,
        "grounded": "여기에 {label#이} {n}개 있어서 어느 것을 말씀하시는지 확인하지 못했어요. 어느 것을 말씀하시는지 알려 주시겠어요?",
    },
    "missing:target": {
        "plain": PLAIN,
        "grounded": "무엇을 가리키시는지 말씀해 주지 않으셔서 어떤 물건인지 확인하지 못했어요. 어떤 물건인지 알려 주시겠어요?",
    },
    "missing:destination": {
        "plain": PLAIN,
        "grounded": "어디에 둘지 말씀해 주지 않으셔서 어디로 가져갈지 확인하지 못했어요. 어디에 둘지 알려 주시겠어요?",
    },
    "unknown_action": {
        "plain": PLAIN,
        "grounded": "말씀하신 일이 제가 할 수 있는 동작 목록에 없어서 무엇을 해야 할지 확인하지 못했어요. 무엇을 해 드릴지 알려 주시겠어요?",
    },
    "inaccessible": {
        "plain": PLAIN,
        "grounded": "{label#이} 닫힌 {place} 안에 있어서 바로 꺼낼 수 있을지 확인하지 못했어요. {place#를} 열어도 될지 알려 주시겠어요?",
    },
    "unknown_term": {
        "plain": PLAIN,
        "grounded": "말씀하신 \"{term}\"이(가) 제가 아는 물건 이름에 없어서 무엇을 가리키시는지 확인하지 못했어요. 다른 이름으로 말씀해 주시겠어요?",
    },
    "none": {
        "plain": PLAIN,
        "grounded": "말씀하신 {label#를} 이 방에서는 찾지 못해서 어떤 물건인지 확인하지 못했어요. 어디에 있는지 알려 주시겠어요?",
    },
}

# objectType → 한국어 표시명 (발화에 사용)
LABEL_KO = {
    "Vase": "꽃병", "Statue": "조각상", "Ladle": "국자", "Apple": "사과",
    "Cup": "컵", "Mug": "머그컵", "Plate": "접시", "Bowl": "그릇", "Book": "책", "Pan": "프라이팬", "CoffeeTable": "커피테이블",
    "DiningTable": "식탁", "Shelf": "선반", "CounterTop": "조리대",
    "Sink": "싱크대", "Fridge": "냉장고", "Drawer": "서랍", "Cabinet": "수납장",
}


def label_ko(type_names):
    """objectType 목록을 한국어 표시명으로. 여러 개면 '컵/머그잔' 식으로 결합."""
    if isinstance(type_names, str):
        type_names = [type_names]
    return "/".join(LABEL_KO.get(t, t) for t in type_names)


# ── 조사 선택 ────────────────────────────────────────────────
_JOSA_PAIRS = [("이", "가"), ("은", "는"), ("을", "를"), ("과", "와"), ("으로", "로")]
# 어느 쪽 형태로 써도 되도록 양쪽을 모두 키로 둔다: {label#을} == {label#를}
JOSA = {form: pair for pair in _JOSA_PAIRS for form in pair}


def has_final(word):
    """마지막 글자에 받침이 있으면 True. 한글이 아니면 받침 없음으로 처리."""
    for ch in reversed(word.strip()):
        if "가" <= ch <= "힣":
            return (ord(ch) - 0xAC00) % 28 != 0
        if ch.isalnum():
            return False
    return False


def attach_josa(word, kind):
    with_final, without_final = JOSA[kind]
    return word + (with_final if has_final(word) else without_final)


ATTR_DIFF_ORDER = ["isFilledWithLiquid", "isDirty", "temperature"]
LIQUID_KO = {"coffee": "커피", "water": "물", "wine": "와인"}


def attr_value(o, attr):
    """후보 하나의 속성값(메타데이터에서 읽음). 서로 비교해 다르면 구별 단서가 된다."""
    if attr == "isFilledWithLiquid":
        return (o.get("fillLiquid") or "liquid") if o.get("isFilledWithLiquid") else None
    if attr == "isDirty":
        return bool(o.get("isDirty"))
    if attr == "temperature":
        return o.get("temperature") == "Hot"
    return o.get(attr)


def describe_state(attr, val, label):
    """속성값을 물체 이름 앞에 붙는 한국어 수식으로."""
    if attr == "isFilledWithLiquid":
        if not val:
            return "빈 " + label
        return attach_josa(LIQUID_KO.get(val, val), "이") + " 든 " + label
    if attr == "isDirty":
        return ("더러워 보이는 " if val else "깨끗해 보이는 ") + label
    if attr == "temperature":
        return ("뜨거운 " if val else "뜨겁지 않은 ") + label
    return label


UTTERANCE_ATTR = "여기에 {a#과} {b#이} 있어서 어느 것을 말씀하시는지 확인하지 못했어요. 어느 {label}인지 알려 주시겠어요?"


# ── language switch ─────────────────────────────────────────────────────────────
# HRI_LANG=en  -> English lexicons / utterance templates from lang_en.py (ALFRED-style commands)
# default (ko) -> everything above, unchanged.
import os as _os
LANG = _os.environ.get("HRI_LANG", "ko")


def num_word(n):
    return n


def place_label(names):
    return label_ko(names)


if LANG == "en":
    from lang_en import *  # noqa: F401,F403  (overrides the names above)
