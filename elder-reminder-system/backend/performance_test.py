"""
Beginner-friendly performance test for the Elderly Reminder FastAPI backend.

This script sends 30 concurrent POST /generate_reminder requests and measures:
- total elapsed time (wall-clock)
- average response time (successful requests)
- max / min response time
- success count / failure count

Usage (run in backend folder, after starting the API):

    python performance_test.py

Requirements:
    pip install requests

Make sure your backend is running, for example:

    python -m uvicorn main:app --reload --host 0.0.0.0 --port 8000

"""

import concurrent.futures
import time
from typing import Any, Dict, List, Optional

import requests

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

# Base URL of your FastAPI backend. Change this if needed.
BASE_URL = "http://127.0.0.1:8000"

# Default user profile (same structure as your API models).
DEFAULT_USER_PROFILE: Dict[str, Any] = {
    "name": "张爷爷",
    "age": 72,
    "gender": "男",
    "health_conditions": ["高血压"],
    "habits": ["早起"],
}

# How many concurrent requests to send.
CONCURRENT_REQUESTS = 30


def build_request_body(i: int) -> Dict[str, Any]:
    """Build a realistic request body for POST /generate_reminder.

    We slightly vary user_request so each request is not 100% identical.
    """
    return {
        "user_request": f"早上7点吃第{i + 1}片高血压药",
        "scene": "medicine",
        "reminder_time": "早上7点",
        "repeat_type": "daily",
        "user_profile": DEFAULT_USER_PROFILE,
    }


def send_one_request(index: int) -> Dict[str, Any]:
    """Send a single POST /generate_reminder request and measure its time.

    Returns a small dict with: index, success, status_code, elapsed, error (optional).
    """
    url = f"{BASE_URL}/generate_reminder"
    body = build_request_body(index)

    start = time.perf_counter()
    try:
        response = requests.post(url, json=body, timeout=15)
        elapsed = time.perf_counter() - start
        success = response.status_code == 200
        return {
            "index": index,
            "success": success,
            "status_code": response.status_code,
            "elapsed": elapsed,
        }
    except requests.exceptions.RequestException as e:
        elapsed = time.perf_counter() - start
        return {
            "index": index,
            "success": False,
            "status_code": None,
            "elapsed": elapsed,
            "error": str(e),
        }


def main() -> None:
    """Run the performance test and print a clear summary.

    We use ThreadPoolExecutor from concurrent.futures to send requests in parallel.
    """
    print("Starting performance test for POST /generate_reminder ...")
    print(f"Target: {BASE_URL}/generate_reminder")
    print(f"Concurrent requests: {CONCURRENT_REQUESTS}")

    results: List[Dict[str, Any]] = []

    # Record the total wall-clock time for ALL requests.
    total_start = time.perf_counter()

    # ThreadPoolExecutor is simple and good enough for I/O-bound tasks like HTTP requests.
    with concurrent.futures.ThreadPoolExecutor(max_workers=CONCURRENT_REQUESTS) as executor:
        # Submit all tasks at once.
        future_to_index = {executor.submit(send_one_request, i): i for i in range(CONCURRENT_REQUESTS)}

        # as_completed gives us futures as they finish (in any order).
        for future in concurrent.futures.as_completed(future_to_index):
            index = future_to_index[future]
            try:
                result = future.result()
                results.append(result)
            except Exception as e:  # This should be rare since we handle errors inside send_one_request.
                results.append({
                    "index": index,
                    "success": False,
                    "status_code": None,
                    "elapsed": 0.0,
                    "error": f"Unhandled error: {e}",
                })

    total_elapsed = time.perf_counter() - total_start

    # -------------------------------------------------------------------
    # Compute statistics from results
    # -------------------------------------------------------------------

    success_times: List[float] = [r["elapsed"] for r in results if r.get("success")]
    failure_times: List[float] = [r["elapsed"] for r in results if not r.get("success")]

    success_count = len(success_times)
    failure_count = len(failure_times)

    # Convert seconds to milliseconds for easier reading.
    def to_ms(seconds: float) -> float:
        return seconds * 1000.0

    avg_ms: Optional[float] = None
    min_ms: Optional[float] = None
    max_ms: Optional[float] = None

    if success_times:
        avg_ms = to_ms(sum(success_times) / len(success_times))
        min_ms = to_ms(min(success_times))
        max_ms = to_ms(max(success_times))

    # -------------------------------------------------------------------
    # Print summary
    # -------------------------------------------------------------------

    print("\n" + "=" * 60)
    print("PERFORMANCE SUMMARY")
    print("=" * 60)
    print(f"Total requests:       {len(results)}")
    print(f"Success count:        {success_count}")
    print(f"Failure count:        {failure_count}")
    print(f"Total elapsed (all):  {to_ms(total_elapsed):.2f} ms")

    if success_times:
        print(f"Average response:     {avg_ms:.2f} ms")
        print(f"Max response:         {max_ms:.2f} ms")
        print(f"Min response:         {min_ms:.2f} ms")
    else:
        print("No successful responses, cannot compute avg/min/max.")


if __name__ == "__main__":
    main()
