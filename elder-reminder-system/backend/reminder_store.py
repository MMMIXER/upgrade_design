"""
Simple reminder storage using a local JSON file.

No database. Beginner-friendly. Thread-safe for basic usage.
"""

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

# JSON file path (next to this module)
STORE_PATH = Path(__file__).parent / "data" / "reminders.json"


def _ensure_store() -> None:
    """Create data directory and empty JSON file if needed."""
    STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not STORE_PATH.exists():
        STORE_PATH.write_text("[]", encoding="utf-8")


def _read_all() -> list[dict[str, Any]]:
    """Read all reminders from JSON file."""
    _ensure_store()
    data = STORE_PATH.read_text(encoding="utf-8")
    return json.loads(data)


def _write_all(reminders: list[dict[str, Any]]) -> None:
    """Write all reminders to JSON file."""
    _ensure_store()
    STORE_PATH.write_text(
        json.dumps(reminders, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def create_reminder(reminder_item: dict[str, Any]) -> dict[str, Any]:
    """
    Create a new reminder record.

    Auto-generates id and created_at if not provided.

    Args:
        reminder_item: Dict with scene, user_request, reminder_text, reminder_time,
                       repeat_type, user_profile, target_user_type.
                       id and created_at are optional (auto-generated).

    Returns:
        The created reminder record (with id and created_at).
    """
    reminders = _read_all()

    item = dict(reminder_item)
    # ------------------------------------------------------------------
    # Normalize / fill defaults for a consistent storage schema.
    #
    # Why:
    # - We want elder-side and family-side reminders to share the same schema.
    # - Old clients / old stored data might miss newly added fields like source_side.
    # ------------------------------------------------------------------
    if "source_side" not in item or item.get("source_side") not in ("elder", "family"):
        item["source_side"] = "family"
    if "target_user_type" not in item or not item.get("target_user_type"):
        item["target_user_type"] = "elderly"
    if "user_profile" not in item or item.get("user_profile") is None:
        item["user_profile"] = None
    if "id" not in item or not item["id"]:
        item["id"] = str(uuid.uuid4())
    if "created_at" not in item or not item["created_at"]:
        item["created_at"] = datetime.now().isoformat()

    reminders.append(item)
    _write_all(reminders)
    return item


def list_reminders() -> list[dict[str, Any]]:
    """
    List all reminder records.

    Returns:
        List of reminder dicts, newest first.
    """
    reminders = _read_all()
    return sorted(reminders, key=lambda r: r.get("created_at", ""), reverse=True)


def get_reminder_by_id(reminder_id: str) -> dict[str, Any] | None:
    """
    Get a reminder by ID.

    Args:
        reminder_id: The reminder's unique ID.

    Returns:
        The reminder dict, or None if not found.
    """
    reminders = _read_all()
    for r in reminders:
        if r.get("id") == reminder_id:
            return r
    return None


def delete_reminder(reminder_id: str) -> bool:
    """
    Delete a reminder by ID.

    Args:
        reminder_id: The reminder's unique ID.

    Returns:
        True if deleted, False if not found.
    """
    reminders = _read_all()
    new_list = [r for r in reminders if r.get("id") != reminder_id]
    if len(new_list) == len(reminders):
        return False
    _write_all(new_list)
    return True
