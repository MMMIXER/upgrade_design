"""
Text-to-speech service using edge-tts.

Generates natural, clear Chinese speech suitable for elderly users.
Output: MP3 file, returns file path.
"""

import asyncio
import hashlib
import os
import tempfile
from pathlib import Path

import edge_tts

# Voice: clear and natural for elderly listeners (slightly slower rate for clarity)
VOICE = "zh-CN-YunyangNeural"  # News-style, clear articulation
RATE = "-5%"  # Slightly slower for easier listening
_TTS_CACHE_DIR = Path(__file__).parent / "static" / "tts_cache"
_TTS_CACHE_DIR.mkdir(parents=True, exist_ok=True)


async def _generate_speech_async(text: str, output_path: str) -> None:
    """Internal async: stream audio from edge-tts and save to file."""
    communicate = edge_tts.Communicate(text, VOICE, rate=RATE)
    with open(output_path, "wb") as f:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])


def _cache_key(text: str) -> str:
    m = hashlib.sha256()
    m.update(VOICE.encode("utf-8"))
    m.update(b"|")
    m.update(RATE.encode("utf-8"))
    m.update(b"|")
    m.update(text.encode("utf-8"))
    return m.hexdigest()[:32]


def generate_speech(text: str) -> str:
    """
    Generate speech from Chinese text and save as MP3.

    Uses a clear, natural voice with slightly slower rate for elderly users.

    Args:
        text: Chinese text to convert to speech.

    Returns:
        Absolute path to the generated MP3 file.

    Raises:
        ValueError: If text is empty.
    """
    if not text or not text.strip():
        raise ValueError("Text cannot be empty.")

    text = text.strip()
    cache_path = _TTS_CACHE_DIR / f"{_cache_key(text)}.mp3"
    if cache_path.is_file():
        return str(cache_path.resolve())

    suffix = ".mp3"
    fd, path = tempfile.mkstemp(suffix=suffix)
    try:
        os.close(fd)
        asyncio.run(_generate_speech_async(text, path))
        generated = Path(path).resolve()
        try:
            cache_path.write_bytes(generated.read_bytes())
            generated.unlink(missing_ok=True)
            return str(cache_path.resolve())
        except Exception:
            # If cache write fails, still return generated temp file for compatibility.
            return str(generated)
    except Exception:
        Path(path).unlink(missing_ok=True)
        raise
