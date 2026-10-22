# -*- coding: utf-8 -*-
"""
llm_backend.py — Qwen2.5-7B-Instruct 백엔드.

llm_plan.py의 call_model()이 이 모듈을 쓴다.
모델은 한 번만 로드하고 재사용한다(명령마다 로드하면 매우 느림).

재현성: do_sample=False(greedy). 같은 명령에 같은 plan이 나와야
영상과 로그가 어긋나지 않는다.
"""

import os
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

MODEL_ID = os.environ.get("HRI_MODEL", "Qwen/Qwen2.5-7B-Instruct")

_tok = None
_model = None


def load():
    global _tok, _model
    if _model is None:
        print(f"[llm] loading {MODEL_ID} ...", flush=True)
        _tok = AutoTokenizer.from_pretrained(MODEL_ID)
        _model = AutoModelForCausalLM.from_pretrained(
            MODEL_ID,
            torch_dtype=torch.float16,   # 3090은 bf16 지원이 제한적이라 fp16
            device_map="cuda:0",
        )
        _model.eval()
        print("[llm] loaded", flush=True)
    return _tok, _model


def chat(messages, max_new_tokens=200):
    tok, model = load()
    text = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    inputs = tok(text, return_tensors="pt").to(model.device)
    with torch.no_grad():
        out = model.generate(
            **inputs,
            max_new_tokens=max_new_tokens,
            do_sample=False,              # greedy: 재현 가능
            pad_token_id=tok.eos_token_id,
        )
    return tok.decode(out[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True)


def free():
    """시뮬레이터 렌더링 전에 GPU 메모리를 비울 때 사용."""
    global _tok, _model
    _tok = _model = None
    torch.cuda.empty_cache()
