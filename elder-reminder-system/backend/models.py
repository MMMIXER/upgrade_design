"""
Pydantic models for the Elderly Reminder System.

Clear, beginner-friendly data structures for API requests and responses.
Swagger will display these schemas with full structure.
"""

from typing import Literal

from pydantic import BaseModel, Field

# Allowed repeat types; invalid values will be rejected with 422.
RepeatType = Literal["once", "daily", "weekly"]
# Which side created the reminder record.
SourceSide = Literal["elder", "family"]


# ---------------------------------------------------------------------------
# User Profile
# ---------------------------------------------------------------------------

class UserProfile(BaseModel):
    """User profile for personalized reminders."""

    name: str = Field(..., description="User's name (e.g. 张爷�?")
    age: int = Field(..., ge=0, le=120, description="User's age")
    gender: str = Field(..., description="User's gender (e.g. �? �?")
    health_conditions: list[str] = Field(
        default_factory=list,
        description="Health conditions (e.g. 高血�? 糖尿�?",
    )
    habits: list[str] = Field(
        default_factory=list,
        description="Daily habits (e.g. 早起, 午睡)",
    )

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "name": "张爷爷",
                    "age": 72,
                    "gender": "男",
                    "health_conditions": ["高血压"],
                    "habits": ["早起"],
                }
            ]
        }
    }


# ---------------------------------------------------------------------------
# Generate Reminder - Request
# ---------------------------------------------------------------------------

class GenerateReminderRequest(BaseModel):
    """Request body for POST /generate_reminder."""

    user_request: str = Field(..., description="What to remind (e.g. 早上7点吃高血压药)")
    scene: str = Field(
        ...,
        description="Scene: medicine, diet, travel, safety, health_monitoring, social, entertainment, routine (legacy: exercise/sleep/hospital)",
    )
    reminder_time: str = Field(..., description="Reminder time (e.g. 早上7点)")
    repeat_type: RepeatType = Field(..., description="Repeat: once (仅此一次), daily (每天), weekly (每周)")
    user_profile: UserProfile = Field(..., description="User profile for personalization")
    prefer_llm_first: bool | None = Field(
        default=None,
        description="Generation strategy switch. false=local model first (default), true=LLM first.",
    )

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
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
            ]
        }
    }


# ---------------------------------------------------------------------------
# Reminder Item (for storage / display / POST /reminders request)
# ---------------------------------------------------------------------------

class ReminderItem(BaseModel):
    """A single reminder item. Used for API responses and stored records."""

    id: str = Field(..., description="Unique reminder ID")
    source_side: SourceSide = Field(
        default="family",
        description='Who created this reminder record: "elder" or "family".',
    )
    scene: str = Field(..., description="Scene: medicine, diet, travel, safety, health_monitoring, social, entertainment, routine (legacy names like exercise/sleep/hospital)")
    user_request: str = Field(..., description="Original user request")
    reminder_text: str = Field(..., description="Generated reminder text")
    reminder_time: str = Field(..., description="When to remind (e.g. 早上7点)")
    repeat_type: RepeatType = Field(..., description="Repeat: once, daily, weekly")
    created_at: str = Field(..., description="Creation timestamp (ISO format)")
    target_user_type: str = Field(default="elderly", description="Target user type")
    user_profile: UserProfile | None = Field(default=None, description="User profile when created")

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "id": "abc-123",
                    "scene": "medicine",
                    "user_request": "早上7点吃药",
                    "reminder_text": "张爷爷，现在是早上7点，该吃药啦。",
                    "reminder_time": "早上7点",
                    "repeat_type": "daily",
                    "created_at": "2026-03-09T12:00:00",
                    "target_user_type": "elderly",
                    "user_profile": {
                        "name": "张爷爷",
                        "age": 72,
                        "gender": "男",
                        "health_conditions": ["高血压"],
                        "habits": ["早起"],
                    },
                }
            ]
        }
    }


class ReminderCreateRequest(BaseModel):
    """Request body for POST /reminders. id and created_at are auto-generated."""

    source_side: SourceSide = Field(
        default="family",
        description='Who creates this reminder: "elder" or "family".',
    )
    scene: str = Field(..., description="Scene: medicine, diet, travel, safety, health_monitoring, social, entertainment, routine (legacy names like exercise/sleep/hospital)")
    user_request: str = Field(..., description="Original user request")
    reminder_text: str = Field(..., description="Generated reminder text")
    reminder_time: str = Field(..., description="When to remind (e.g. 早上7�?")
    repeat_type: RepeatType = Field(..., description="Repeat: once, daily, weekly")
    user_profile: UserProfile = Field(..., description="User profile")
    target_user_type: str = Field(default="elderly", description="Target user type")

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "scene": "medicine",
                    "user_request": "早上7点吃药",
                    "reminder_text": "张爷爷，该吃药啦。",
                    "reminder_time": "早上7点",
                    "repeat_type": "daily",
                    "user_profile": {
                        "name": "张爷爷",
                        "age": 72,
                        "gender": "男",
                        "health_conditions": ["高血压"],
                        "habits": [],
                    },
                    "target_user_type": "elderly",
                }
            ]
        }
    }


# ---------------------------------------------------------------------------
# Generate Reminder - Response
# ---------------------------------------------------------------------------

class GenerateReminderResponse(BaseModel):
    """Response from POST /generate_reminder."""

    reminder_text: str = Field(..., description="Generated friendly reminder text")
    scene: str = Field(..., description="Scene of the reminder")
    personalized_tags: list[str] = Field(..., description="Tags based on user profile and scene")
    suggestion: str = Field(..., description="Suggestion for the user (e.g. repeat setting)")
    audio_url: str = Field(..., description="URL to the TTS audio file")

    # -----------------------------------------------------------------------
    # Structured scheduling info (for automatic reminder creation)
    # -----------------------------------------------------------------------
    # These fields are derived from user_request (time parsing rules).
    has_time: bool = Field(
        default=False,
        description="Whether user_request contains a clear, usable time expression.",
    )
    parsed_time_text: str = Field(
        default="",
        description="Recognized time text after normalization (e.g. 晚上9点). Empty if has_time=false.",
    )
    parsed_time_24h: str = Field(
        default="",
        description='Normalized 24-hour time string like "21:00". Empty if has_time=false.',
    )
    suggested_repeat_type: RepeatType = Field(
        default="once",
        description="Suggested repeat type for automatic scheduling (once/daily/weekly).",
    )
    can_auto_create_reminder: bool = Field(
        default=False,
        description="Whether backend can reliably create a scheduled reminder automatically.",
    )

    # New fields for LLM + hybrid generation
    style_tags: list[str] = Field(
        default_factory=list,
        description="Style tags for the reminder (e.g. warm, elder-friendly). For backward compatibility, often mirrors personalized_tags.",
    )
    health_tip: str = Field(
        default="",
        description="Short health-related tip generated together with the reminder text (can be empty if not available).",
    )
    generation_source: str = Field(
        default="fallback_rule",
        description='Where the reminder was generated: "local_model", "llm", or "fallback_rule".',
    )

    # Profiling (seconds, from time.perf_counter deltas). See main.py hooks.
    total_time: float = Field(
        default=0.0,
        ge=0.0,
        description="t3 - t1: parse + generation chain + TTS (seconds).",
    )
    generation_time: float = Field(
        default=0.0,
        ge=0.0,
        description="t2 - t1: time parse + _run_generation_chain until reminder_text ready (seconds).",
    )
    tts_time: float = Field(
        default=0.0,
        ge=0.0,
        description="t3 - t2: generate_speech + copy to static/audio (seconds).",
    )

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "reminder_text": "张爷爷，现在是早上7点，该吃高血压药啦。",
                    "scene": "medicine",
                    "personalized_tags": ["用药", "高血压", "早晨"],
                    "suggestion": "可设置为每天重复提醒。",
                    "audio_url": "/audio/reminder_abc123.mp3",
                    "style_tags": ["warm", "elder-friendly"],
                    "health_tip": "按时吃药，保持清淡饮食并适量运动有助于控制血压。",
                    "generation_source": "llm",
                    "total_time": 3.5,
                    "generation_time": 2.1,
                    "tts_time": 1.2,
                }
            ]
        }
    }


# ---------------------------------------------------------------------------
# Reminder (legacy /reminder endpoint - same as generate_reminder)
# ---------------------------------------------------------------------------

class ReminderRequest(BaseModel):
    """Request body for POST /reminder. Same structure as GenerateReminderRequest."""

    user_request: str = Field(..., description="What to remind")
    scene: str = Field(..., description="Scene: medicine, diet, travel, safety, health_monitoring, social, entertainment, routine (legacy names like exercise/sleep/hospital)")
    reminder_time: str = Field(..., description="Reminder time (e.g. 早上7�?")
    repeat_type: RepeatType = Field(..., description="Repeat: once, daily, weekly")
    user_profile: UserProfile = Field(..., description="User profile for personalization")
    prefer_llm_first: bool | None = Field(
        default=None,
        description="Generation strategy switch. false=local model first (default), true=LLM first.",
    )

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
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
            ]
        }
    }


class ReminderResponse(BaseModel):
    """Response from POST /reminder. Same structure as GenerateReminderResponse."""

    reminder_text: str = Field(..., description="Generated reminder text")
    scene: str = Field(..., description="Scene of the reminder")
    personalized_tags: list[str] = Field(..., description="Personalized tags")
    suggestion: str = Field(..., description="Suggestion for the user")
    audio_url: str = Field(..., description="URL to the TTS audio file")

    # Structured scheduling info (same fields as GenerateReminderResponse)
    has_time: bool = Field(
        default=False,
        description="Whether user_request contains a clear, usable time expression.",
    )
    parsed_time_text: str = Field(
        default="",
        description="Recognized time text after normalization (e.g. 晚上9点). Empty if has_time=false.",
    )
    parsed_time_24h: str = Field(
        default="",
        description='Normalized 24-hour time string like "21:00". Empty if has_time=false.',
    )
    suggested_repeat_type: RepeatType = Field(
        default="once",
        description="Suggested repeat type for automatic scheduling (once/daily/weekly).",
    )
    can_auto_create_reminder: bool = Field(
        default=False,
        description="Whether backend can reliably create a scheduled reminder automatically.",
    )

    style_tags: list[str] = Field(
        default_factory=list,
        description="Style tags for the reminder (e.g. warm, elder-friendly). For backward compatibility, often mirrors personalized_tags.",
    )
    health_tip: str = Field(
        default="",
        description="Short health-related tip generated together with the reminder text (can be empty if not available).",
    )
    generation_source: str = Field(
        default="fallback_rule",
        description='Where the reminder was generated: "local_model", "llm", or "fallback_rule".',
    )

    total_time: float = Field(default=0.0, ge=0.0, description="t3 - t1 (seconds).")
    generation_time: float = Field(default=0.0, ge=0.0, description="t2 - t1: parse + chain (seconds).")
    tts_time: float = Field(default=0.0, ge=0.0, description="t3 - t2 (seconds).")

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "reminder_text": "张爷爷，现在是早上7点，该吃药啦。",
                    "scene": "medicine",
                    "personalized_tags": ["用药", "早晨"],
                    "suggestion": "可设置为每天重复提醒。",
                    "audio_url": "/audio/reminder_abc123.mp3",
                    "style_tags": ["warm", "elder-friendly"],
                    "health_tip": "按时吃药并适当活动有助于保持身体健康。",
                    "generation_source": "llm",
                    "total_time": 3.5,
                    "generation_time": 2.1,
                    "tts_time": 1.2,
                }
            ]
        }
    }


# ---------------------------------------------------------------------------
# Misc
# ---------------------------------------------------------------------------

class MessageResponse(BaseModel):
    """Simple message response (e.g. for DELETE)."""

    message: str = Field(..., description="Status or result message")


# ---------------------------------------------------------------------------
# ASR (placeholder �?no real speech recognition yet)
# ---------------------------------------------------------------------------

class ASRPlaceholderResponse(BaseModel):
    """Response from POST /asr_placeholder. Fake recognized text for now."""

    text: str = Field(..., description="Recognized text (placeholder: fixed fake text)")


# ---------------------------------------------------------------------------
# TTS
# ---------------------------------------------------------------------------

class TTSRequest(BaseModel):
    """Request body for POST /tts."""

    text: str = Field(..., description="Text to convert to speech")
