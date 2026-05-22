"""
Compare generation methods on the same test split.

Methods:
  1) template-based (rule generator): reminder_generator.generate_reminder_extended
  2) seq2seq (local model): local_model_service.generate_reminder_with_local_model
  3) llm (optional): llm_service.generate_reminder_with_llm (only if DASHSCOPE_API_KEY is set)

Metrics:
  - BLEU (character-level, sentence-level average)
  - Semantic similarity (optional; sentence-transformers cosine mean).
    If the embedding model cannot be loaded (e.g. offline), we report N/A.

Usage:
  python compare_generation_methods.py

This script is designed for thesis reproducibility; it prints a small table.
"""

from __future__ import annotations

import json
import os
import random
from pathlib import Path
from typing import Any

from reminder_generator import generate_reminder_extended
from local_model_service import _load_model_once  # type: ignore

try:
    from llm_service import generate_reminder_with_llm
except Exception:
    generate_reminder_with_llm = None  # type: ignore[assignment]


DATASET_PATH = Path(__file__).parent / "dataset.json"

# Same split idea as experiments/minimal_model: seed=42, 8:1:1
SEED = int(os.getenv("CMP_SEED", "42"))
TEST_RATIO = float(os.getenv("CMP_TEST_RATIO", "0.1"))
MAX_SAMPLES = int(os.getenv("CMP_MAX_SAMPLES", "500"))

# Use the same checkpoint as the thesis offline eval by default.
DEFAULT_SEQ2SEQ_MODEL_DIR = (
    Path(__file__).resolve().parent.parent
    / "experiments"
    / "minimal_model"
    / "checkpoints"
    / "mt5-small-reminder"
)

# Optional semantic similarity (disabled by default to avoid hanging on offline model download).
ENABLE_SEMANTIC = os.getenv("ENABLE_SEMANTIC", "").strip() == "1"
SEMANTIC_MODEL = os.getenv("SEMANTIC_MODEL", "paraphrase-multilingual-MiniLM-L12-v2").strip()


def _tokenize_char(s: str) -> list[str]:
    s = (s or "").replace(" ", "").strip()
    return list(s) if s else []


def _bleu_char_corpus(refs: list[str], hyps: list[str]) -> float:
    """
    Character-level BLEU using sacrebleu corpus_bleu (0-100).
    Matches the scale used in experiments/minimal_model/evaluate.py.
    """
    from sacrebleu import corpus_bleu

    def char_space(s: str) -> str:
        return " ".join(_tokenize_char(s))

    sys_c = [char_space(h) for h in hyps]
    ref_c = [char_space(r) for r in refs]
    return float(corpus_bleu(sys_c, [ref_c]).score)


def _semantic_cosine_mean(refs: list[str], hyps: list[str]) -> float | None:
    if not ENABLE_SEMANTIC:
        return None
    try:
        from sentence_transformers import SentenceTransformer
        import torch.nn.functional as F
    except Exception:
        return None

    try:
        m = SentenceTransformer(SEMANTIC_MODEL)
        er = m.encode(refs, convert_to_tensor=True, show_progress_bar=False)
        eh = m.encode(hyps, convert_to_tensor=True, show_progress_bar=False)
        er = F.normalize(er, dim=-1)
        eh = F.normalize(eh, dim=-1)
        sims = (er * eh).sum(dim=-1)
        return float(sims.mean().cpu().item())
    except Exception:
        return None


def _load_samples() -> list[dict[str, Any]]:
    data = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        return []
    if MAX_SAMPLES and len(data) > MAX_SAMPLES:
        rng = random.Random(SEED)
        data = rng.sample(data, MAX_SAMPLES)
    return data


def _test_split(samples: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rng = random.Random(SEED)
    items = list(samples)
    rng.shuffle(items)
    n_test = max(1, int(len(items) * TEST_RATIO))
    return items[-n_test:]


def _gen_template(s: dict[str, Any]) -> str:
    text, _, _ = generate_reminder_extended(
        user_request=s.get("user_request", ""),
        scene=s.get("scene", "general"),
        reminder_time=s.get("reminder_time", ""),
        repeat_type=s.get("repeat_type", "once"),
        user_profile=s.get("user_profile") or {},
    )
    return str(text or "")


def _gen_seq2seq(s: dict[str, Any]) -> str:
    # Fallback single-sample path (kept for simplicity; main() uses batched generation).
    from local_model_service import generate_reminder_with_local_model

    r = generate_reminder_with_local_model(
        user_request=s.get("user_request", ""),
        scene=s.get("scene", "general"),
        reminder_time=s.get("reminder_time", ""),
        repeat_type=s.get("repeat_type", "once"),
        user_profile=s.get("user_profile") or {},
    )
    return str((r.get("reminder_text") if isinstance(r, dict) else "") or "")


def _gen_seq2seq_batch(test: list[dict[str, Any]], batch_size: int = 8) -> list[str]:
    """
    Batched local-model generation for speed (similar to experiments/minimal_model/evaluate.py).
    """
    # Import minimal_model utilities (already on sys.path inside local_model_service).
    from dataset_loader import build_model_input  # type: ignore
    from generation_utils import enforce_output_constraints, merge_generate_kwargs  # type: ignore

    import torch

    model_dir = DEFAULT_SEQ2SEQ_MODEL_DIR
    tokenizer, model, device = _load_model_once(model_dir)

    texts_in: list[str] = []
    for s in test:
        sample = {
            "scene": s.get("scene", "general"),
            "reminder_time": s.get("reminder_time", ""),
            "repeat_type": s.get("repeat_type", "once"),
            "user_profile": s.get("user_profile") or {},
            "user_request": s.get("user_request", ""),
        }
        texts_in.append(build_model_input(sample))

    hyps: list[str] = []
    for i in range(0, len(texts_in), batch_size):
        batch_in = texts_in[i : i + batch_size]
        enc = tokenizer(
            batch_in,
            return_tensors="pt",
            padding=True,
            truncation=True,
            max_length=256,
        )
        enc = {k: v.to(device) for k, v in enc.items()}
        start = model.config.decoder_start_token_id
        if start is None:
            start = tokenizer.pad_token_id
        gen_kw = merge_generate_kwargs(tokenizer, model, start, max_length=64, min_length=14)
        with torch.inference_mode():
            out_ids = model.generate(**enc, **gen_kw)
        raw = tokenizer.batch_decode(out_ids, skip_special_tokens=True)
        hyps.extend([enforce_output_constraints(inp, t) for inp, t in zip(batch_in, raw)])
    return hyps


def _gen_llm(s: dict[str, Any]) -> str:
    if generate_reminder_with_llm is None:
        return ""
    if not os.getenv("DASHSCOPE_API_KEY", "").strip():
        return ""
    r = generate_reminder_with_llm(
        user_request=s.get("user_request", ""),
        scene=s.get("scene", "general"),
        reminder_time=s.get("reminder_time", ""),
        repeat_type=s.get("repeat_type", "once"),
        user_profile=s.get("user_profile") or {},
    )
    return str((r.get("reminder_text") if isinstance(r, dict) else "") or "")


def main() -> None:
    if not DATASET_PATH.exists():
        raise SystemExit(f"dataset.json not found: {DATASET_PATH}")

    # Force the seq2seq generator to use the same checkpoint as thesis eval, if present.
    if DEFAULT_SEQ2SEQ_MODEL_DIR.is_dir():
        os.environ.setdefault("LOCAL_REMINDER_MODEL_DIR", str(DEFAULT_SEQ2SEQ_MODEL_DIR))

    samples = _load_samples()
    test = _test_split(samples)
    refs = [str(x.get("reference_text") or "") for x in test]

    hy_template: list[str] = []
    for i, x in enumerate(test, start=1):
        hy_template.append(_gen_template(x))
        if i % 10 == 0 or i == len(test):
            print(f"[progress] template generated {i}/{len(test)} samples")

    hy_seq2seq = _gen_seq2seq_batch(test, batch_size=8)
    print(f"[progress] seq2seq generated {len(hy_seq2seq)}/{len(test)} samples")

    # LLM is optional
    llm_enabled = bool(os.getenv("DASHSCOPE_API_KEY", "").strip())
    hy_llm = [_gen_llm(x) for x in test] if llm_enabled else []

    # BLEU (avg sentence BLEU, char tokenization)
    bleu_template = _bleu_char_corpus(refs, hy_template)
    bleu_seq2seq = _bleu_char_corpus(refs, hy_seq2seq)
    bleu_llm = _bleu_char_corpus(refs, hy_llm) if llm_enabled else None

    # Semantic similarity (optional)
    sim_template = _semantic_cosine_mean(refs, hy_template)
    sim_seq2seq = _semantic_cosine_mean(refs, hy_seq2seq)
    sim_llm = _semantic_cosine_mean(refs, hy_llm) if llm_enabled else None

    print("=" * 68)
    print("COMPARISON ON TEST SPLIT (for thesis)")
    print("=" * 68)
    print(f"Dataset: {DATASET_PATH}")
    print(f"Seed={SEED}, max_samples={MAX_SAMPLES}, test_ratio={TEST_RATIO}, test_size={len(test)}")
    print("-" * 68)

    def fmt(x: float | None) -> str:
        return "N/A" if x is None else f"{x:.4f}"

    # Table required by the thesis text
    print("| Method | BLEU | Similarity |")
    print("|--------|------|------------|")
    print(f"| Template-based | {fmt(bleu_template)} | {fmt(sim_template)} |")
    print(f"| Seq2Seq | {fmt(bleu_seq2seq)} | {fmt(sim_seq2seq)} |")
    if llm_enabled:
        print(f"| LLM | {fmt(bleu_llm)} | {fmt(sim_llm)} |")
    else:
        print("| LLM (optional) | N/A | N/A |")
    print("-" * 68)
    if not ENABLE_SEMANTIC:
        print("Note: Similarity is disabled by default (set ENABLE_SEMANTIC=1 to compute).")
    elif sim_template is None or sim_seq2seq is None or (llm_enabled and sim_llm is None):
        print("Note: Similarity is N/A when sentence-transformers model is unavailable (e.g. offline).")


if __name__ == "__main__":
    main()

