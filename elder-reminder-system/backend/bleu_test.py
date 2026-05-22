"""
Simple BLEU evaluation script for the Elderly Reminder System.

This script:
1. Loads samples from dataset.json
2. For a subset of samples, calls the current reminder generator
3. Compares generated reminder_text with reference_text
4. Computes BLEU scores using nltk
5. Prints:
   - sample count used
   - average BLEU score
   - a few example comparisons

Usage (run in backend folder, after installing dependencies):

    pip install nltk
    python bleu_test.py

This script is intentionally beginner friendly, with clear comments.
"""

import json
import random
from pathlib import Path
from typing import Any, Dict, List

from nltk.translate.bleu_score import sentence_bleu, SmoothingFunction

from reminder_generator import generate_reminder_extended


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------

def load_dataset(path: Path) -> List[Dict[str, Any]]:
    """Load dataset.json and return a list of samples."""
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    # Ensure we always work with a list
    return data if isinstance(data, list) else []


def tokenize(text: str) -> List[str]:
    """
    Very simple tokenizer.

    For Chinese text, a perfect tokenizer is complex. For this small
    graduation project, we keep it simple and:
    - strip spaces
    - treat each character as a token

    This makes BLEU computation easy and is enough to get a rough idea.
    """
    text = (text or "").strip()
    if not text:
        return []
    return list(text)


def compute_bleu(reference: str, hypothesis: str) -> float:
    """
    Compute sentence-level BLEU between reference and hypothesis.

    Uses nltk's sentence_bleu with a smoothing function to avoid
    zero scores when texts are short.
    """
    ref_tokens = tokenize(reference)
    hyp_tokens = tokenize(hypothesis)
    if not ref_tokens or not hyp_tokens:
        return 0.0

    smoothie = SmoothingFunction().method1
    score = sentence_bleu(
        [ref_tokens],  # list of reference token lists
        hyp_tokens,
        smoothing_function=smoothie,
    )
    return float(score)


def main() -> None:
    """Run BLEU evaluation on a subset of the dataset."""
    dataset_path = Path(__file__).parent / "dataset.json"
    if not dataset_path.exists():
        print(f"dataset.json not found at: {dataset_path}")
        return

    samples = load_dataset(dataset_path)
    if not samples:
        print("No samples found in dataset.json")
        return

    # Choose a subset for quick evaluation (e.g. 50 random samples)
    subset_size = min(50, len(samples))
    subset = random.sample(samples, subset_size)

    print(f"Loaded {len(samples)} samples from dataset.json")
    print(f"Evaluating on {subset_size} samples...")

    bleu_scores: List[float] = []
    examples: List[Dict[str, str]] = []

    for sample in subset:
        user_request = sample.get("user_request", "")
        scene = sample.get("scene", "general")
        reminder_time = sample.get("reminder_time", "")
        repeat_type = sample.get("repeat_type", "once")
        user_profile = sample.get("user_profile") or {}
        reference_text = sample.get("reference_text", "")

        # Call the current generator to get a fresh reminder_text
        generated_text, _, _ = generate_reminder_extended(
            user_request=user_request,
            scene=scene,
            reminder_time=reminder_time,
            repeat_type=repeat_type,
            user_profile=user_profile,
        )

        bleu = compute_bleu(reference_text, generated_text)
        bleu_scores.append(bleu)

        # Collect a few examples to print later (e.g. 3)
        if len(examples) < 3:
            examples.append(
                {
                    "scene": scene,
                    "user_request": user_request,
                    "reference_text": reference_text,
                    "generated_text": generated_text,
                    "bleu": f"{bleu:.3f}",
                }
            )

    # Compute average BLEU
    avg_bleu = sum(bleu_scores) / len(bleu_scores) if bleu_scores else 0.0

    print("\n" + "=" * 60)
    print("BLEU EVALUATION SUMMARY")
    print("=" * 60)
    print(f"Sample count used: {len(bleu_scores)}")
    print(f"Average BLEU:      {avg_bleu:.3f}")

    print("\nExample comparisons (scene, user_request, reference vs generated):")
    print("-" * 60)
    for i, ex in enumerate(examples, start=1):
        print(f"\nExample {i}:")
        print(f"  Scene:          {ex['scene']}")
        print(f"  User request:   {ex['user_request']}")
        print(f"  Reference:      {ex['reference_text']}")
        print(f"  Generated:      {ex['generated_text']}")
        print(f"  BLEU:           {ex['bleu']}")


if __name__ == "__main__":
    main()

