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
