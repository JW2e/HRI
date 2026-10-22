# -*- coding: utf-8 -*-
"""
utterance.py — 검증 결과를 두 조건의 발화로 변환.

plain    : 일반 되묻기 (근거 없음, 모든 사유에 동일)
grounded : 근거 제시형 되묻기 (검증기가 찾은 사유를 그대로 채움)

grounded 문장은 LLM이 생성하지 않는다. 술어 평가 결과에서 기계적으로 만들어지므로
"설명이 실제 판정 근거에서 나온다"는 주장이 성립한다.

템플릿의 {label#이} 는 받침에 따라 이/가를 자동 선택한다.
"""

import re
from tables import UTTERANCE, attach_josa, label_ko

_FIELD = re.compile(r"\{(\w+)(?:#(\w+))?\}")


def render(template, fields):
    def sub(m):
        name, josa = m.group(1), m.group(2)
        val = str(fields.get(name, ""))
        return attach_josa(val, josa) if josa else val
    return _FIELD.sub(sub, template)


def reason_key(issue):
    """이유 코드. missing은 슬롯별로 문장이 달라 슬롯까지 붙인다."""
    reason = issue.get("reason") or "ambiguous"
    if reason == "missing":
        return f'missing:{issue.get("slot", "target")}'
    return reason


def make_utterances(issue):
    """issue: verifier.first_issue()의 반환값. 없으면 (None, None)."""
    if issue is None:
        return None, None

    key = reason_key(issue)
    tpl = UTTERANCE.get(key) or UTTERANCE["ambiguous"]

    fields = {
        "label": label_ko(issue.get("types") or []),
        "n": issue.get("n", len(issue.get("witness", []))),
        "place": label_ko(issue["place"]) if issue.get("place") else "",
        "term": issue.get("term") or "",
    }
    return render(tpl["plain"], fields), render(tpl["grounded"], fields)
