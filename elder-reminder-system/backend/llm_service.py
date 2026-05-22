"""
Simple LLM-based reminder generation service.

This module upgrades the original rule / template based reminder generator
to a *hybrid* design:

1. Try to call Alibaba Cloud DashScope text generation API (LLM first).
2. If anything goes wrong (no API key, HTTP error, timeout, etc.),
   the caller can fall back to the existing rule-based generator.

The main entry point is `generate_reminder_with_llm(...)`.
It is written to be beginner-friendly and easy to understand.
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List

import requests


# Name of the environment variable which stores the DashScope API key.
DASHSCOPE_ENV_NAME = "DASHSCOPE_API_KEY"

# Default model name for DashScope text generation.
# We use a fast and low-cost model that is suitable for
# a graduation project prototype.
DEFAULT_LLM_MODEL = "qwen3.5-flash"

# DashScope OpenAI-compatible REST endpoint.
# qwen3.5-flash is only available via this compatible-mode endpoint (not the native text-generation one).
# See: https://help.aliyun.com/zh/model-studio/developer-reference/compatibility-of-openai-with-dashscope
DASHSCOPE_TEXT_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"


def build_llm_prompt(
    user_request: str,
    scene: str,
    reminder_time: str,
    repeat_type: str,
    user_profile: Dict[str, Any],
) -> str:
    """
    Build a natural language prompt (Chinese) for the LLM.

    Design goals:
    - Very clear description of the task (elderly reminder generation).
    - Describe the required style: warm, polite, short, easy to understand.
    - Mention that health conditions can be used to add gentle suggestions.
    - Mention the supported scenes so the model can adapt wording.
    - Strongly enforce: output must be JSON ONLY with required fields.
    """
    name = user_profile.get("name", "老人")
    age = user_profile.get("age", "")
    gender = user_profile.get("gender", "")
    health_conditions = user_profile.get("health_conditions") or []
    habits = user_profile.get("habits") or []

    health_str = "、".join(map(str, health_conditions)) if health_conditions else "无特别说明"
    habit_str = "、".join(map(str, habits)) if habits else "无特别说明"

    repeat_desc_map = {
        "once": "仅提醒一次",
        "daily": "每天这个时间提醒",
        "weekly": "每周这个时间提醒",
    }
    repeat_desc = repeat_desc_map.get(repeat_type, f"重复类型：{repeat_type}")

    prompt = f"""
你是一个毕业设计项目中的“面向独居老人的提醒生成助手”，
需要根据输入的信息生成适合老年人的中文语音提醒内容。

请严格按照下面的要求生成内容：

1. 风格要求：
   - 语气：温暖、礼貌、亲切、鼓励性（避免命令式口吻）
   - 长度：句子不要太长，尽量简短、清晰，适合老年人听懂
   - 用词：通俗易懂、避免生僻词和过多专业术语

2. 健康相关建议：
   - 如果老人有健康状况（如高血压、糖尿病等），
     可以在合适的情况下加入一句温和的健康建议，
     但不要涉及具体药品剂量或医学诊断，只给出生活方式小贴士。

3. 时间要求（非常重要）：
   - 提醒时间（reminder_time）必须原样用于输出，不能替换成其他时间。
   - 若用户需求中包含时间（如“晚上九点睡前吃安眠药”），输出中必须使用该时间。
   - 格式固定为：张爷爷，现在是{{提醒时间}}了，xxx。例如“张爷爷，现在是晚上9点了，该吃安眠药啦”。

4. 场景自适应（scene 字段）：
   - medicine：围绕“按时吃药、不要忘记服药”来提醒
   - diet：围绕“清淡饮食、合理搭配、少油少盐”来提醒
   - routine：围绕“作息规律、按时休息、早睡早起”等来提醒
   - safety：围绕“关好门窗、防滑、防摔、煤气安全”等来提醒
   - travel：围绕“出门安全、看好随身物品、注意天气和路线”等来提醒
   - health_monitoring：围绕“量血压、测血糖、定期体检”等来提醒
   - social：围绕“和家人朋友多联系、多聊天、多互动”等来提醒
   - entertainment：围绕“适当娱乐、看电视、听音乐、散步”等来提醒
   - 如果 scene 是其他值，可以做一个温和的通用提醒。

5. 输出格式（最重要）：
   你只能输出一个 JSON 对象字符串，不能包含任何额外文字、解释或注释。
   JSON 对象必须包含以下字段：
   - "reminder_text": string 类型，
       面向老人的中文提醒话术，适合直接语音播报。
   - "style_tags": 数组，
       例如 ["warm", "elder-friendly"]，用英文短标签描述风格。
   - "health_tip": string 类型，
       一句 10~25 字左右的中文健康小贴士，和提醒内容相关即可。

【提醒需求】
- 用户原始需求：{user_request}
- 场景：{scene}
- 提醒时间（必须用于输出）：{reminder_time}
- 重复类型：{repeat_desc}

注意：reminder_time 是用户设定的提醒时刻，输出中必须使用该时间，格式为“现在是{{reminder_time}}了，该xxx啦”。

【老人基本信息】
- 称呼：{name}
- 年龄：{age}
- 性别：{gender}
- 健康状况：{health_str}
- 生活习惯：{habit_str}

【严格输出要求】
现在请你直接输出一个 JSON 字符串，不要输出任何其他内容。
示例（仅供格式参考）：
{{
  "reminder_text": "示例提醒文本",
  "style_tags": ["warm", "elder-friendly"],
  "health_tip": "示例健康提示"
}}
"""

    # Strip leading spaces for nicer formatting
    return "\n".join(line.strip() for line in prompt.strip().splitlines())


def _build_prompt(
    user_request: str,
    scene: str,
    reminder_time: str,
    repeat_type: str,
    user_profile: Dict[str, Any],
) -> str:
    """
    Thin wrapper kept for backward compatibility.
    Currently it just calls `build_llm_prompt`.
    """
    return build_llm_prompt(
        user_request=user_request,
        scene=scene,
        reminder_time=reminder_time,
        repeat_type=repeat_type,
        user_profile=user_profile,
    )


def _call_dashscope(prompt: str) -> Dict[str, Any]:
    """
    Call DashScope text generation HTTP API with a simple JSON payload.

    Returns a dict with:
      - success: bool
      - text: generated full text (or empty string)
      - error: message if any
      - raw: raw HTTP / JSON payload for debugging
    """

    api_key = os.getenv(DASHSCOPE_ENV_NAME, "").strip()
    if not api_key:
        return {
            "success": False,
            "text": "",
            "error": f"{DASHSCOPE_ENV_NAME} is not set. Please configure your DashScope API key.",
            "raw": None,
        }

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }

    # OpenAI-compatible payload format (messages at top level).
    payload: Dict[str, Any] = {
        "model": DEFAULT_LLM_MODEL,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are an elderly reminder generation assistant for a graduation project. "
                    "You must always follow the user's instructions and return JSON ONLY."
                ),
            },
            {
                "role": "user",
                "content": prompt,
            },
        ],
    }

    # Timeout: DashScope can be slow; use 40s to reduce false fallbacks.
    timeout_sec = 40
    last_error: str | None = None
    for attempt in range(2):  # Retry once on timeout
        try:
            resp = requests.post(
                DASHSCOPE_TEXT_URL,
                headers=headers,
                data=json.dumps(payload),
                timeout=timeout_sec,
            )
            break
        except requests.RequestException as e:
            last_error = str(e)
            if "timed out" in last_error.lower() and attempt == 0:
                continue  # Retry once on timeout
            return {
                "success": False,
                "text": "",
                "error": f"HTTP request to DashScope failed: {e}",
                "raw": None,
            }
    else:
        return {
            "success": False,
            "text": "",
            "error": f"HTTP request to DashScope failed (timeout after retry): {last_error}",
            "raw": None,
        }

    raw_text = ""
    try:
        data = resp.json()
    except Exception:
        data = {"raw_text": resp.text}

    if resp.status_code != 200:
        return {
            "success": False,
            "text": "",
            "error": f"DashScope returned HTTP {resp.status_code}: {resp.text}",
            "raw": data,
        }

    # OpenAI-compatible API returns: data["choices"][0]["message"]["content"]
    try:
        choices = data.get("choices") or []
        if choices:
            message = choices[0].get("message") or {}
            raw_text = message.get("content", "") or ""
    except Exception:
        raw_text = ""

    if not raw_text.strip():
        return {
            "success": False,
            "text": "",
            "error": "DashScope response did not contain any text content.",
            "raw": data,
        }

    return {
        "success": True,
        "text": raw_text,
        "error": "",
        "raw": data,
    }


def _post_process_text(full_text: str) -> Dict[str, Any]:
    """
    Parse the LLM output as JSON and extract:
      - reminder_text: string
      - style_tags: list
      - health_tip: string

    If parsing fails, we raise a ValueError so that the caller
    can return a clean error message to the API.
    """
    try:
        obj = json.loads(full_text)
    except Exception as e:
        raise ValueError(f"Failed to parse LLM JSON output: {e}. Raw text: {full_text!r}")

    if not isinstance(obj, dict):
        raise ValueError(f"LLM output is not a JSON object: {obj!r}")

    reminder_text = str(obj.get("reminder_text", "") or "").strip()
    style_tags = obj.get("style_tags") or []
    health_tip = str(obj.get("health_tip", "") or "").strip()

    # Normalize style_tags to a simple list of short strings.
    if not isinstance(style_tags, list):
        style_tags = [str(style_tags)]
    else:
        style_tags = [str(t).strip() for t in style_tags if str(t).strip()]

    return {
        "reminder_text": reminder_text,
        "style_tags": style_tags,
        "health_tip": health_tip,
    }


def generate_reminder_with_llm(
    user_request: str,
    scene: str,
    reminder_time: str,
    repeat_type: str,
    user_profile: Dict[str, Any],
) -> Dict[str, Any]:
    """
    High-level helper for generating reminder text with an LLM.

    This function is designed to be *safe* and *easy to integrate*:

    - It only talks to the DashScope HTTP API using the `requests` library.
    - It never raises exceptions to the caller on purpose.
      Instead it returns a structured result with `success` and `error`.
    - On success, it returns reminder_text + a short health_tip, along with
      some style tags and a `generation_source` flag ("llm").
    - On failure, it returns an empty reminder_text and an error message,
      so that the caller can log it and fall back to rule-based generation.
    """

    try:
        prompt = _build_prompt(
            user_request=user_request,
            scene=scene,
            reminder_time=reminder_time,
            repeat_type=repeat_type,
            user_profile=user_profile,
        )

        llm_result = _call_dashscope(prompt)
        if not llm_result.get("success"):
            # LLM failed (no key / HTTP error / no content ...)
            return {
                "success": False,
                "reminder_text": "",
                "style_tags": [],
                "health_tip": "",
                "generation_source": "llm",
                "error": llm_result.get("error", "LLM generation failed"),
            }

        processed = _post_process_text(llm_result.get("text", ""))
        reminder_text = processed.get("reminder_text", "").strip()
        style_tags = processed.get("style_tags") or []
        health_tip = processed.get("health_tip", "").strip()

        if not reminder_text:
            return {
                "success": False,
                "reminder_text": "",
                "style_tags": [],
                "health_tip": "",
                "generation_source": "llm",
                "error": "LLM returned empty reminder text.",
            }

        return {
            "success": True,
            "reminder_text": reminder_text,
            "style_tags": style_tags,
            "health_tip": health_tip,
            "generation_source": "llm",
        }

    except Exception as e:
        # We never want this helper to crash the whole API.
        # All unexpected errors are wrapped into a friendly error message.
        return {
            "success": False,
            "reminder_text": "",
            "style_tags": [],
            "health_tip": "",
            "generation_source": "llm",
            "error": f"Unexpected error in generate_reminder_with_llm: {e}",
        }

