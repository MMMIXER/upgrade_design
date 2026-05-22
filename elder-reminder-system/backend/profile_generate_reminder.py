"""
Simple profiling client for POST /generate_reminder.

Run from the backend folder while the API is up, e.g.:

    python -m uvicorn main:app --host 0.0.0.0 --port 8000

Then in another terminal:

    python profile_generate_reminder.py

Requires: pip install requests
"""

from __future__ import annotations

import json
import sys
from typing import Any

try:
    import requests
except ImportError:
    print("Please install requests: pip install requests")
    sys.exit(1)

# Same host you use in the browser / mobile .env
BASE_URL = "http://127.0.0.1:8000"
NUM_REQUESTS = 10

# Minimal valid body (same shape as the mobile app)
PAYLOAD: dict[str, Any] = {
    "user_request": "早上7点吃高血压药",
    "scene": "medicine",
    "reminder_time": "早上7点",
    "repeat_type": "daily",
    "user_profile": {
        "name": "张爷爷",
        "age": 72,
        "gender": "男",
        "health_conditions": ["高血压"],
        "habits": ["早起"],
    },
}


def main() -> None:
    url = f"{BASE_URL.rstrip('/')}/generate_reminder"
    gen_times: list[float] = []
    tts_times: list[float] = []
    totals: list[float] = []

    print(f"POST {url}")
    print(f"Sending {NUM_REQUESTS} requests...\n")

    for i in range(1, NUM_REQUESTS + 1):
        resp = requests.post(url, json=PAYLOAD, timeout=120)
        if resp.status_code != 200:
            print(f"Request {i} failed: HTTP {resp.status_code}")
            print(resp.text[:500])
            sys.exit(1)

        data = resp.json()

        g = float(data.get("generation_time", 0.0))
        t = float(data.get("tts_time", 0.0))
        tot = float(data.get("total_time", 0.0))

        gen_times.append(g)
        tts_times.append(t)
        totals.append(tot)

        print(
            f"  #{i:2d}  generation={g:.3f}s  tts={t:.3f}s  total={tot:.3f}s  "
            f"source={data.get('generation_source', '?')}"
        )

    avg_g = sum(gen_times) / len(gen_times)
    avg_t = sum(tts_times) / len(tts_times)
    avg_tot = sum(totals) / len(totals)

    print("\n" + "=" * 56)
    print(f"Averages over {NUM_REQUESTS} requests (seconds):")
    print(f"  average total_time      : {avg_tot:.3f}  (= generation + tts)")
    print(f"  average generation_time : {avg_g:.3f}  (t2 - t1, includes time parse + model)")
    print(f"  average tts_time        : {avg_t:.3f}  (t3 - t2)")
    chk = avg_g + avg_t
    print(f"  check (gen + tts)       : {chk:.3f}  (~ total {avg_tot:.3f})")
    print("=" * 56)

    # Optional: print one full JSON sample from last response
    print("\nLast response timing fields (from JSON):")
    print(
        json.dumps(
            {
                "total_time": totals[-1],
                "generation_time": gen_times[-1],
                "tts_time": tts_times[-1],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
