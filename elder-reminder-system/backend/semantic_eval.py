"""
Simple semantic similarity evaluation for the Elderly Reminder System.

This script:
1. Loads samples from dataset.json
2. Takes (reminder_text, reference_text) pairs
3. Uses sentence-transformers to get sentence embeddings
4. Computes cosine similarity for each pair
5. Prints:
   - sample count used
   - average cosine similarity
   - a few example pairs

Usage (run in backend folder):

    pip install sentence-transformers torch
    python semantic_eval.py

The code is intentionally simple and has comments on key parts.
"""

import json
import random
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

try:
    from sentence_transformers import SentenceTransformer
except ImportError as e:  # pragma: no cover - import error path
    SentenceTransformer = None  # type: ignore[assignment]
    _import_error = e
else:
    _import_error = None


def load_dataset(path: Path) -> List[Dict[str, Any]]:
    """Load dataset.json and return a list of samples."""
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, list) else []


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    """Compute cosine similarity between two 1-D numpy arrays."""
    # Add a tiny epsilon to avoid division by zero.
    denom = (np.linalg.norm(a) * np.linalg.norm(b)) + 1e-8
    return float(np.dot(a, b) / denom)


def build_text_pairs(samples: List[Dict[str, Any]], max_pairs: int = 200) -> List[Tuple[str, str]]:
    """
    Extract (generated, reference) text pairs from dataset.

    - generated: sample["reminder_text"]
    - reference: sample["reference_text"]
    """
    pairs: List[Tuple[str, str]] = []
    for s in samples:
        generated = str(s.get("reminder_text") or "").strip()
        reference = str(s.get("reference_text") or "").strip()
        if not generated or not reference:
            continue
        pairs.append((generated, reference))
        if len(pairs) >= max_pairs:
            break
    return pairs


def main() -> None:
    """Run semantic similarity evaluation using sentence-transformers."""
    dataset_path = Path(__file__).parent / "dataset.json"
    if not dataset_path.exists():
        print(f"dataset.json not found at: {dataset_path}")
        return

    if SentenceTransformer is None:
        # Friendly message if the library is missing.
        print("sentence-transformers is not installed.")
        print("Please run: pip install sentence-transformers torch")
        print("Then re-run: python semantic_eval.py")
        if _import_error is not None:
            print(f"Import error detail: {_import_error}")
        return

    samples = load_dataset(dataset_path)
    if not samples:
        print("No samples found in dataset.json")
        return

    # Shuffle so we get a random subset each time.
    random.shuffle(samples)
    pairs = build_text_pairs(samples, max_pairs=200)

    if not pairs:
        print("No valid (reminder_text, reference_text) pairs found in dataset.")
        return

    print(f"Loaded {len(samples)} samples from dataset.json")
    print(f"Using {len(pairs)} pairs for semantic similarity evaluation.")

    # Choose a multilingual model that works reasonably well for Chinese.
    # You can change this if needed.
    model_name = "distiluse-base-multilingual-cased-v2"
    print(f"Loading sentence-transformers model: {model_name} ...")
    model = SentenceTransformer(model_name)

    # Separate generated and reference lists for batch encoding.
    generated_texts = [g for (g, _) in pairs]
    reference_texts = [r for (_, r) in pairs]

    # Encode to get sentence embeddings (numpy arrays).
    print("Encoding sentences ...")
    gen_embs = model.encode(generated_texts, convert_to_numpy=True, show_progress_bar=True)
    ref_embs = model.encode(reference_texts, convert_to_numpy=True, show_progress_bar=True)

    # Compute cosine similarity for each pair.
    sims: List[float] = []
    for i in range(len(pairs)):
        sim = cosine_similarity(gen_embs[i], ref_embs[i])
        sims.append(sim)

    avg_sim = sum(sims) / len(sims) if sims else 0.0

    print("\n" + "=" * 60)
    print("SEMANTIC SIMILARITY SUMMARY")
    print("=" * 60)
    print(f"Sample count used: {len(sims)}")
    print(f"Average cosine similarity: {avg_sim:.3f}")

    # Show a few example pairs for manual inspection.
    print("\nExample pairs (generated vs reference, with similarity):")
    print("-" * 60)
    for idx in range(min(3, len(pairs))):
        g, r = pairs[idx]
        print(f"\nExample {idx + 1}:")
        print(f"  Generated: {g}")
        print(f"  Reference: {r}")
        print(f"  Cosine similarity: {sims[idx]:.3f}")


if __name__ == "__main__":
    main()

