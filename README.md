# Why Am I Asking? — 영어 되묻기 실험

같은 장면에서 로봇이 같은 명령을 받고 되물을 때, 장면에서 확인한 근거를 설명하는지에 따라 발화를 비교한다. 이 브랜치에는 최종 보고서의 영어 Plain·Grounded 조건을 생성하는 코드와 영상 제작에 사용한 판정 로그가 있다.

## 실험 조건

| 조건 | 꽃병 시나리오의 실제 발화 |
| --- | --- |
| Plain | Sorry, I'm not sure what you meant. Could you clarify? |
| Grounded | Sorry, there are two vases here, so I'm not sure which one you meant. Could you tell me which one? |

영어 명령은 규칙 기반 파서(`stub`)로 처리한다. 검증기는 사전에서 대상 타입을 찾고 장면의 후보 수를 확인한다. 후보가 둘이면 `unique = UNKNOWN`이므로 되묻는다. Grounded는 후보 수와 물체 이름을 영어 템플릿에 넣는다. 속성 차이를 설명하는 발화는 영어 실험에서 사용하지 않는다.

## 판정과 발화 재현

프로젝트 루트에서 실행한다. 저장된 장면 JSON을 사용하므로 이 단계에서는 시뮬레이터를 실행하거나 LLM을 내려받을 필요가 없다.

```bash
HRI_LANG=en python3 run_ours.py --planner stub --scenarios scenarios_ours_en.json
```

그릇·머그·꽃병·팬의 모호한 장면 4개에서는 `ask`, 후보를 하나로 줄인 정상 변형 4개에서는 `execute`가 기대된다. 원본 로그에서 판정과 사유는 각각 8/8이다. 실행 시 새 로그의 경로가 출력된다. [영상 제작에 사용한 기준 로그](results_en/logs/run_ours_stub_20261201_090301.json)

## 영상 생성

AI2-THOR와 그래픽 디스플레이가 준비된 렌더링 환경에서 실행한다. 서버에서 Xvfb 래퍼로 AI2-THOR를 실행하는 경우 아래 Python 명령을 같은 환경에서 실행한다.

```bash
HRI_LANG=en python3 video_engine.py --log results_en/logs/run_ours_stub_20261201_090301.json --outdir videos
```

엔진은 시나리오마다 시뮬레이션 프레임을 캐시에 저장하고 같은 프레임에 두 조건의 자막을 각각 합성한다. `--only vase_F206`으로 한 장면만 생성할 수 있다. 첫 정지 구간의 길이는 `HRI_NI`로 지정한다(8 fps, 기본 8프레임). 3초 버전은 `HRI_NI=24`를 사용한다. 팬·꽃병의 경로와 카메라 설정은 [cfg_override](cfg_override)에 있다.

## 구현과 자료

- [영어 시나리오](scenarios_ours_en.json) · [저장된 장면](scenes) · [실험 실행](run_ours.py)
- [계획 생성](llm_plan.py) · [접지](grounding.py) · [기호 검증](verifier.py)
- [영어 사전과 발화 템플릿](lang_en.py) · [발화 생성](utterance.py) · [영상 합성](video_engine.py)

---

## 초기 한국어 파이프라인 및 개발 기록

아래는 초기 버전의 설계와 개발 과정을 보존한 기록이다. 영어 실험 재현에는 위의 명령과 기준 로그를 사용한다.

# HRI 파이프라인 뼈대

명령 → plan → 기호적 검증 → 분기 → 두 조건 발화 → 로그

## 파일

| 파일 | 역할 | 시나리오 의존 |
|---|---|---|
| `tables.py` | 동작 스키마, 한글↔objectType 사전, 발화 템플릿, 조사 처리 | 없음 (사전만 증가) |
| `verifier.py` | 술어 4개 (`known_action`, `specified`, `unique`, `accessible`) | 없음 |
| `utterance.py` | 판정 결과 → plain / grounded 문장 | 없음 |
| `llm_plan.py` | 명령 → plan JSON (stub 파서 + LLM 자리) | 없음 |
| `scenarios.json` | 장면·명령·정답 라벨 | **여기만 수정** |
| `run_pipeline.py` | 반복 실행, 정확도 집계, 로그 저장 | 없음 |

## 실행

```bash
python run_pipeline.py --mock          # AI2-THOR 없이 모의 장면으로 로직 확인
python run_pipeline.py                 # AI2-THOR 실제 장면 + stub 파서
python run_pipeline.py --planner llm   # call_model() 구현 후
```

로그는 `logs/run_*.json`에 저장된다. **영상 제작 스크립트는 이 로그만 읽는다.**
LLM은 같은 명령에도 다른 plan을 낼 수 있으므로, 영상은 반드시 저장된 로그 기준으로 만든다.

## 설계 메모

- LLM에는 **명령만** 준다. 장면 정보를 주지 않아야 검증기가 판정 주체가 된다.
- `grounded` 문장은 LLM이 쓰지 않는다. 술어 평가 결과에서 기계적으로 생성된다.
- `plain` 문장은 모든 사유에 동일하며, `grounded`와 길이·공손함을 맞춰 두었다
  (조건 간 길이 confound 완화). 최종 문장은 파일럿에서 조정.
- `visible` 필드는 쓰지 않는다. 에이전트 위치에 따라 값이 바뀌어 판정이 흔들린다.

## LLM (Qwen2.5-7B-Instruct)

```bash
pip install -U transformers accelerate
python run_pipeline.py --planner llm
```

- fp16으로 약 15GB. RTX 3090 24GB에 올라가지만 **AI2-THOR 렌더링과 동시 사용은 피한다.**
  LLM으로 plan을 먼저 전부 만들어 로그로 저장하고, 그다음 렌더링하는 2단계로 분리할 것.
  (`llm_backend.free()`로 모델을 내린 뒤 렌더링)
- 메모리가 모자라면 4bit: `pip install bitsandbytes` 후 `llm_backend.py`의
  `from_pretrained`에 `load_in_4bit=True`를 추가.
- `do_sample=False`(greedy)로 고정해 두었다. 같은 명령에 같은 plan이 나와야
  저장된 로그와 영상이 어긋나지 않는다.
- 모델 다운로드는 huggingface.co 접근이 필요하다. 막혀 있으면 TA에 문의.

## 다음 할 일

1. `MockScenes` 대신 실제 AI2-THOR로 실행 → `objectType` 이름이 사전과 맞는지 확인
2. `call_model()` 구현 (API든 오픈소스든 먼저 붙는 쪽)
3. 명령 30~40개 + 정답 라벨 → 판정 정확도 집계 (발표 슬라이드 1장)
4. 장면 확정 후 `scenarios.json` 교체
5. 로그를 읽어 영상 생성하는 `render_video.py`

## 알려진 한계

- 장면 지식은 시뮬레이터가 주는 정답 정보다. 지각(인식) 단계가 없다.
- 술어 4개, 모호성 유형 4종만 다룬다.
- stub 파서는 사전 매칭이라 "정리해줘"의 "줘"를 fetch로 잘못 읽는다. LLM 연결 시 해소 대상.

## 새 서버에서 환경 복구
1. VESSL workspace 생성 (yonsei-ai-gpu, GPU 1장, PyTorch 2.3.1 이미지)
2. `bash notebooks/setup_vulkan.sh`   # NVIDIA Vulkan (AI2-THOR 렌더링용)
3. 패키지 설치
   pip install ai2thor imageio imageio-ffmpeg
   pip install --ignore-installed blinker
   pip install "transformers<4.49" accelerate   # PyTorch 2.3 호환
4. 확인: `python run_pipeline.py --mock`

---

## 영상 제작 (yeonhee 브랜치)

시나리오 4개(그릇·머그·꽃병·팬)의 되묻기 영상을 파이프라인 로그에서 자동으로 만든다. 시나리오별로 문장이나 동작을 직접 쓰지 않고, 검증기 결과가 문장이 되고 그 문장이 자막이 된다.

### 시나리오

| id | 장면 | 명령(영어) | 후보가 다른 점 | attr 문장 |
|---|---|---|---|---|
| bowl_F6 | FloorPlan6 | Place the bowl in the fridge | 한 그릇만 `isDirty` | 있음 |
| mug_F1 | FloorPlan1 | Move the mug to the sink | 한 컵만 커피가 듦 | 있음 |
| vase_F206 | FloorPlan206 | Move the vase to the coffee table | 메타데이터상 차이 없음(색만 다름) | 없음 |
| pan_F8 | FloorPlan8 | Place the pan on the counter | 한 팬만 `Hot` | 있음 |

한국어 명령은 `scenarios_ours.json`에 있다. `<id>_normal`은 후보가 1개인 정상 변형이며 판정만 확인한다(영상 없음).

### 흐름

```
export_scenes.py → scenes/<id>.json → run_ours.py → logs/run_ours_*.json → video_engine.py → videos/*.mp4
                                        (run_pipeline.run_one 재사용,
                                         장면 공급자만 JSON 읽기로 교체)
```

발화는 세 가지다.

- `plain`: 근거 없는 일반 되묻기 (고정 문장)
- `grounded`: 후보 개수만 말함
- `attr`: 후보가 다른 속성을 말함. 검증기의 `unique` 술어가 `differs_on`을 내보내고 `utterance.make_attr_utterance`가 문장을 채운다. 비교 순서는 액체, 더러움, 온도.

### 이 브랜치에서 바뀐 것

| 파일 | 구분 | 내용 |
|---|---|---|
| `verifier.py` | 수정 | `differs_on()` 추가. 판정 로직은 그대로 |
| `utterance.py` | 수정 | `make_attr_utterance()` 추가. 기존 plain/grounded 그대로 |
| `tables.py` | 수정 | 속성 비교 함수(`attr_value`, `describe_state`), 템플릿, 라벨 머그컵 |
| `grounding.py` | 수정 | 접지 보강 |
| `run_ours.py`, `export_scenes.py`, `scenarios_ours.json`, `scenes/` | 새 파일 | 우리 시나리오 실행과 장면 저장 |
| `scene_setup.py` | 새 파일 | 시나리오별 장면 세팅 |
| `video_engine.py` | 새 파일 | 시뮬레이션 캐시와 영상 합성 |
| `run_sims.py` | 새 파일 | 시뮬레이터가 멈출 때 자동 재시도 |

속성 문장을 추가한 뒤에도 결정 8/8, 사유 8/8이며 판정·witness·plain 문장은 이전 로그와 같다.

### 영상 만드는 법

```
python3 run_ours.py                        # 판정과 문장 로그 생성 (--planner llm 가능)
bash <thor 실행 스크립트> video_engine.py --log logs/<로그>.json [--only mug_F1] [--resim]
```

- 시뮬레이션은 시나리오당 한 번만 하고 `sim_cache/`에 저장한다. 조건별 영상은 같은 프레임에 자막만 바꿔 합성한다.
- 타임라인: 처음 정지 1초, 3인칭 이동, 1인칭 전환, 되묻기 정지 6초. 8fps, 720×720. 상수는 `video_engine.py` 위쪽(`FPS`, `NI`, `NH`).
- 팬의 김은 PIL 오버레이이며 모든 조건에 같다.
- 시뮬레이터가 특정 칸에서 멈추면 `python3 run_sims.py <로그> <id>`로 그 칸을 건너뛰고 재시도한다.

### 환경과 주의

- AI2-THOR는 화면이 필요하므로 xvfb로 실행한다. 한글 자막에는 `fonts-nanum`이 필요하다.
- `sim_cache/`, `videos/`는 용량이 커서 git에 올리지 않는다. 로그와 장면 JSON(`scenes/`)이 있으면 다시 만들 수 있다.
- 꽃병은 속성 차이가 없어 `attr` 영상이 없다. 정답(gold) 라벨은 임시이고, LLM 파서와 명령을 달리 표현했을 때의 평가는 아직 하지 않았다.
