# -*- coding: utf-8 -*-
"""
run_ours.py — 우리 시나리오 4개(+정상 변형 4개)를 팀원 파이프라인에 연결한다.

팀원 코드(run_pipeline.run_one)는 그대로 쓰고, 장면 공급자(ThorScenes/MockScenes)만
scenes/<id>.json 을 읽는 JsonScenes 로 바꾼다. 시뮬레이터는 export_scenes.py 가 한 번 돌려 둔 결과를 쓴다.

장면 범위(scope): 장면 원본(JSON)은 건드리지 않고, 읽을 때 시나리오가 의도한 범위만 남긴다.
  - 대상 타입 물체는 candidates(후보)만 남긴다. (꽃병 장면의 나머지 꽃병 2개 제외)
  - 목적지 타입 물체가 여럿이면 시나리오의 dest_id 하나만 남긴다. (pan: 영상이 쓴 조리대)

사용법
  python run_ours.py                    # stub 파서
  python run_ours.py --planner llm      # LLM 파서
"""
import argparse
import json
import os
import time

from run_pipeline import run_one
from utterance import make_attr_utterance
from verifier import first_issue


class JsonScenes:
    def __init__(self, scene_dir, dest_ids):
        self.dir = scene_dir
        self.dest_ids = dest_ids
        self.meta = {}

    def objects(self, scene):
        d = json.load(open(os.path.join(self.dir, scene + ".json"), encoding="utf-8"))
        self.meta[scene] = {"seed": d["seed"], "candidates": d["candidates"],
                            "fingerprint": d["fingerprint"]}
        keep, ot, dt = set(d["candidates"]), d["target_type"], d["destination_type"]
        dest_id = self.dest_ids.get(scene)
        out = []
        for o in d["objects"]:
            if o["objectType"] == ot and o["objectId"] not in keep:
                continue
            if o["objectType"] == dt and dest_id and o["objectId"] != dest_id:
                continue
            out.append(o)
        return out

    def close(self):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--planner", default="stub", choices=["stub", "llm"])
    ap.add_argument("--scenarios", default="scenarios_ours.json")
    ap.add_argument("--scene-dir", default="scenes")
    args = ap.parse_args()

    items = json.load(open(args.scenarios, encoding="utf-8"))
    scenes = JsonScenes(args.scene_dir, {i["scene"]: i["dest_id"] for i in items if i.get("dest_id")})

    logs, hit, reason_hit = [], 0, 0
    for item in items:
        rec = run_one(scenes, item, args.planner)
        rec["scene_meta"] = scenes.meta[item["scene"]]
        rec["planner"] = args.planner
        rec["utterance_attr"] = make_attr_utterance(first_issue(rec["verify"]))
        logs.append(rec)
        ok = rec["decision"] == rec["gold"]
        rok = rec["issue_reason"] == rec["gold_reason"]
        hit += ok
        reason_hit += rok
        p = rec["plan"]
        print(f'[{rec["id"]}] "{rec["command"]}"')
        print(f'  plan     : {json.dumps(p, ensure_ascii=False)}')
        print(f'  decision : {rec["decision"]} (정답 {rec["gold"]}) {"O" if ok else "X"}'
              f' | 사유 {rec["issue_reason"] or "-"} (정답 {rec["gold_reason"] or "-"}) {"O" if rok else "X"}'
              f' | witness {len(rec["witness"])}개')
        if rec.get("utterance_attr"):
            print(f'  attr     : {rec["utterance_attr"]}')
        if rec["utterance_grounded"]:
            print(f'  grounded : {rec["utterance_grounded"]}')

    n = len(items)
    print(f"\n결정 정확도 {hit}/{n} | 사유 정확도 {reason_hit}/{n}")
    os.makedirs("logs", exist_ok=True)
    path = os.path.join("logs", f"run_ours_{args.planner}_{time.strftime('%Y%m%d_%H%M%S')}.json")
    json.dump(logs, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("로그 저장:", path)


if __name__ == "__main__":
    main()
