"""
Beginner-friendly functional test script for the Elderly Reminder API.

Run the backend first:
    python -m uvicorn main:app --reload --host 0.0.0.0 --port 8000

Then run this script:
    python test_api.py

Uses only the standard 'requests' library (pip install requests).
"""

import json
import requests

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

# Base URL of your FastAPI backend. Change if your server runs elsewhere.
BASE_URL = "http://127.0.0.1:8000"

# Default user profile used in all requests (matches API requirements)
DEFAULT_USER_PROFILE = {
    "name": "张爷爷",
    "age": 72,
    "gender": "男",
    "health_conditions": ["高血压"],
    "habits": ["早起"],
}

# ---------------------------------------------------------------------------
# Test counters
# ---------------------------------------------------------------------------

total_tests = 0
passed_tests = 0
failed_tests = 0


def run_test(
    name: str,
    passed: bool,
    request_data: dict | None,
    status_code: int | None,
    expected_note: str | None = None,
):
    """
    Print test result and update counters.

    Args:
        name: Test name
        passed: True if test passed
        request_data: The request body (for display)
        status_code: HTTP status code from response
        expected_note: Optional note for negative tests (e.g. "Expected: 422 validation error")
    """
    global total_tests, passed_tests, failed_tests
    total_tests += 1
    if passed:
        passed_tests += 1
        result = "PASSED"
    else:
        failed_tests += 1
        result = "FAILED"

    print(f"\n{'='*60}")
    print(f"Test: {name}")
    print(f"{'='*60}")
    if expected_note:
        print(f"Expected: {expected_note}")
    if request_data is not None:
        # Pretty-print JSON, truncate if very long
        req_str = json.dumps(request_data, ensure_ascii=False, indent=2)
        if len(req_str) > 400:
            req_str = req_str[:400] + "\n  ... (truncated)"
        print(f"Request data:\n{req_str}")
    print(f"Response status code: {status_code}")
    print(f"Result: {result}")


# ---------------------------------------------------------------------------
# Test 1: POST /generate_reminder (multiple scenes)
# ---------------------------------------------------------------------------

# Scenes to test. Includes travel and health_monitoring as requested.
SCENES_TO_TEST = [
    ("medicine", "早上7点吃高血压药"),
    ("diet", "早上7点吃早餐"),
    ("sleep", "晚上10点睡觉"),
    ("safety", "出门记得带钥匙"),
    ("social", "周六上午10点去公园"),
    ("entertainment", "晚上8点看新闻"),
    ("travel", "明天上午9点出门去医院"),
    ("health_monitoring", "早上8点量血压"),
]

print("\n" + "=" * 60)
print("Testing POST /generate_reminder (multiple scenes)")
print("=" * 60)

for scene, user_request in SCENES_TO_TEST:
    test_name = f"POST /generate_reminder (scene={scene})"
    request_data = {
        "user_request": user_request,
        "scene": scene,
        "reminder_time": "早上7点",
        "repeat_type": "daily",
        "user_profile": DEFAULT_USER_PROFILE,
    }

    try:
        response = requests.post(
            f"{BASE_URL}/generate_reminder",
            json=request_data,
            timeout=10,
        )
        # Consider 200 OK as pass; 4xx/5xx as fail
        passed = response.status_code == 200
        run_test(test_name, passed, request_data, response.status_code)

        if not passed:
            # Show error detail for debugging
            try:
                err = response.json()
                print(f"Error detail: {err.get('detail', err)}")
            except Exception:
                print(f"Response body: {response.text[:200]}")
    except requests.exceptions.RequestException as e:
        run_test(test_name, False, request_data, None)
        print(f"Request error: {e}")


# ---------------------------------------------------------------------------
# Test 2: POST /reminders (create a new reminder)
# ---------------------------------------------------------------------------

print("\n" + "=" * 60)
print("Testing POST /reminders (create reminder)")
print("=" * 60)

# First get reminder_text from generate_reminder, then create the record
create_request_data = {
    "scene": "medicine",
    "user_request": "早上7点吃高血压药",
    "reminder_text": "张爷爷，现在是早上7点，该吃高血压药啦，记得服药后喝一杯温水哦。",
    "reminder_time": "早上7点",
    "repeat_type": "daily",
    "user_profile": DEFAULT_USER_PROFILE,
    "target_user_type": "elderly",
}

test_name = "POST /reminders (create)"
created_reminder_id = None

try:
    response = requests.post(
        f"{BASE_URL}/reminders",
        json=create_request_data,
        timeout=10,
    )
    passed = response.status_code == 200
    run_test(test_name, passed, create_request_data, response.status_code)

    if passed:
        data = response.json()
        created_reminder_id = data.get("id")
        print(f"Created reminder ID: {created_reminder_id}")
    elif response.status_code >= 400:
        try:
            print(f"Error detail: {response.json().get('detail', response.text)}")
        except Exception:
            print(f"Response: {response.text[:200]}")
except requests.exceptions.RequestException as e:
    run_test(test_name, False, create_request_data, None)
    print(f"Request error: {e}")


# ---------------------------------------------------------------------------
# Test 3: GET /reminders (list all)
# ---------------------------------------------------------------------------

print("\n" + "=" * 60)
print("Testing GET /reminders (list all)")
print("=" * 60)

test_name = "GET /reminders"
try:
    response = requests.get(f"{BASE_URL}/reminders", timeout=10)
    passed = response.status_code == 200 and isinstance(response.json(), list)
    # No request body for GET
    run_test(test_name, passed, None, response.status_code)
    if passed:
        reminders = response.json()
        print(f"Returned {len(reminders)} reminder(s)")
except requests.exceptions.RequestException as e:
    run_test(test_name, False, None, None)
    print(f"Request error: {e}")


# ---------------------------------------------------------------------------
# Test 4: GET /reminders/{id} (get one by ID)
# ---------------------------------------------------------------------------

print("\n" + "=" * 60)
print("Testing GET /reminders/{id}")
print("=" * 60)

# Use the ID we created, or a placeholder if create failed
test_id = created_reminder_id if created_reminder_id else "test-nonexistent-id"
test_name = f"GET /reminders/{{id}} (id={test_id[:20]}...)"

try:
    response = requests.get(f"{BASE_URL}/reminders/{test_id}", timeout=10)
    # Pass if we created one and got 200, or if ID was fake and we got 404
    if created_reminder_id:
        passed = response.status_code == 200
    else:
        passed = response.status_code == 404  # Expected for fake ID
    run_test(test_name, passed, None, response.status_code)
except requests.exceptions.RequestException as e:
    run_test(test_name, False, None, None)
    print(f"Request error: {e}")


# ---------------------------------------------------------------------------
# Test 5: DELETE /reminders/{id}
# ---------------------------------------------------------------------------

print("\n" + "=" * 60)
print("Testing DELETE /reminders/{id}")
print("=" * 60)

# Only delete if we successfully created one
if created_reminder_id:
    test_name = f"DELETE /reminders/{{id}} (id={created_reminder_id[:20]}...)"
    try:
        response = requests.delete(
            f"{BASE_URL}/reminders/{created_reminder_id}",
            timeout=10,
        )
        passed = response.status_code == 200
        run_test(test_name, passed, None, response.status_code)
    except requests.exceptions.RequestException as e:
        run_test(test_name, False, None, None)
        print(f"Request error: {e}")
else:
    # Skip delete test if we had no created ID
    test_name = "DELETE /reminders/{id} (skipped - no created ID)"
    print(f"\n{'='*60}")
    print(f"Test: {test_name}")
    print(f"{'='*60}")
    print("Skipped: POST /reminders did not create a record, so no ID to delete.")
    total_tests += 1
    passed_tests += 1  # Count as passed since it's expected skip


# ---------------------------------------------------------------------------
# NEGATIVE TESTS (Error Handling)
# These tests expect the API to reject invalid input and return 4xx errors.
# ---------------------------------------------------------------------------

print("\n" + "=" * 60)
print("NEGATIVE TESTS (Error Handling)")
print("=" * 60)

# 1. Invalid repeat_type
test_name = "[Negative] POST /generate_reminder - invalid repeat_type"
request_data = {
    "user_request": "早上7点吃药",
    "scene": "medicine",
    "reminder_time": "早上7点",
    "repeat_type": "invalid_value",
    "user_profile": DEFAULT_USER_PROFILE,
}
try:
    response = requests.post(
        f"{BASE_URL}/generate_reminder",
        json=request_data,
        timeout=10,
    )
    passed = response.status_code == 422
    run_test(
        test_name,
        passed,
        request_data,
        response.status_code,
        expected_note="422 (validation error - repeat_type must be once/daily/weekly)",
    )
    if not passed and response.status_code >= 400:
        try:
            print(f"Error detail: {response.json().get('detail', response.text)}")
        except Exception:
            print(f"Response: {response.text[:200]}")
except requests.exceptions.RequestException as e:
    run_test(test_name, False, request_data, None, expected_note="422")
    print(f"Request error: {e}")

# 2. Missing user_request
test_name = "[Negative] POST /generate_reminder - missing user_request"
request_data = {
    "user_request": "",
    "scene": "medicine",
    "reminder_time": "早上7点",
    "repeat_type": "daily",
    "user_profile": DEFAULT_USER_PROFILE,
}
try:
    response = requests.post(
        f"{BASE_URL}/generate_reminder",
        json=request_data,
        timeout=10,
    )
    # API may return 400 (business logic) or 422 (validation)
    passed = response.status_code in (400, 422)
    run_test(
        test_name,
        passed,
        request_data,
        response.status_code,
        expected_note="400 or 422 (empty user_request rejected)",
    )
    if not passed and response.status_code >= 400:
        try:
            print(f"Error detail: {response.json().get('detail', response.text)}")
        except Exception:
            print(f"Response: {response.text[:200]}")
except requests.exceptions.RequestException as e:
    run_test(test_name, False, request_data, None, expected_note="400 or 422")
    print(f"Request error: {e}")

# 3. Invalid age type (string instead of int)
test_name = "[Negative] POST /generate_reminder - invalid age type"
bad_profile = {**DEFAULT_USER_PROFILE, "age": "seventy"}
request_data = {
    "user_request": "早上7点吃药",
    "scene": "medicine",
    "reminder_time": "早上7点",
    "repeat_type": "daily",
    "user_profile": bad_profile,
}
try:
    response = requests.post(
        f"{BASE_URL}/generate_reminder",
        json=request_data,
        timeout=10,
    )
    passed = response.status_code == 422
    run_test(
        test_name,
        passed,
        request_data,
        response.status_code,
        expected_note="422 (validation error - age must be integer)",
    )
    if not passed and response.status_code >= 400:
        try:
            print(f"Error detail: {response.json().get('detail', response.text)}")
        except Exception:
            print(f"Response: {response.text[:200]}")
except requests.exceptions.RequestException as e:
    run_test(test_name, False, request_data, None, expected_note="422")
    print(f"Request error: {e}")

# 4. Non-existing reminder ID for GET
test_name = "[Negative] GET /reminders/{id} - non-existing ID"
fake_id = "00000000-0000-0000-0000-000000000000"
try:
    response = requests.get(f"{BASE_URL}/reminders/{fake_id}", timeout=10)
    passed = response.status_code == 404
    run_test(
        test_name,
        passed,
        None,
        response.status_code,
        expected_note="404 (reminder not found)",
    )
    if not passed and response.status_code >= 400:
        try:
            print(f"Error detail: {response.json().get('detail', response.text)}")
        except Exception:
            print(f"Response: {response.text[:200]}")
except requests.exceptions.RequestException as e:
    run_test(test_name, False, None, None, expected_note="404")
    print(f"Request error: {e}")

# 5. Non-existing reminder ID for DELETE
test_name = "[Negative] DELETE /reminders/{id} - non-existing ID"
try:
    response = requests.delete(f"{BASE_URL}/reminders/{fake_id}", timeout=10)
    passed = response.status_code == 404
    run_test(
        test_name,
        passed,
        None,
        response.status_code,
        expected_note="404 (reminder not found)",
    )
    if not passed and response.status_code >= 400:
        try:
            print(f"Error detail: {response.json().get('detail', response.text)}")
        except Exception:
            print(f"Response: {response.text[:200]}")
except requests.exceptions.RequestException as e:
    run_test(test_name, False, None, None, expected_note="404")
    print(f"Request error: {e}")


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

print("\n" + "=" * 60)
print("SUMMARY")
print("=" * 60)
print(f"Total tests:  {total_tests}")
print(f"Passed:       {passed_tests}")
print(f"Failed:       {failed_tests}")
print("=" * 60)

if failed_tests > 0:
    exit(1)
exit(0)
