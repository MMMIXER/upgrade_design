"""
Reminder text generator for elderly users.

Graduation-project style: scene-aware, personalized, health-condition aware.
Rule-based + templates. No LLM APIs. Easy to understand.
"""

import re
from typing import Any

UserProfileLike = dict[str, Any] | None

# ---------------------------------------------------------------------------
# Supported scenes and labels
# ---------------------------------------------------------------------------

# New main scenes (aligned with graduation proposal)
MAIN_SCENES = [
    "medicine",
    "diet",
    "travel",
    "safety",
    "health_monitoring",
    "social",
    "entertainment",
    "routine",
]

# Legacy scene names kept for backward compatibility.
# They are mapped internally to the new main scenes.
LEGACY_SCENE_MAP = {
    "exercise": "routine",
    "sleep": "routine",
    "hospital": "health_monitoring",
}

SCENE_LABELS = {
    "medicine": "用药",
    "diet": "饮食",
    "travel": "出行",
    "safety": "安全",
    "health_monitoring": "健康监测",
    "social": "社交",
    "entertainment": "娱乐",
    "routine": "作息",
    "general": "日常",
}

# Scene detection: keywords in user_request → scene.
# We keep some legacy keys (exercise, sleep, hospital) but map them
# to the new main scenes using normalize_scene().
SCENE_KEYWORDS = {
    "medicine": ["药", "吃药", "降压", "降糖", "血压", "血糖", "钙片", "维生素", "感冒药", "胃药"],
    "diet": ["早餐", "午餐", "晚饭", "喝水", "牛奶", "水果", "酸奶", "粥", "点心", "蜂蜜"],
    "exercise": ["散步", "运动", "太极", "做操", "晨练", "慢走", "八段锦", "广场舞"],
    "sleep": ["睡觉", "午休", "午睡", "休息", "上床", "关灯"],
    "hospital": ["医院", "复诊", "体检", "拿药", "门诊", "抽血", "心电图", "B超", "牙医"],
    "safety": ["钥匙", "煤气", "门窗", "水电", "身份证", "保暖", "防滑", "锁门"],
    "social": ["聚会", "公园", "社区", "活动", "合唱", "书法", "棋牌", "同学", "邻里"],
    "entertainment": ["看戏", "新闻", "广播", "下棋", "电视剧", "评书", "书法", "报纸", "综艺"],
}

# Time pattern:
#   凌晨1点, 早上7点, 上午8点半, 下午3点, 傍晚6点, 晚上九点, 今晚8点 ...
# This is kept for basic matching, but the main parser below does NOT rely on a single regex.
TIME_PATTERN = re.compile(r"(凌晨|早上|上午|中午|下午|傍晚|晚上|今晚)(\d{1,2}|[零一二三四五六七八九十两]+)点(半)?")
# Map Chinese numerals to Arabic for normalization (e.g. 九 -> 9, 十二 -> 12)
_CHINESE_NUM: dict[str, int] = {
    "零": 0,
    "一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
    "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
    "两": 2,
}


# ---------------------------------------------------------------------------
# Time parsing (Chinese)
# ---------------------------------------------------------------------------

# Time-of-day keywords (spoken Chinese).
# We keep this list explicit so beginners can easily see what is supported.
_PERIOD_WORDS = (
    "凌晨",
    "早上",
    "上午",
    "中午",
    "下午",
    "傍晚",
    "晚上",
    "今晚",
)


def _normalize_period(period: str | None) -> str:
    """
    Normalize period words.

    - '今晚' is treated as '晚上'
    - '傍晚' is treated as '晚上' (roughly 18:00-20:00)
    """
    if not period:
        return ""
    if period in ("今晚", "傍晚"):
        return "晚上"
    return period


def _chinese_number_to_int(s: str) -> int | None:
    """
    Convert a small Chinese number into int.

    Supports common hour/minute forms used in speech:
    - 一, 二, 三 ... 九
    - 十, 十一, 十二 ... 十九
    - 二十, 二十五, 三十, 四十五, 五十九

    Returns None if parsing fails.
    """
    s = (s or "").strip()
    if not s:
        return None
    if s.isdigit():
        return int(s)

    # Direct single-character map
    if s in _CHINESE_NUM:
        return _CHINESE_NUM[s]

    # e.g. 十九, 十二
    if s.startswith("十"):
        if s == "十":
            return 10
        rest = s[1:]
        rest_v = _CHINESE_NUM.get(rest)
        return 10 + rest_v if rest_v is not None else None

    # e.g. 二十, 二十五
    if "十" in s:
        parts = s.split("十", 1)
        tens_s, ones_s = parts[0], parts[1]
        tens_v = _CHINESE_NUM.get(tens_s)
        if tens_v is None:
            return None
        if ones_s == "":
            return tens_v * 10
        ones_v = _CHINESE_NUM.get(ones_s)
        return tens_v * 10 + ones_v if ones_v is not None else None

    return None


def _convert_to_24h(period: str, hour: int) -> int:
    """
    Convert (period, hour) into 24-hour hour.
    period must be normalized (use _normalize_period).
    """
    # Mapping rules (explicit):
    # - 凌晨 / 早上 / 上午: 1-11 keep as-is; 12 -> 00
    # - 中午: 12 -> 12; 1-11 -> 13-23
    # - 下午 / 晚上: 1-11 -> 13-23; 12 -> 12
    if period in ("凌晨", "早上", "上午"):
        return 0 if hour == 12 else hour
    if period == "中午":
        return 12 if hour == 12 else hour + 12
    if period in ("下午", "晚上"):
        return 12 if hour == 12 else hour + 12
    return hour


def _parse_minute_suffix(s: str) -> tuple[int, str] | None:
    """
    Parse the minute part after '点'. Returns (minute, minute_text).

    Supports:
    - 半 -> 30
    - 一刻 -> 15
    - 三刻 -> 45
    - 19 / 19分
    - 十九 / 十九分
    - 二十五分
    """
    rest = (s or "").strip()
    if not rest:
        return (0, "")

    if rest.startswith("半"):
        return (30, "半")
    if rest.startswith("一刻"):
        return (15, "一刻")
    if rest.startswith("三刻"):
        return (45, "三刻")

    # digits: 19, 19分
    m = re.match(r"^(\d{1,2})(分)?", rest)
    if m:
        minute = int(m.group(1))
        if 0 <= minute <= 59:
            # keep '分' only if present
            return (minute, f"{minute}" + ("分" if m.group(2) else ""))

    # chinese numerals: 十九, 二十五分
    m2 = re.match(r"^([零一二三四五六七八九十两]{1,3})(分)?", rest)
    if m2:
        minute = _chinese_number_to_int(m2.group(1))
        if minute is not None and 0 <= minute <= 59:
            return (minute, m2.group(1) + ("分" if m2.group(2) else ""))

    return None


def _try_parse_digital_clock_time(text: str) -> dict[str, Any] | None:
    """
    Parse times written with a colon between hour and minute, e.g.:
    - 下午3:20 / 下午3：20 (ASCII ':' or full-width '：' U+FF1A)
    - 15:30 / 15：30 (24-hour without period)

    This path is needed because the main parser anchors on the character '点',
    which does not appear in colon-style expressions.
    """
    t = (text or "").strip()
    if not t:
        return None

    # Optional period + hour + ':' or '：' + minute
    pattern = re.compile(
        r"(?P<period>凌晨|早上|上午|中午|下午|傍晚|晚上|今晚)?\s*"
        r"(?P<hour>\d{1,2})\s*[:：]\s*"
        r"(?P<minute>\d{1,2})"
    )
    for m in pattern.finditer(t):
        period = (m.group("period") or "").strip()
        hour = int(m.group("hour"))
        minute = int(m.group("minute"))
        if not (0 <= minute <= 59):
            continue

        period_norm = _normalize_period(period) if period else ""

        if period_norm:
            if not (0 <= hour <= 23):
                continue
            # e.g. 下午15:20 — hour already 24h-style
            if hour >= 13:
                hour24 = hour
            else:
                hour24 = _convert_to_24h(period_norm, hour)
        else:
            if not (0 <= hour <= 23):
                continue
            hour24 = hour

        hour24 = max(0, min(23, hour24))

        # Display text aligned with 点-style output where possible
        if period_norm:
            pn = period_norm
            if minute:
                parsed_time_text = f"{pn}{hour}点{minute}"
            else:
                parsed_time_text = f"{pn}{hour}点"
        else:
            parsed_time_text = f"{hour24:02d}:{minute:02d}"

        return {
            "has_time": True,
            "parsed_time_text": parsed_time_text,
            "hour_24": hour24,
            "minute": minute,
            "parsed_time_24h": f"{hour24:02d}:{minute:02d}",
        }

    return None


def _find_time_candidate_spans(text: str) -> list[tuple[int, int, str]]:
    """
    Find candidate spans that *may* represent a time expression.

    We intentionally do this in multiple steps instead of a single big regex:
    - First find where '点' occurs (very common anchor).
    - Then look backwards for a possible hour number and optional period word.
    """
    t = (text or "").strip()
    if not t:
        return []

    candidates: list[tuple[int, int, str]] = []
    for i, ch in enumerate(t):
        if ch != "点":
            continue

        # Look back up to 4 chars to find hour token (digits or Chinese numerals)
        left = max(0, i - 4)
        prefix = t[left:i]

        # hour could be like "5" or "07" or "七" or "十一" or "二十"
        m = re.search(r"(\d{1,2}|[零一二三四五六七八九十两]{1,3})$", prefix)
        if not m:
            continue

        hour_token = m.group(1)
        hour_start = left + m.start(1)
        hour_end = left + m.end(1)

        # Optional period word directly before hour
        period = ""
        for w in _PERIOD_WORDS:
            if hour_start - len(w) >= 0 and t[hour_start - len(w) : hour_start] == w:
                period = w
                hour_start = hour_start - len(w)
                break

        # Extend to include minute suffix after 点
        right = min(len(t), i + 1 + 4)  # enough for "二十五分"/"19分"/"一刻"
        span_text = t[hour_start:right]
        candidates.append((hour_start, right, span_text))

    return candidates


def parse_chinese_time_expression(text: str) -> dict[str, Any]:
    """
    Parse a Chinese time expression from free text.

    Returns:
    {
      "has_time": bool,
      "parsed_time_text": str,
      "hour_24": int,
      "minute": int,
      "parsed_time_24h": "HH:MM"
    }

    Supports examples:
    - 下午五点十九
    - 下午5点19
    - 晚上八点半
    - 早上七点一刻
    - 下午三点二十五分
    - 下午3:20 / 下午3：20
    """
    t = (text or "").strip()
    if not t:
        return {
            "has_time": False,
            "parsed_time_text": "",
            "hour_24": -1,
            "minute": -1,
            "parsed_time_24h": "",
        }

    # 0) Colon-style clock (half-width or full-width), no '点' anchor
    digital = _try_parse_digital_clock_time(t)
    if digital is not None:
        return digital

    # 1) Find candidate spans anchored by "点"
    candidates = _find_time_candidate_spans(t)
    if not candidates:
        return {
            "has_time": False,
            "parsed_time_text": "",
            "hour_24": -1,
            "minute": -1,
            "parsed_time_24h": "",
        }

    # 2) Try to parse each candidate, pick the earliest valid one.
    for start, end, span_text in candidates:
        # Extract period + hour + minute suffix by simple string operations.
        # We do NOT assume one big regex is always correct.
        period = ""
        for w in _PERIOD_WORDS:
            if span_text.startswith(w):
                period = w
                break
        period_norm = _normalize_period(period)

        # Remove period from the front
        rest = span_text[len(period) :] if period else span_text
        # Split at first "点"
        if "点" not in rest:
            continue
        hour_part, minute_part = rest.split("点", 1)
        hour = _chinese_number_to_int(hour_part)
        if hour is None or not (0 <= hour <= 23):
            continue

        # Spoken sentences often put punctuation right after "点", e.g.
        # "现在是晚上九点，该吃药了" -> minute_part starts with "，".
        # Without handling this, _parse_minute_suffix returns None and we
        # wrongly report has_time=False.
        minute_part = re.sub(r"^[，。、；：！？\s　]+", "", minute_part)
        minute_info = _parse_minute_suffix(minute_part) if minute_part else (0, "")
        if minute_info is None:
            # No digits / 半 / 一刻 / 三刻 / Chinese minute numerals at the start:
            # treat as whole-hour time (e.g. "九点，该…" or "九点吃药").
            minute_info = (0, "")
        minute, minute_text = minute_info
        if not (0 <= minute <= 59):
            continue

        # If no period word, we treat it as "no period" and keep hour as-is.
        hour24 = _convert_to_24h(period_norm, hour) if period_norm else hour
        hour24 = max(0, min(23, hour24))

        # Build a friendly parsed_time_text (close to what the user said).
        # Keep "点半/点一刻/点三刻/点XX分" when possible.
        if period_norm:
            base = f"{period_norm}{hour}点"
        else:
            base = f"{hour}点"
        parsed_time_text = base + (minute_text if minute_text else "")

        parsed_time_24h = f"{hour24:02d}:{minute:02d}"
        return {
            "has_time": True,
            "parsed_time_text": parsed_time_text,
            "hour_24": hour24,
            "minute": minute,
            "parsed_time_24h": parsed_time_24h,
        }

    # No valid candidate parsed
    return {
        "has_time": False,
        "parsed_time_text": "",
        "hour_24": -1,
        "minute": -1,
        "parsed_time_24h": "",
    }

# Action → base tip (scene-agnostic)
ACTION_TIPS = {
    "药": "，记得喝一杯温水哦",
    "吃药": "，记得喝一杯温水哦",
    "喝水": "，对身体好哦",
    "量血压": "，记得休息一会再量哦",
    "测血糖": "，记得空腹测量哦",
    "运动": "，注意别太累哦",
    "散步": "，慢慢走，注意安全哦",
    "休息": "，好好放松一下哦",
}

# Health condition → extra tips (Chinese)
HEALTH_TIPS = {
    "高血压": "，血压高的朋友记得按时服药、少盐饮食哦",
    "糖尿病": "，糖友记得按时测血糖、注意饮食控制哦",
    "高血糖": "，注意监测血糖，按时用药哦",
    "心脏病": "，心脑血管方面要特别注意，别太劳累哦",
    "骨质疏松": "，记得补钙，活动时注意防滑哦",
}

# Scene-specific tips (use normalized scene names)
SCENE_TIPS = {
    "medicine": "，按时服药对身体很重要哦",
    "diet": "，规律饮食有助于健康哦",
    "travel": "，出门在外注意安全，带好随身物品哦",
    "safety": "，安全第一，多留心哦",
    "health_monitoring": "，记得量血压、测血糖，关注身体指标哦",
    "social": "，多交流心情好哦",
    "entertainment": "，适当娱乐，注意休息哦",
    "routine": "，规律作息有助于身体健康哦",
}


def normalize_scene(scene: str) -> str:
    """
    Normalize incoming scene name to one of the main scenes.

    - Maps legacy names (exercise, sleep, hospital) to new scenes.
    - Returns "general" when the name is empty or unknown.
    """
    if not scene:
        return "general"
    s = scene.strip().lower()
    if not s:
        return "general"
    mapped = LEGACY_SCENE_MAP.get(s, s)
    return mapped if mapped in MAIN_SCENES else "general"


# ---------------------------------------------------------------------------
# Helper: detect_scene
# ---------------------------------------------------------------------------

def detect_scene(user_request: str) -> str:
    """
    Detect the most likely scene from user_request using keyword matching.

    Args:
        user_request: Raw reminder text.

    Returns:
        Scene string (e.g. medicine, diet). Returns "general" if no match.
    """
    if not user_request or not user_request.strip():
        return "general"

    text = user_request.strip()
    scores: dict[str, int] = {}

    for scene, keywords in SCENE_KEYWORDS.items():
        count = sum(1 for kw in keywords if kw in text)
        if count > 0:
            scores[scene] = count

    if not scores:
        return "general"

    raw_scene = max(scores, key=scores.get)
    return normalize_scene(raw_scene)


# ---------------------------------------------------------------------------
# Helper: build_health_tip
# ---------------------------------------------------------------------------

def build_health_tip(
    action: str,
    health_conditions: list[str],
    scene: str,
) -> str:
    """
    Build a health-aware tip based on action, health conditions, and scene.

    For hypertension/diabetes, adds more appropriate reminder text.

    Args:
        action: The reminder action (e.g. 吃高血压药).
        health_conditions: User's health conditions (e.g. 高血压, 糖尿病).
        scene: Current scene.

    Returns:
        A friendly tip string to append to the reminder.
    """
    tip = ""

    # 1. Action-specific tip
    for keyword, suffix in ACTION_TIPS.items():
        if keyword in action:
            tip = suffix
            break

    # 2. Health condition tip (takes priority for medicine/diet)
    for cond in health_conditions or []:
        cond = str(cond).strip()
        if cond in HEALTH_TIPS:
            tip = HEALTH_TIPS[cond]
            break

    # 3. Scene-specific tip if no strong tip yet
    normalized_scene = normalize_scene(scene)
    if not tip and normalized_scene in SCENE_TIPS:
        tip = SCENE_TIPS[normalized_scene]

    return tip


# ---------------------------------------------------------------------------
# Helper: build_personalized_reminder
# ---------------------------------------------------------------------------

def build_personalized_reminder(
    greeting: str,
    time_str: str | None,
    action: str,
    tip: str,
) -> str:
    """
    Assemble the full reminder sentence from components.

    Format: 张爷爷，现在是早上/中午/晚上xx点了，该xxx啦，tip。
    The time_str comes from user_request or reminder_time, not a fixed template.

    Args:
        greeting: Personalized greeting (e.g. 张爷爷).
        time_str: Time string (e.g. 晚上9点) or None.
        action: The action to remind (e.g. 吃安眠药).
        tip: Health/scene tip to append.

    Returns:
        Complete reminder text.
    """
    if time_str:
        main = f"现在是{time_str}了，该{action}啦"
    else:
        main = f"该{action}啦"
    return f"{greeting}，{main}{tip}。"


# ---------------------------------------------------------------------------
# Main: extract action and time from user_request
# ---------------------------------------------------------------------------

def _normalize_time_match(m: re.Match) -> str:
    """Convert e.g. 晚上九点 -> 晚上9点, 九点半 -> 9点半."""
    period, num, half = m.group(1), m.group(2), m.group(3) or ""
    # "今晚8点" we treat the same as "晚上8点" for normalization.
    if period == "今晚":
        period = "晚上"
    if num.isdigit():
        return f"{period}{num}点{half}"
    # Chinese numeral: 九->9, 十二->12, etc.
    n = _CHINESE_NUM.get(num)
    if n is not None:
        return f"{period}{n}点{half}"
    # Try 十X: 十一->11, 十二->12
    if num.startswith("十") and len(num) > 1:
        rest = _CHINESE_NUM.get(num[1:])
        if rest is not None:
            return f"{period}{10 + rest}点{half}"
    return m.group(0)


def _time_match_to_24h(m: re.Match) -> str:
    """
    Convert matched time into normalized 24h format string: "HH:MM".

    Examples:
      - 早上7点  -> 07:00
      - 下午9点  -> 21:00
      - 今晚8点  -> 20:00
      - 晚上9点半 -> 21:30
    """
    period, num, half = m.group(1), m.group(2), m.group(3) or ""
    if period == "今晚":
        period = "晚上"

    # Parse hour number from digits or Chinese numerals.
    if num.isdigit():
        hour = int(num)
    else:
        if num in _CHINESE_NUM:
            hour = _CHINESE_NUM[num]
        elif num.startswith("十") and len(num) > 1:
            # e.g. 十一 -> 11, 十二 -> 12 (already supported in dict, but keep simple fallback)
            rest = num[1:]
            hour = 10 + _CHINESE_NUM.get(rest, 0)
        else:
            hour = _CHINESE_NUM.get(num, -1)

    if hour < 0:
        return ""

    minutes = 30 if half else 0

    # Convert 12-hour clock + period into 24-hour time.
    if period in ("早上", "上午"):
        # 早上12点 -> 00:00 (rare but keep consistent)
        hour24 = 0 if hour == 12 else hour
    elif period == "中午":
        # 中午12点 -> 12:00, 中午1-11点 -> 13:00-23:00
        hour24 = 12 if hour == 12 else hour + 12
    elif period in ("下午", "晚上"):
        # 下午/晚上1-11点 -> 13-23, 12点 -> 12
        hour24 = 12 if hour == 12 else hour + 12
    else:
        hour24 = hour

    hour24 = max(0, min(23, hour24))
    return f"{hour24:02d}:{minutes:02d}"


def _infer_repeat_type_from_text(text: str) -> str:
    """
    Infer repeat_type from user_request with simple rule-based keywords.

    Rules:
    - daily: contains words like 每天 / 每晚 / 每天早上 ...
    - weekly: contains words like 每周 / 周一 / 周三 ...
    - otherwise: once
    """
    t = (text or "").strip()
    if not t:
        return "once"

    # Daily keywords (common elder phrases)
    daily_keywords = ["每天", "天天", "每晚", "每日", "每天早上", "每天晚上", "每天中午", "每天上午", "每天下午"]
    if any(k in t for k in daily_keywords):
        return "daily"

    # Weekly keywords: 每周 / 星期X / 周X
    if "每周" in t or "每星期" in t or "每礼拜" in t:
        return "weekly"
    # Match explicit weekdays (周一/星期一/礼拜一/周日/周天...)
    if re.search(r"(周|星期|礼拜)[一二三四五六日天]", t):
        return "weekly"

    return "once"


def parse_scheduling_info(user_request: str) -> dict[str, Any]:
    """
    Parse scheduling-related structured info from user_request.

    Requirements we follow:
    - has_time is True only when a clear time expression exists in user_request.
    - Convert recognized time into 24h format (HH:MM).
    - If no clear time is found, has_time is False.
    """
    text = (user_request or "").strip()
    if not text:
        return {
            "has_time": False,
            "parsed_time_text": "",
            "parsed_time_24h": "",
            "suggested_repeat_type": "once",
            "can_auto_create_reminder": False,
        }

    suggested_repeat_type = _infer_repeat_type_from_text(text)
    time_info = parse_chinese_time_expression(text)
    if not time_info.get("has_time"):
        return {
            "has_time": False,
            "parsed_time_text": "",
            "parsed_time_24h": "",
            "suggested_repeat_type": suggested_repeat_type,
            "can_auto_create_reminder": False,
        }

    return {
        "has_time": True,
        "parsed_time_text": str(time_info.get("parsed_time_text") or ""),
        "parsed_time_24h": str(time_info.get("parsed_time_24h") or ""),
        "suggested_repeat_type": suggested_repeat_type,
        "can_auto_create_reminder": True,
    }


def get_effective_reminder_time(user_request: str, reminder_time: str) -> str:
    """
    Get the time to use for the reminder: prefer time extracted from user_request
    (e.g. 晚上9点 from 晚上九点睡前吃安眠药), fall back to reminder_time from the request.
    """
    extracted, _ = _extract_time_and_action(user_request)
    return extracted or (reminder_time or "").strip() or ""


def _extract_time_and_action(user_request: str) -> tuple[str | None, str]:
    """Extract time string and action from user_request.
    Supports both 晚上9点 and 晚上九点.
    """
    text = user_request.strip()
    for prefix in ["提醒老人", "提醒", "请提醒"]:
        if text.startswith(prefix):
            text = text[len(prefix) :].strip()
            break

    time_str = None
    # Use the new parser so we can support minutes (e.g. 下午5点19 / 七点一刻).
    time_info = parse_chinese_time_expression(text)
    if time_info.get("has_time"):
        time_str = str(time_info.get("parsed_time_text") or "")
        # Prefer removing the first raw time span from original text (e.g. "下午两点十九分"),
        # because parsed_time_text may be normalized (e.g. "下午2点19分") and not match raw text.
        raw_time_match = re.search(
            r"(凌晨|早上|上午|中午|下午|傍晚|晚上|今晚)?\s*(\d{1,2}|[零一二三四五六七八九十两]{1,3})点(半|一刻|三刻|(\d{1,2}|[零一二三四五六七八九十两]{1,3})分?)?",
            text,
        )
        if not raw_time_match:
            raw_time_match = re.search(
                r"(凌晨|早上|上午|中午|下午|傍晚|晚上|今晚)?\s*\d{1,2}\s*[:：]\s*\d{1,2}",
                text,
            )
        if raw_time_match:
            action = (text[: raw_time_match.start()] + text[raw_time_match.end() :]).strip()
        else:
            idx = text.find(time_str)
            action = text[idx + len(time_str) :].strip() if idx >= 0 else text
    else:
        action = text
    action = re.sub(r"^[，。、；：！？\s　]+", "", action)
    action = re.sub(r"^(现在是|现在|当前是)\s*", "", action)
    action = re.sub(r"^[，。、；：！？\s　]+", "", action)
    action = re.sub(r"[。，！？、]+$", "", action).strip() or text

    return (time_str, action)


# ---------------------------------------------------------------------------
# Main: generate_reminder (simple, backward compatible)
# ---------------------------------------------------------------------------

def generate_reminder(user_request: str) -> str:
    """
    Generate a friendly reminder (simple version, backward compatible).

    Args:
        user_request: Raw reminder idea.

    Returns:
        A friendly reminder sentence.
    """
    if not user_request or not user_request.strip():
        return "您好！请记得照顾好自己，祝您一天愉快。"

    time_str, action = _extract_time_and_action(user_request)
    tip = build_health_tip(action, [], "general")
    return build_personalized_reminder("张爷爷", time_str, action, tip)


# ---------------------------------------------------------------------------
# Main: generate_reminder_extended
# ---------------------------------------------------------------------------

def generate_reminder_extended(
    user_request: str,
    scene: str = "general",
    reminder_time: str = "",
    repeat_type: str = "once",
    user_profile: UserProfileLike = None,
) -> tuple[str, list[str], str]:
    """
    Generate reminder with scene awareness and personalization.

    Args:
        user_request: Raw reminder idea.
        scene: Scene (medicine, diet, exercise, etc.).
        reminder_time: Time string (e.g. 早上7点).
        repeat_type: once, daily, weekly.
        user_profile: Dict with name, age, gender, health_conditions, habits.

    Returns:
        (reminder_text, personalized_tags, suggestion)
    """
    # Handle empty request
    if not user_request or not user_request.strip():
        normalized_scene = normalize_scene(scene)
        return (
            "您好！请记得照顾好自己，祝您一天愉快。",
            [SCENE_LABELS.get(normalized_scene, normalized_scene), "温馨提醒"],
            "可以添加具体提醒内容以获得更贴心的提醒。",
        )

    # 1. Greeting from profile
    greeting = "张爷爷"
    if user_profile and user_profile.get("name"):
        greeting = str(user_profile["name"]).strip()

    # 2. Time: prefer time extracted from user_request (e.g. "晚上九点" from "晚上九点睡前吃安眠药")
    #    over reminder_time from the request (which may be a default like "早上7点").
    extracted_time, _ = _extract_time_and_action(user_request)
    time_str = extracted_time or (reminder_time.strip() or None)

    # 3. Action
    _, action = _extract_time_and_action(user_request)

    # 4. Normalize scene and auto-detect if still general/unknown
    normalized_scene = normalize_scene(scene)
    if normalized_scene == "general":
        normalized_scene = detect_scene(user_request)

    # 5. Health tip (personalized for hypertension, diabetes, etc.)
    health_conditions = user_profile.get("health_conditions", []) if user_profile else []
    tip = build_health_tip(action, health_conditions, normalized_scene)

    # 6. Build reminder text
    reminder_text = build_personalized_reminder(greeting, time_str, action, tip)

    # 7. Personalized tags
    tags: list[str] = []
    tags.append(SCENE_LABELS.get(normalized_scene, normalized_scene))
    tags.append("温馨提醒")
    if user_profile:
        age = user_profile.get("age")
        if age is not None and age >= 60:
            tags.append("老年关怀")
        for h in (health_conditions or [])[:2]:
            if h:
                tags.append(str(h))
        for habit in (user_profile.get("habits") or [])[:1]:
            if habit:
                tags.append(str(habit))

    # 8. Suggestion
    suggestion = ""
    if repeat_type == "daily":
        suggestion = "已设置为每日重复提醒，祝您健康。"
    elif repeat_type == "weekly":
        suggestion = "已设置为每周重复提醒，记得按时执行哦。"
    elif time_str:
        suggestion = "如需每日提醒，可将重复类型设为「每日」。"
    elif normalized_scene == "medicine":
        suggestion = "用药提醒建议设置每日重复，确保按时服药。"

    return (reminder_text, tags, suggestion)
