"""
Elderly Reminder System - FastAPI Backend

API structure:
  - Reminder generation:  POST /generate_reminder   (generate reminder content + TTS)
  - TTS:                  POST /tts                 (generate speech from text)
  - Full flow (optional): POST /reminder            (generate + TTS in one call; kept for compatibility)
  - Reminder management:  POST/GET/DELETE /reminders, GET /reminders/{id}
  - ASR (real):           POST /asr                 (upload audio and get recognized text via Aliyun or placeholder)
  - ASR (placeholder):    POST /asr_placeholder     (accept audio, return fake text; kept for debugging)
"""

import os
import shutil
import time
import uuid
from pathlib import Path

from fastapi import File, FastAPI, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from asr_service import transcribe_audio_async
from models import (
    ASRPlaceholderResponse,
    GenerateReminderRequest,
    GenerateReminderResponse,
    MessageResponse,
    ReminderCreateRequest,
    ReminderItem,
    ReminderRequest,
    ReminderResponse,
    TTSRequest,
)
from reminder_generator import (
    generate_reminder_extended,
    get_effective_reminder_time,
    parse_scheduling_info,
)
from reminder_store import create_reminder, delete_reminder, get_reminder_by_id, list_reminders
from tts_service import generate_speech
from llm_service import generate_reminder_with_llm
from local_model_service import generate_reminder_with_local_model, warmup_local_model

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

AUDIO_DIR = Path(__file__).parent / "static" / "audio"
AUDIO_DIR.mkdir(parents=True, exist_ok=True)
FRONTEND_DIR = Path(__file__).parent.parent / "mobile" / "dist"

# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Elderly Reminder API",
    description="Generate friendly reminders and turn them into speech for elderly users.",
    version="1.0.0",
    openapi_tags=[
        {
            "name": "Reminder generation",
            "description": "Generate reminder text from user request and profile. Returns text, tags, suggestion, and TTS audio URL.",
        },
        {
            "name": "TTS",
            "description": "Convert text to speech. Returns an MP3 audio file.",
        },
        {
            "name": "Full flow",
            "description": "Optional one-call endpoint: generate reminder and TTS together. Kept for compatibility.",
        },
        {
            "name": "Reminder management",
            "description": "CRUD for saved reminder records (create, list, get by ID, delete).",
        },
        {
            "name": "ASR",
            "description": "Real ASR endpoint. Upload audio and get recognized text using Aliyun DashScope if configured; falls back to a safe failure or placeholder.",
        },
        {
            "name": "ASR (placeholder)",
            "description": "Accept uploaded audio and return fake recognized text. No real speech recognition yet.",
        },
    ],
)

# CORS: allow all origins for development (when using separate dev server)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/audio", StaticFiles(directory=str(AUDIO_DIR)), name="audio")

# Generation strategy switch:
# - default False: local model first (recommended)
# - set env REMINDER_PREFER_LLM_FIRST=true to switch default to LLM first
DEFAULT_PREFER_LLM_FIRST = os.getenv("REMINDER_PREFER_LLM_FIRST", "false").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}


def _cleanup_generated_audio(path: str) -> None:
    """
    Remove temporary audio file only.
    Keep cached/static files so repeated requests can reuse them.
    """
    p = Path(path)
    if not p.exists():
        return
    cache_dir = (Path(__file__).parent / "static" / "tts_cache").resolve()
    try:
        if p.resolve().is_relative_to(cache_dir):
            return
    except Exception:
        pass
    p.unlink(missing_ok=True)


@app.on_event("startup")
def _startup_warmup() -> None:
    """
    Startup warmup to reduce first-request latency.
    Failures are logged but do not block service startup.
    """
    result = warmup_local_model()
    if not result.get("success"):
        print(f"[startup] Local model warmup skipped: {result.get('error', 'unknown')}")
    else:
        print(f"[startup] Local model warmup ready: {result.get('model_dir', '')}")


def _run_generation_chain(
    *,
    user_request: str,
    scene: str,
    reminder_time: str,
    repeat_type: str,
    user_profile: dict,
    prefer_llm_first: bool,
) -> tuple[str, list[str], str, list[str], str, str]:
    """
    Execute generation chain and return:
      (reminder_text, personalized_tags, suggestion, style_tags, health_tip, generation_source)
    """
    if prefer_llm_first:
        chain = ("llm", "local", "rule")
    else:
        chain = ("local", "llm", "rule")

    for mode in chain:
        if mode == "llm":
            result = generate_reminder_with_llm(
                user_request=user_request,
                scene=scene,
                reminder_time=reminder_time,
                repeat_type=repeat_type,
                user_profile=user_profile,
            )
            if result.get("success"):
                reminder_text = result.get("reminder_text", "").strip()
                style_tags = [t for t in (result.get("style_tags") or []) if t]
                health_tip = result.get("health_tip", "").strip()
                suggestion = health_tip or "请按时遵从提醒，保持良好生活习惯。"
                return (
                    reminder_text,
                    list(style_tags),
                    suggestion,
                    style_tags,
                    health_tip,
                    result.get("generation_source", "llm"),
                )
            print(f"[generate_reminder] LLM failed: {result.get('error', 'unknown')}")

        elif mode == "local":
            result = generate_reminder_with_local_model(
                user_request=user_request,
                scene=scene,
                reminder_time=reminder_time,
                repeat_type=repeat_type,
                user_profile=user_profile,
            )
            if result.get("success"):
                reminder_text = result.get("reminder_text", "").strip()
                style_tags = [t for t in (result.get("style_tags") or []) if t]
                health_tip = result.get("health_tip", "").strip()
                suggestion = health_tip or "请按时遵从提醒，保持良好生活习惯。"
                return (
                    reminder_text,
                    list(style_tags),
                    suggestion,
                    style_tags,
                    health_tip,
                    result.get("generation_source", "local_model"),
                )
            print(f"[generate_reminder] Local model failed: {result.get('error', 'unknown')}")
        else:
            reminder_text, personalized_tags, suggestion = generate_reminder_extended(
                user_request=user_request,
                scene=scene,
                reminder_time=reminder_time,
                repeat_type=repeat_type,
                user_profile=user_profile,
            )
            style_tags = list(personalized_tags)
            health_tip = suggestion
            return (
                reminder_text,
                personalized_tags,
                suggestion,
                style_tags,
                health_tip,
                "fallback_rule",
            )

    # Should never hit here; keep a final safe fallback.
    reminder_text, personalized_tags, suggestion = generate_reminder_extended(
        user_request=user_request,
        scene=scene,
        reminder_time=reminder_time,
        repeat_type=repeat_type,
        user_profile=user_profile,
    )
    return reminder_text, personalized_tags, suggestion, list(personalized_tags), suggestion, "fallback_rule"


def _run_generate_reminder_timed(
    *,
    user_request: str,
    scene: str,
    reminder_time: str,
    repeat_type: str,
    user_profile: dict,
    prefer_llm_first: bool,
) -> tuple[
    str,
    list[str],
    str,
    list[str],
    str,
    str,
    dict,
    str,
    float,
    float,
    float,
]:
    """
    scheduling parse -> generation chain -> TTS, with wall-clock splits:

    - t1: start (beginning of this helper)
    - t2: after text generation (reminder_text ready: parse + _run_generation_chain)
    - t3: after TTS file is written

    total_time     = t3 - t1
    generation_time = t2 - t1
    tts_time       = t3 - t2

    Note: generation_time includes get_effective_reminder_time + parse_scheduling_info.
    """
    t1 = time.perf_counter()

    effective_time = get_effective_reminder_time(user_request, reminder_time)
    scheduling_info = parse_scheduling_info(user_request)

    reminder_text, personalized_tags, suggestion, style_tags, health_tip, generation_source = _run_generation_chain(
        user_request=user_request,
        scene=scene,
        reminder_time=effective_time or reminder_time,
        repeat_type=repeat_type,
        user_profile=user_profile,
        prefer_llm_first=prefer_llm_first,
    )
    t2 = time.perf_counter()

    temp_path = generate_speech(reminder_text)
    filename = f"reminder_{uuid.uuid4().hex}.mp3"
    dest_path = AUDIO_DIR / filename
    shutil.copy(temp_path, dest_path)
    _cleanup_generated_audio(temp_path)
    audio_url = f"/audio/{filename}"
    t3 = time.perf_counter()

    generation_time = t2 - t1
    _tts_time = t3 - t2
    total_time = t3 - t1

    print(
        f"[generate_reminder timing] total={total_time:.3f}s "
        f"(generation={generation_time:.3f}s + tts={_tts_time:.3f}s)"
    )

    return (
        reminder_text,
        personalized_tags,
        suggestion,
        style_tags,
        health_tip,
        generation_source,
        scheduling_info,
        audio_url,
        generation_time,
        _tts_time,
        total_time,
    )


# ---------------------------------------------------------------------------
# 1. Reminder generation — generate reminder content (+ TTS)
# ---------------------------------------------------------------------------

@app.post(
    "/generate_reminder",
    response_model=GenerateReminderResponse,
    tags=["Reminder generation"],
    summary="Generate reminder content",
    description="Generate reminder text from user request, scene, and user profile. "
    "Also generates TTS and returns the audio URL. Use this when you need personalized reminder text, tags, suggestion, and audio in one response.",
)
def api_generate_reminder(body: GenerateReminderRequest) -> GenerateReminderResponse:
    """Generate reminder content and TTS; return JSON with reminder_text, scene, tags, suggestion, and audio_url."""
    if not body.user_request or not body.user_request.strip():
        raise HTTPException(status_code=400, detail="user_request cannot be empty.")

    profile_dict = body.user_profile.model_dump()
    prefer_llm_first = DEFAULT_PREFER_LLM_FIRST if body.prefer_llm_first is None else body.prefer_llm_first

    (
        reminder_text,
        personalized_tags,
        suggestion,
        style_tags,
        health_tip,
        generation_source,
        scheduling_info,
        audio_url,
        generation_time,
        tts_time,
        total_time,
    ) = _run_generate_reminder_timed(
        user_request=body.user_request,
        scene=body.scene,
        reminder_time=body.reminder_time,
        repeat_type=body.repeat_type,
        user_profile=profile_dict,
        prefer_llm_first=prefer_llm_first,
    )

    return GenerateReminderResponse(
        reminder_text=reminder_text,
        scene=body.scene,
        personalized_tags=personalized_tags,
        suggestion=suggestion,
        audio_url=audio_url,
        has_time=scheduling_info["has_time"],
        parsed_time_text=scheduling_info["parsed_time_text"],
        parsed_time_24h=scheduling_info["parsed_time_24h"],
        suggested_repeat_type=scheduling_info["suggested_repeat_type"],
        can_auto_create_reminder=scheduling_info["can_auto_create_reminder"],
        style_tags=style_tags,
        health_tip=health_tip,
        generation_source=generation_source,
        total_time=total_time,
        generation_time=generation_time,
        tts_time=tts_time,
    )


# ---------------------------------------------------------------------------
# 2. TTS — generate speech from text
# ---------------------------------------------------------------------------

@app.post(
    "/tts",
    tags=["TTS"],
    summary="Text to speech",
    description="Convert any text to speech and return an MP3 file. Use this when you already have text and only need audio. "
    "Kept for compatibility with clients that call TTS separately.",
)
def api_tts(body: TTSRequest) -> Response:
    """Return MP3 audio for the given text."""
    if not body.text or not body.text.strip():
        raise HTTPException(status_code=400, detail="Text cannot be empty.")

    temp_path = generate_speech(body.text.strip())
    try:
        audio_bytes = Path(temp_path).read_bytes()
        return Response(
            content=audio_bytes,
            media_type="audio/mpeg",
            headers={"Content-Disposition": "attachment; filename=reminder.mp3"},
        )
    finally:
        _cleanup_generated_audio(temp_path)


# ---------------------------------------------------------------------------
# 3. Full flow — optional one-call endpoint (generate + TTS)
# ---------------------------------------------------------------------------

@app.post(
    "/reminder",
    response_model=ReminderResponse,
    tags=["Full flow"],
    summary="Full flow (generate + TTS)",
    description="One-call endpoint: generate reminder content and TTS, then return JSON with reminder text and audio URL. "
    "Same behavior as /generate_reminder; kept for compatibility with clients that use this path.",
)
def api_reminder(body: ReminderRequest) -> ReminderResponse:
    """Generate reminder and TTS in one request; return reminder_text, scene, tags, suggestion, audio_url."""
    if not body.user_request or not body.user_request.strip():
        raise HTTPException(status_code=400, detail="user_request cannot be empty.")

    profile_dict = body.user_profile.model_dump()
    prefer_llm_first = DEFAULT_PREFER_LLM_FIRST if body.prefer_llm_first is None else body.prefer_llm_first
    (
        reminder_text,
        personalized_tags,
        suggestion,
        style_tags,
        health_tip,
        generation_source,
        scheduling_info,
        audio_url,
        generation_time,
        tts_time,
        total_time,
    ) = _run_generate_reminder_timed(
        user_request=body.user_request,
        scene=body.scene,
        reminder_time=body.reminder_time,
        repeat_type=body.repeat_type,
        user_profile=profile_dict,
        prefer_llm_first=prefer_llm_first,
    )

    return ReminderResponse(
        reminder_text=reminder_text,
        scene=body.scene,
        personalized_tags=personalized_tags,
        suggestion=suggestion,
        audio_url=audio_url,
        has_time=scheduling_info["has_time"],
        parsed_time_text=scheduling_info["parsed_time_text"],
        parsed_time_24h=scheduling_info["parsed_time_24h"],
        suggested_repeat_type=scheduling_info["suggested_repeat_type"],
        can_auto_create_reminder=scheduling_info["can_auto_create_reminder"],
        style_tags=style_tags,
        health_tip=health_tip,
        generation_source=generation_source,
        total_time=total_time,
        generation_time=generation_time,
        tts_time=tts_time,
    )


# ---------------------------------------------------------------------------
# 4. Reminder management — CRUD for saved reminders
# ---------------------------------------------------------------------------

@app.post(
    "/reminders",
    response_model=ReminderItem,
    tags=["Reminder management"],
    summary="Create reminder record",
    description="Save a new reminder to storage. Send scene, user_request, reminder_text, reminder_time, repeat_type, user_profile, target_user_type. "
    "Returns the full saved reminder with auto-generated id and created_at.",
)
def api_create_reminder(body: ReminderCreateRequest) -> ReminderItem:
    """Create and save a reminder; return the full saved object."""
    item = body.model_dump()
    # If old clients don't send source_side, Pydantic default is "family".
    created = create_reminder(item)
    return ReminderItem.model_validate(created)


@app.get(
    "/reminders",
    response_model=list[ReminderItem],
    tags=["Reminder management"],
    summary="List all reminders",
    description="Return all saved reminder records, newest first. Use this to show the user's reminder list.",
)
def api_list_reminders() -> list[ReminderItem]:
    """Return all reminders as a list."""
    reminders = list_reminders()
    return [ReminderItem.model_validate(r) for r in reminders]


@app.get(
    "/reminders/{reminder_id}",
    response_model=ReminderItem,
    tags=["Reminder management"],
    summary="Get one reminder by ID",
    description="Return a single reminder by its id. Returns 404 if the id does not exist.",
)
def api_get_reminder(reminder_id: str) -> ReminderItem:
    """Return one reminder by id or 404."""
    reminder = get_reminder_by_id(reminder_id)
    if reminder is None:
        raise HTTPException(status_code=404, detail="Reminder not found")
    return ReminderItem.model_validate(reminder)


@app.delete(
    "/reminders/{reminder_id}",
    response_model=MessageResponse,
    tags=["Reminder management"],
    summary="Delete reminder by ID",
    description="Remove a reminder from storage by id. Returns 404 if the id does not exist. On success, returns a message.",
)
def api_delete_reminder(reminder_id: str) -> MessageResponse:
    """Delete one reminder by id or 404."""
    ok = delete_reminder(reminder_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Reminder not found")
    return MessageResponse(message="Deleted")


# ---------------------------------------------------------------------------
# 5. ASR endpoints — real ASR + placeholder
# ---------------------------------------------------------------------------

# Fixed fake text returned for any uploaded audio in the placeholder endpoint.
ASR_PLACEHOLDER_TEXT = "提醒老人晚上9点吃药"


@app.post(
    "/asr",
    tags=["ASR"],
    summary="ASR (real, Aliyun or placeholder)",
    description=(
        "Upload an audio file and get recognized text using Alibaba Cloud DashScope realtime ASR when configured. "
        "If credentials or dependencies are missing, returns a safe failure result. "
        "Use this endpoint for real speech-to-text integration in the app."
    ),
)
async def api_asr(
    file: UploadFile = File(..., description="Audio file to transcribe (e.g. from voice recording)"),
) -> dict:
    """
    Real ASR endpoint: accept one uploaded audio file, save it temporarily,
    call the ASR service, and return recognized text.

    Response JSON on success:
        {
          "success": true,
          "recognized_text": "...",
          "engine": "aliyun"
        }

    Response JSON on failure:
        {
          "success": false,
          "recognized_text": "",
          "engine": "aliyun",
          "error": "..."
        }
    """
    # 1. Read the uploaded file content into memory.
    data = await file.read()
    file_size = len(data) if data else 0
    print(f"[ASR API] /asr called with file name: {file.filename!r}, content_type: {file.content_type}, size: {file_size} bytes")

    if not data:
        print("[ASR API] Uploaded file is empty.")
        return {
            "success": False,
            "recognized_text": "",
            "engine": "aliyun",
            "error": "empty_file",
        }

    # 2. Save to a temporary folder under backend/data/asr_tmp.
    tmp_dir = Path(__file__).parent / "data" / "asr_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    # Use the original filename if present; otherwise generate one.
    filename = file.filename or f"upload_{uuid.uuid4().hex}.wav"
    tmp_path = tmp_dir / filename
    tmp_path.write_bytes(data)
    print(f"[ASR API] Saved uploaded audio to: {tmp_path}")

    # 3. Call the ASR service (async version so we don't hit "asyncio.run() in running loop").
    try:
        result = await transcribe_audio_async(str(tmp_path))
        print("[ASR API] Result from transcribe_audio_async:", result)
    except Exception as e:
        # Log any unexpected exceptions from the ASR service.
        print("[ASR API] Exception when calling transcribe_audio_async:", repr(e))
        result = {
            "success": False,
            "recognized_text": "",
            "raw_response": {
                "error": "transcribe_exception",
                "message": str(e),
            },
        }
    finally:
        # Best-effort cleanup of the temp file.
        try:
            tmp_path.unlink(missing_ok=True)
        except Exception as e:
            print(f"[ASR API] Failed to delete temp file {tmp_path}: {e!r}")

    # 4. Normalize response for the client.
    success = bool(result.get("success"))
    recognized_text = str(result.get("recognized_text") or "")

    if not success or not recognized_text.strip():
        # Extract a simple error message from raw_response if available.
        raw = result.get("raw_response") or {}
        error_msg = raw.get("message") or raw.get("error") or "ASR failed"
        return {
            "success": False,
            "recognized_text": "",
            "engine": "aliyun",
            "error": str(error_msg),
        }

    return {
        "success": True,
        "recognized_text": recognized_text,
        "engine": "aliyun",
    }


@app.post(
    "/asr_placeholder",
    response_model=ASRPlaceholderResponse,
    tags=["ASR (placeholder)"],
    summary="ASR placeholder (fixed demo text)",
    description=(
        "Upload an audio file; returns a fixed fake recognized text for debugging. "
        "No real speech recognition is called. "
        "Use this only to test client flows or when the real ASR is not ready."
    ),
)
async def api_asr_placeholder(
    file: UploadFile = File(..., description="Audio file to \"recognize\" (e.g. from voice recording)"),
) -> ASRPlaceholderResponse:
    """
    Placeholder ASR endpoint.

    - Accepts one uploaded audio file.
    - Ignores its content and returns a fixed demo sentence.
    - Kept temporarily for debugging and comparison with the real /asr endpoint.
    """
    # Do not read file.read() here — placeholder does not process the audio.
    return ASRPlaceholderResponse(text=ASR_PLACEHOLDER_TEXT)


# Serve frontend under /web/ so POST /asr_placeholder etc. are not caught by StaticFiles (which only allows GET and would return 405).
if FRONTEND_DIR.exists():
    app.mount("/web", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")

    @app.get("/")
    def _redirect_root():
        return RedirectResponse(url="/web/")


# ---------------------------------------------------------------------------
# Run with: uvicorn main:app --reload
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
