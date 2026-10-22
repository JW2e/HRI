# -*- coding: utf-8 -*-
"""
run_pipeline.py — 명령 → plan → 검증 → 분기 → 발화 → 로그.

사용법
  python run_pipeline.py --mock                 # AI2-THOR 없이 모의 장면으로 확인
  python run_pipeline.py                        # AI2-THOR 실제 장면, stub 파서
  python run_pipeline.py --planner llm          # LLM 파서 (call_model 구현 후)

출력
  logs/run_<타임스탬프>.json   영상 제작 스크립트는 이 파일만 읽는다.
"""

import argparse
import json
import os
import time

from llm_plan import make_plan
from utterance import make_utterances
from verifier import verify, decide, first_issue


# ── 장면 공급자 ──────────────────────────────────────────────
class ThorScenes:
    def __init__(self, width=640, height=360):
        from ai2thor.controller import Controller
        from ai2thor.platform import CloudRendering
        self.c = Controller(platform=CloudRendering, gpu_device=0,
                            width=width, height=height)
        self._cur = None

    def objects(self, scene):
        if scene != self._cur:
            self.c.reset(scene)
            self._cur = scene
        return self.c.last_event.metadata["objects"]

    def close(self):
        self.c.stop()


class MockScenes:
    """검증기 로직만 확인하기 위한 모의 장면."""
    DATA = {
        "FloorPlan1": [
            {"objectId": "Vase|A", "objectType": "Vase", "pickupable": True,
             "parentReceptacles": ["Shelf|+01.75|+00.55|-02.56"]},
            {"objectId": "Vase|B", "objectType": "Vase", "pickupable": True,
             "parentReceptacles": ["Shelf|+01.75|+00.55|-02.56"]},
            {"objectId": "Apple|A", "objectType": "Apple", "pickupable": True,
             "isSliced": False, "parentReceptacles": ["CounterTop|+00.1|+00.9|-00.2"]},
            {"objectId": "Shelf|+01.75|+00.55|-02.56", "objectType": "Shelf",
             "openable": False, "isOpen": False},
            {"objectId": "CounterTop|+00.1|+00.9|-00.2", "objectType": "CounterTop",
             "openable": False, "isOpen": False},
        ],
        "FloorPlan7": [
            {"objectId": "Statue|A", "objectType": "Statue", "pickupable": True,
             "parentReceptacles": ["DiningTable|+01.0|+00.7|+00.5"]},
            {"objectId": "Statue|B", "objectType": "Statue", "pickupable": True,
             "parentReceptacles": ["Shelf|+02.0|+00.6|-01.0"]},
            {"objectId": "Mug|A", "objectType": "Mug", "pickupable": True,
             "parentReceptacles": ["Cabinet|+01.2|+01.8|-00.3"]},
            {"objectId": "DiningTable|+01.0|+00.7|+00.5", "objectType": "DiningTable",
             "openable": False, "isOpen": False},
            {"objectId": "Shelf|+02.0|+00.6|-01.0", "objectType": "Shelf",
             "openable": False, "isOpen": False},
            {"objectId": "Cabinet|+01.2|+01.8|-00.3", "objectType": "Cabinet",
             "openable": True, "isOpen": False},
        ],
        "FloorPlan27": [
            {"objectId": "Ladle|A", "objectType": "Ladle", "pickupable": True,
             "parentReceptacles": ["CounterTop|+00.5|+00.9|+00.1"]},
            {"objectId": "Ladle|B", "objectType": "Ladle", "pickupable": True,
             "parentReceptacles": ["Sink|+01.5|+00.9|+00.4"]},
            {"objectId": "CounterTop|+00.5|+00.9|+00.1", "objectType": "CounterTop",
             "openable": False, "isOpen": False},
            {"objectId": "Sink|+01.5|+00.9|+00.4", "objectType": "Sink",
             "openable": False, "isOpen": False},
        ],
    }

    def objects(self, scene):
        return self.DATA.get(scene, [])

    def close(self):
        pass


# ── 한 건 실행 ───────────────────────────────────────────────
def run_one(scenes, item, planner):
    objs = scenes.objects(item["scene"])
    plan = make_plan(item["command"], mode=planner)
    results = verify(objs, plan)
    decision = decide(results)
    issue = first_issue(results)
    plain, grounded = make_utterances(issue)

    return {
        "id": item["id"],
        "scene": item["scene"],
        "command": item["command"],
        "plan": plan,
        "verify": results,
        "decision": decision,
        "issue_reason": (issue or {}).get("reason", ""),
        "witness": (issue or {}).get("witness", []),
        "utterance_plain": plain,
        "utterance_grounded": grounded,
        "gold": item.get("gold"),
        "gold_reason": item.get("gold_reason", ""),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock", action="store_true", help="AI2-THOR 없이 모의 장면 사용")
    ap.add_argument("--planner", default="stub", choices=["stub", "llm"])
    ap.add_argument("--scenarios", default="scenarios.json")
    args = ap.parse_args()

    items = json.load(open(args.scenarios, encoding="utf-8"))
    scenes = MockScenes() if args.mock else ThorScenes()

    logs, hit, reason_hit = [], 0, 0
    for item in items:
        rec = run_one(scenes, item, args.planner)
        logs.append(rec)

        ok = rec["decision"] == rec["gold"]
        rok = rec["issue_reason"] == rec["gold_reason"]
        hit += ok
        reason_hit += rok

        print(f'[{rec["id"]}] {rec["scene"]}  "{rec["command"]}"')
        print(f'   plan     : {json.dumps(rec["plan"], ensure_ascii=False)}')
        print(f'   verify   : ' + ", ".join(
            f'{r["predicate"]}({",".join(str(a) for a in r["args"])})={r["value"]}'
            for r in rec["verify"]))
        print(f'   decision : {rec["decision"]} (정답 {rec["gold"]}) {"O" if ok else "X"}'
              f' | 사유 {rec["issue_reason"] or "-"} (정답 {rec["gold_reason"] or "-"})'
              f' {"O" if rok else "X"}')
        if rec["witness"]:
            print(f'   witness  : {rec["witness"]}')
        if rec["utterance_grounded"]:
            print(f'   plain    : {rec["utterance_plain"]}')
            print(f'   grounded : {rec["utterance_grounded"]}')
        print()

    scenes.close()
    n = len(items)
    print(f"결정 정확도 {hit}/{n}  |  사유 정확도 {reason_hit}/{n}")

    os.makedirs("logs", exist_ok=True)
    path = os.path.join("logs", f"run_{time.strftime('%Y%m%d_%H%M%S')}.json")
    json.dump(logs, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("로그 저장:", path)


if __name__ == "__main__":
    main()
