"""
Simple response time (latency) test for the Elderly Reminder FastAPI backend.

This script sends 10 normal POST /generate_reminder requests and:
- prints each request's latency
- prints the average latency
- checks whether the average latency is under 2 seconds

Usage (run in backend folder, after starting the API):

    python latency_test.py

Requirements:
    pip install requests

"""

import time
from typing import Any, Dict, List

import requests

# Base URL of your FastAPI backend. Change this if needed.
BASE_URL = "http://127.0.0.1:8000"

# Default user profile (same structure as your API models).
DEFAULT_USER_PROFILE: Dict[str, Any] = {
    "name": "Zhang Yeye",
    "age": 72,
    "gender": "male",
    "health_conditions": ["hypertension"],
    "habits": ["early_riser"],
}

# Number of requests to send.
NUM_REQUESTS = 10


def build_request_body(i: int) -> Dict[str, Any]:
    """Build a simple, realistic request body for POST /generate_reminder.

    We slightly change user_request to make each request unique.
    """
    return {
        "user_request": f"Morning 7am, take hypertension pill #{i + 1}",
        "scene": "medicine",
        "reminder_time": "07:00",
        "repeat_type": "daily",
        "user_profile": DEFAULT_USER_PROFILE,
    }


def main() -> None:
    """Send 10 requests and measure their latencies."""
    url = f"{BASE_URL}/generate_reminder"
    latencies: List[float] = []  # store each request time in seconds

    print(f"Target: {url}")
    print(f"Number of requests: {NUM_REQUESTS}")

    for i in range(NUM_REQUESTS):
        body = build_request_body(i)
        start = time.perf_counter()  # high-resolution timer
        try:
            response = requests.post(url, json=body, timeout=15)
            elapsed = time.perf_counter() - start
            latencies.append(elapsed)
            print(f"Request {i + 1}: status={response.status_code}, latency={elapsed:.3f} s")
        except requests.exceptions.RequestException as e:
            elapsed = time.perf_counter() - start
            latencies.append(elapsed)  # still record time, even if it failed
            print(f"Request {i + 1}: ERROR after {elapsed:.3f} s -> {e}")

    # Compute average latency (in seconds).
    if not latencies:
        print("No latencies recorded.")
        return

    average = sum(latencies) / len(latencies)
    print("\n" + "=" * 40)
    print(f"Average latency: {average:.3f} s")

    # Check if average is under 2 seconds.
    if average < 2.0:
        print("Average response time is UNDER 2 seconds (OK)")
    else:
        print("Average response time is NOT under 2 seconds (FAIL)")


if __name__ == "__main__":
    main()

