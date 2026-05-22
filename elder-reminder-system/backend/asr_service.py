"""
Simple ASR (Automatic Speech Recognition) service wrapper.

Main public function:

    transcribe_audio(file_path: str) -> dict

The FastAPI layer calls this function and uses its result.

The returned dict always has the same structure:

{
  "success": true/false,
  "recognized_text": "...",   # empty string on failure
  "raw_response": {...}       # provider specific details or error info
}

Right now:
- If DASHSCOPE_API_KEY is available, we TRY to call Alibaba Cloud ASR
  via realtime WebSocket (DashScope).
- If anything goes wrong (no key, missing libs, network error, etc.),
  we return a clear fallback result and print debug logs so it is easy
  to see where the problem happened.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import struct
import wave
from pathlib import Path
from typing import Any, Dict, Optional

from pydub import AudioSegment

# ---------------------------------------------------------------------------
# Configure pydub / ffmpeg paths (Windows)
# ---------------------------------------------------------------------------
#
# NOTE: 请确认下面两个路径与本机实际安装位置完全一致。
# 你提供的路径是：
#   C:\ffmpeg\ffmpeg-8.0.1-essentials_build\bin\ffmpeg.exe
#   C:\ffmpeg\ffmpeg-8.0.1-essentials_build\bin\ffprobe.exe
#
FFMPEG_DIR = r"C:\ffmpeg\ffmpeg-8.0.1-essentials_build\bin"
FFMPEG_PATH = rf"{FFMPEG_DIR}\ffmpeg.exe"
FFPROBE_PATH = rf"{FFMPEG_DIR}\ffprobe.exe"

# 1. 直接告诉 pydub 使用哪个可执行文件
AudioSegment.converter = FFMPEG_PATH
AudioSegment.ffmpeg = FFMPEG_PATH  # 某些版本的 pydub 使用 ffmpeg 字段
AudioSegment.ffprobe = FFPROBE_PATH

# 2. 把 ffmpeg 目录插入到当前进程的 PATH，确保子进程也能找到它
os.environ["PATH"] = FFMPEG_DIR + os.pathsep + os.environ.get("PATH", "")

from pydub import AudioSegment
from pydub.utils import which

# ---------------------------------------------------------------------------
# Configure pydub to use system ffmpeg/ffprobe
# ---------------------------------------------------------------------------

AudioSegment.converter = which("ffmpeg")
AudioSegment.ffprobe = which("ffprobe")


def _resample_pcm_linear(pcm_bytes: bytes, from_rate: int, to_rate: int = 16000) -> bytes:
    """
    将 16-bit 小端 PCM 从 from_rate 重采样到 to_rate（线性插值）。
    用于把 44.1kHz/48kHz 等转为 16kHz 以满足阿里云 ASR 要求。
    """
    if from_rate == to_rate:
        return pcm_bytes
    samples = []
    for i in range(0, len(pcm_bytes), 2):
        samples.append(struct.unpack_from("<h", pcm_bytes, i)[0])
    n_in = len(samples)
    n_out = int(round(n_in * to_rate / from_rate))
    if n_out <= 0:
        return pcm_bytes
    out = []
    for i in range(n_out):
        pos = i * from_rate / to_rate
        idx = int(pos)
        frac = pos - idx
        if idx >= n_in - 1:
            out.append(samples[-1])
        else:
            a, b = samples[idx], samples[idx + 1]
            out.append(int(a + (b - a) * frac))
    return struct.pack("<%dh" % len(out), *out)


def _read_wav_from_bytes(raw: bytes) -> tuple[int, int, int, bytes]:
    """
    从字节中解析 WAV，返回 (nchannels, sampwidth, framerate, pcm_frames)。
    若文件头前有多余字节，会在前 1KB 内查找 RIFF 再解析。
    """
    # 先直接尝试
    try:
        with wave.open(io.BytesIO(raw), "rb") as wav:
            return (
                wav.getnchannels(),
                wav.getsampwidth(),
                wav.getframerate(),
                wav.readframes(wav.getnframes()),
            )
    except Exception:
        pass
    # 常见情况：Swagger/上传在文件前加了少量字节，在开头查找 RIFF
    riff_at = raw.find(b"RIFF", 0, min(1024, len(raw)))
    if riff_at >= 0 and riff_at + 12 <= len(raw) and raw[riff_at + 8 : riff_at + 12] == b"WAVE":
        try:
            with wave.open(io.BytesIO(raw[riff_at:]), "rb") as wav:
                return (
                    wav.getnchannels(),
                    wav.getsampwidth(),
                    wav.getframerate(),
                    wav.readframes(wav.getnframes()),
                )
        except Exception:
            pass
    raise ValueError("Not a valid WAV (no RIFF header found or unreadable)")


def _decode_m4a_or_mp3_to_pcm(file_path: Path) -> bytes:
    """
    用 pydub 将 M4A/MP3 等格式解码为 PCM 16-bit 单声道 16kHz。
    需要系统已安装 ffmpeg。失败时抛出异常。
    """
    from pydub import AudioSegment

    seg = AudioSegment.from_file(str(file_path))
    seg = seg.set_frame_rate(16000).set_channels(1)
    return seg.raw_data


def _read_pcm_from_file(file_path: Path) -> bytes:
    """
    读取音频文件并转为 PCM 16-bit 单声道 16kHz，供阿里云实时 ASR 使用。
    支持 WAV（任意采样率/立体声）；支持 M4A/MP3 等（需 pydub + ffmpeg）。
    """
    raw = file_path.read_bytes()
    try:
        nchannels, sampwidth, framerate, frames = _read_wav_from_bytes(raw)
    except Exception as e:
        print(f"[ASR] WAV parse failed ({e}), first 8 bytes (hex): {raw[:8].hex()!r}")
        if len(raw) > 44 and raw[:4] == b"RIFF" and raw[8:12] == b"WAVE":
            return raw[44:]
        # 常见情况：扩展名为 .wav 但实际是 M4A/MP4（头为 ....ftyp）
        if len(raw) >= 8 and raw[4:8] == b"ftyp":
            print("[ASR] Detected M4A/MP4 (ftyp), decoding with pydub to PCM 16kHz...")
            # 这里直接调用 pydub+ffmpeg 做解码，如果失败，让异常向上抛出，
            # 这样日志里能看到更详细的错误信息，方便排查。
            return _decode_m4a_or_mp3_to_pcm(file_path)
        return raw

    if sampwidth != 2:
        print(f"[ASR] WAV sample width {sampwidth} not 16-bit, may sound wrong.")
    # 立体声 -> 取左声道
    if nchannels == 2:
        samples = []
        for i in range(0, len(frames), 4):
            samples.append(frames[i : i + 2])
        frames = b"".join(samples)
    elif nchannels != 1:
        print(f"[ASR] WAV channels {nchannels}, using first channel.")
        step = nchannels * 2
        mono = []
        for i in range(0, len(frames), step):
            mono.append(frames[i : i + 2])
        frames = b"".join(mono)

    # 采样率不是 16kHz 则重采样
    if framerate != 16000:
        print(f"[ASR] Resampling WAV {framerate} Hz -> 16000 Hz.")
        frames = _resample_pcm_linear(frames, framerate, 16000)
    return frames


def _has_aliyun_credentials() -> bool:
    """
    Check whether Alibaba Cloud ASR credentials are configured.

    For now we simply check DASHSCOPE_API_KEY and print the result
    for easier debugging.
    """
    api_key = os.getenv("DASHSCOPE_API_KEY", "").strip()
    if api_key:
        print("[ASR] DASHSCOPE_API_KEY detected (length = %d)" % len(api_key))
        return True
    else:
        print("[ASR] DASHSCOPE_API_KEY is NOT set. Placeholder fallback will be used.")
        return False


async def _transcribe_with_aliyun_ws(file_path: Path) -> Dict[str, Any]:
    """
    Internal helper: call Alibaba Cloud realtime ASR via WebSocket.

    This is a minimal, graduation-project-friendly skeleton. It follows
    the general pattern of DashScope realtime ASR:

    1. Connect to:
       wss://dashscope.aliyuncs.com/api-ws/v1/realtime?model=qwen3-asr-flash-realtime
    2. Send a session.update message to configure manual mode (no VAD)
    3. Stream audio chunks (input.audio messages)
    4. Send a commit message to indicate audio is complete
    5. Wait for final transcription events and collect the text

    Many details (exact JSON fields) are marked with TODO so that you can
    refine them according to the latest official documentation.
    """
    api_key = os.getenv("DASHSCOPE_API_KEY", "").strip()
    if not api_key:
        print("[ASR] _transcribe_with_aliyun_ws called but DASHSCOPE_API_KEY is missing.")
        return {
            "success": False,
            "recognized_text": "",
            "raw_response": {
                "error": "missing_api_key",
                "message": "DASHSCOPE_API_KEY is not set in environment.",
            },
        }

    # Import websockets lazily so that the rest of the project does not
    # require it unless you really use ASR.
    try:
        import websockets  # type: ignore[import]
    except ImportError as e:  # pragma: no cover - environment dependent
        return {
            "success": False,
            "recognized_text": "",
            "raw_response": {
                "error": "missing_dependency",
                "message": "Please install websockets: pip install websockets",
                "detail": str(e),
            },
        }

    ws_url = (
        "wss://dashscope.aliyuncs.com/api-ws/v1/realtime"
        "?model=qwen3-asr-flash-realtime"
    )

    # 读取 PCM：WAV 会去掉文件头，符合 DashScope 要求（PCM 16kHz）
    audio_bytes = _read_pcm_from_file(file_path)
    # 只保留最终识别结果；.text 是流式中间结果，不应拼接
    final_transcript = ""

    print(f"[ASR] Connecting to Aliyun ASR WebSocket: {ws_url}")
    try:
        async with websockets.connect(
            ws_url,
            additional_headers={
                "Authorization": f"Bearer {api_key}",
                "OpenAI-Beta": "realtime=v1",
            },
        ) as ws:
            print("[ASR] WebSocket connection established.")
            # 1) session.update：与阿里云文档一致，manual 模式，PCM 16kHz
            session_update = {
                "event_id": "event_session_update",
                "type": "session.update",
                "session": {
                    "modalities": ["text"],
                    "input_audio_format": "pcm",
                    "sample_rate": 16000,
                    "input_audio_transcription": {"language": "zh"},
                    "turn_detection": None,
                },
            }
            print("[ASR] Sending session.update (manual, pcm 16kHz).")
            await ws.send(json.dumps(session_update, ensure_ascii=False))

            try:
                initial_msg = await asyncio.wait_for(ws.recv(), timeout=2.0)
                print("[ASR] Initial message from server (truncated):", str(initial_msg)[:200])
            except asyncio.TimeoutError:
                print("[ASR] No initial message within 2s (may be OK).")

            # 2) 按文档用 input_audio_buffer.append，audio 为 base64
            chunk_size = 3200  # ~0.1s @ PCM16/16kHz，与文档示例一致
            print(f"[ASR] Streaming PCM in chunks of {chunk_size} bytes, total {len(audio_bytes)} bytes.")
            for i in range(0, len(audio_bytes), chunk_size):
                chunk = audio_bytes[i : i + chunk_size]
                audio_b64 = base64.b64encode(chunk).decode("ascii")
                append_msg = {
                    "event_id": f"event_append_{i}",
                    "type": "input_audio_buffer.append",
                    "audio": audio_b64,
                }
                await ws.send(json.dumps(append_msg))
            print("[ASR] Finished sending audio chunks.")

            # 3) 提交缓冲区并结束会话（文档：input_audio_buffer.commit + session.finish）
            commit_msg = {"event_id": "event_commit", "type": "input_audio_buffer.commit"}
            print("[ASR] Sending input_audio_buffer.commit.")
            await ws.send(json.dumps(commit_msg))
            finish_msg = {"event_id": "event_finish", "type": "session.finish"}
            print("[ASR] Sending session.finish.")
            await ws.send(json.dumps(finish_msg))

            # 4) 接收识别结果：收集 transcript / text，并打印完整 error
            while True:
                try:
                    msg_str = await asyncio.wait_for(ws.recv(), timeout=5.0)
                except asyncio.TimeoutError:
                    print("[ASR] No more messages within 5s. Stopping.")
                    break
                try:
                    msg = json.loads(msg_str)
                except json.JSONDecodeError:
                    print("[ASR] Non-JSON message (ignored).")
                    continue

                event_type = msg.get("type")
                print("[ASR] Received message type:", event_type)

                if event_type == "error":
                    print("[ASR] Server error (full):", json.dumps(msg, ensure_ascii=False, indent=2))
                    continue
                # 只取「最终结果」；.text 为流式中间结果（注意→注意，→注意，这…），不参与最终文案
                if event_type == "conversation.item.input_audio_transcription.completed":
                    t = (msg.get("transcript") or "").strip()
                    if t:
                        final_transcript = t
                elif event_type == "conversation.item.input_audio_transcription.text":
                    pass  # 忽略中间结果，避免重复拼接
                elif event_type == "session.finished":
                    t = (msg.get("transcript") or "").strip()
                    if t:
                        final_transcript = t

    except Exception as e:
        # Any error in WebSocket flow falls back to a safe failure result.
        print("[ASR] Exception during WebSocket ASR:", repr(e))
        return {
            "success": False,
            "recognized_text": "",
            "raw_response": {
                "error": "asr_ws_exception",
                "message": str(e),
            },
        }

    final_text = final_transcript.strip()
    print("[ASR] Final recognized text:", final_text)
    if not final_text:
        return {
            "success": False,
            "recognized_text": "",
            "raw_response": {
                "error": "empty_result",
                "message": "No transcription text was received from ASR service.",
            },
        }

    return {
        "success": True,
        "recognized_text": final_text,
        "raw_response": {
            "provider": "aliyun_dashscope_ws",
        },
    }


def _build_placeholder_result(audio_path: Path) -> Dict[str, Any]:
    """Return the placeholder result when ASR is not configured."""
    fallback_text = "ASR_PLACEHOLDER_FALLBACK_TRIGGERED"
    print("[ASR] Placeholder fallback is being used. Returning fallback text.")
    return {
        "success": True,
        "recognized_text": fallback_text,
        "raw_response": {
            "provider": "placeholder",
            "note": "Alibaba Cloud ASR not configured; using fixed demo text.",
            "file_path": str(audio_path),
        },
    }


async def transcribe_audio_async(file_path: str) -> Dict[str, Any]:
    """
    Async version of transcribe_audio for use inside FastAPI (or any asyncio context).

    Use this from async endpoints. It awaits the WebSocket ASR directly instead of
    calling asyncio.run(), so it works when an event loop is already running.
    """
    audio_path = Path(file_path)

    if not audio_path.exists():
        print(f"[ASR] transcribe_audio_async: file not found at {audio_path}")
        return {
            "success": False,
            "recognized_text": "",
            "raw_response": {
                "error": "file_not_found",
                "message": f"Audio file not found: {audio_path}",
            },
        }

    print(f"[ASR] transcribe_audio_async called with file: {audio_path}")

    if _has_aliyun_credentials():
        print("[ASR] Using Aliyun DashScope WebSocket ASR engine (async).")
        try:
            result = await _transcribe_with_aliyun_ws(audio_path)
            print("[ASR] Result from WebSocket ASR:", result)
            return result
        except Exception as e:
            print("[ASR] Exception in WebSocket ASR:", repr(e))
            return {
                "success": False,
                "recognized_text": "",
                "raw_response": {
                    "error": "asr_exception",
                    "message": str(e),
                },
            }

    return _build_placeholder_result(audio_path)


def transcribe_audio(file_path: str) -> Dict[str, Any]:
    """
    Transcribe an audio file into text (synchronous).

    Use this from sync code (e.g. CLI scripts). When called from FastAPI,
    use transcribe_audio_async() instead to avoid "asyncio.run() cannot be
    called from a running event loop".
    """
    audio_path = Path(file_path)

    if not audio_path.exists():
        print(f"[ASR] transcribe_audio: file not found at {audio_path}")
        return {
            "success": False,
            "recognized_text": "",
            "raw_response": {
                "error": "file_not_found",
                "message": f"Audio file not found: {audio_path}",
            },
        }

    print(f"[ASR] transcribe_audio called with file: {audio_path}")

    if _has_aliyun_credentials():
        print("[ASR] Using Aliyun DashScope WebSocket ASR engine (sync).")
        try:
            result = asyncio.run(_transcribe_with_aliyun_ws(audio_path))
            print("[ASR] Result from WebSocket ASR:", result)
            return result
        except RuntimeError as e:
            print("[ASR] RuntimeError (event loop already running? Use transcribe_audio_async):", repr(e))
            return {
                "success": False,
                "recognized_text": "",
                "raw_response": {
                    "error": "event_loop_error",
                    "message": str(e),
                },
            }

    return _build_placeholder_result(audio_path)

