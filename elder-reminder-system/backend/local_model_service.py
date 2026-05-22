"""
Local seq2seq reminder generation service (uses experiments/minimal_model output checkpoints).

Default model directory points to output_3. The model/tokenizer are cached in-process.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any


_BACKEND_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _BACKEND_DIR.parent
_MINIMAL_MODEL_DIR = _REPO_ROOT / "experiments" / "minimal_model"
if str(_MINIMAL_MODEL_DIR) not in sys.path:
    sys.path.insert(0, str(_MINIMAL_MODEL_DIR))

from dataset_loader import build_model_input
from generation_utils import enforce_output_constraints, merge_generate_kwargs


DEFAULT_LOCAL_MODEL_DIR = str(_MINIMAL_MODEL_DIR / "output_3")

_CACHED_MODEL = None
_CACHED_TOKENIZER = None
_CACHED_MODEL_DIR = None
_CACHED_DEVICE = None


def _get_local_model_dir() -> Path:
    model_dir = os.getenv("LOCAL_REMINDER_MODEL_DIR", DEFAULT_LOCAL_MODEL_DIR).strip()
    p = Path(model_dir)
    if not p.is_absolute():
        p = (_BACKEND_DIR / model_dir).resolve()
    return p


def _load_model_once(model_dir: Path):
    global _CACHED_MODEL, _CACHED_TOKENIZER, _CACHED_MODEL_DIR, _CACHED_DEVICE
    if (
        _CACHED_MODEL is not None
        and _CACHED_TOKENIZER is not None
        and _CACHED_MODEL_DIR == str(model_dir.resolve())
    ):
        return _CACHED_TOKENIZER, _CACHED_MODEL, _CACHED_DEVICE

    if not model_dir.is_dir():
        raise FileNotFoundError(f"Local model dir not found: {model_dir}")

    try:
        import torch
        from transformers import AutoModelForSeq2SeqLM, AutoTokenizer
    except ImportError as e:
        raise RuntimeError(f"Missing local-model dependencies: {e}") from e

    tokenizer = AutoTokenizer.from_pretrained(str(model_dir))
    model = AutoModelForSeq2SeqLM.from_pretrained(str(model_dir))
    if getattr(model.config, "tie_word_embeddings", False) and hasattr(model, "tie_weights"):
        model.tie_weights()

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model.to(device)
    model.eval()

    _CACHED_TOKENIZER = tokenizer
    _CACHED_MODEL = model
    _CACHED_MODEL_DIR = str(model_dir.resolve())
    _CACHED_DEVICE = device
    return tokenizer, model, device


def generate_reminder_with_local_model(
    user_request: str,
    scene: str,
    reminder_time: str,
    repeat_type: str,
    user_profile: dict[str, Any] | None,
) -> dict[str, Any]:
    """
    Generate reminder text from local fine-tuned model.
    Returns a structured result compatible with main.py hybrid flow.
    """
    try:
        import torch

        sample = {
            "scene": scene,
            "reminder_time": reminder_time,
            "repeat_type": repeat_type,
            "user_profile": user_profile or {},
            "user_request": user_request,
        }
        text_in = build_model_input(sample)
        model_dir = _get_local_model_dir()
        tokenizer, model, device = _load_model_once(model_dir)

        enc = tokenizer(text_in, return_tensors="pt", truncation=True, max_length=256)
        enc = {k: v.to(device) for k, v in enc.items()}
        start = model.config.decoder_start_token_id
        if start is None:
            start = tokenizer.pad_token_id
        gen_kw = merge_generate_kwargs(tokenizer, model, start, max_length=64, min_length=14)
        with torch.inference_mode():
            out_ids = model.generate(**enc, **gen_kw)
        raw = tokenizer.decode(out_ids[0], skip_special_tokens=True)
        reminder_text = enforce_output_constraints(text_in, raw)

        return {
            "success": True,
            "reminder_text": reminder_text,
            "style_tags": ["local-model", "elder-friendly"],
            "health_tip": "请按时完成提醒事项，规律作息更有帮助。",
            "generation_source": "local_model",
            "error": "",
        }
    except Exception as e:
        return {
            "success": False,
            "reminder_text": "",
            "style_tags": [],
            "health_tip": "",
            "generation_source": "local_model",
            "error": f"Local model generation failed: {e}",
        }


def warmup_local_model() -> dict[str, Any]:
    """
    Best-effort warmup for local model loading.
    Returns status dict and never raises, so startup behavior stays safe.
    """
    try:
        model_dir = _get_local_model_dir()
        _load_model_once(model_dir)
        return {"success": True, "model_dir": str(model_dir), "error": ""}
    except Exception as e:
        return {"success": False, "model_dir": "", "error": str(e)}

