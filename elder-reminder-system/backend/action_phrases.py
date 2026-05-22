"""
Concrete action phrases for reminder supervision (shared by generate_dataset + dataset_loader).

Avoids generic targets like「完成相关安排」; prefers explicit verbs: 吃药 / 出门 / 测血压 等。
"""

from __future__ import annotations

import re

_REQUEST_PREFIXES = (
    "麻烦提醒老人",
    "记得让老人",
    "提醒长辈",
    "提醒老人",
    "请提醒",
    "提醒",
)

# Minimum length when using stripped request text (no regex hit).
MIN_ACTION_DESC_CHARS = 8

_GENERIC_SUBSTRINGS = (
    "完成相关安排",
    "完成对应事项",
    "按说明完成对应事项",
    "按约定完成相关安排",
    "完成本次提醒事项",
    "按本次提醒完成安排",
)


def strip_reminder_prefix(user_request: str) -> str:
    text = user_request.strip()
    for prefix in _REQUEST_PREFIXES:
        if text.startswith(prefix):
            text = text[len(prefix) :].strip()
            break
    return text


def is_generic_action_phrase(s: str) -> bool:
    t = s.strip().replace(" ", "")
    if not t:
        return True
    if any(g in t for g in _GENERIC_SUBSTRINGS):
        return True
    if t in {
        "按时照顾好自己",
        "照顾好自己",
        "注意身体",
        "请按时注意身体",
        "按时注意身体",
        "请按时注意",
        "按时注意",
    }:
        return True
    return False


def scene_default_action(scene: str) -> str:
    """Short, concrete fallback per scene."""
    return {
        "medicine": "吃药",
        "diet": "吃饭喝水",
        "travel": "出门",
        "safety": "注意安全",
        "health_monitoring": "测血压",
        "social": "参加活动",
        "entertainment": "娱乐休息",
        "routine": "散步休息",
    }.get(scene, "吃药")


def extract_concrete_action(user_request: str) -> str | None:
    """
    Pull an explicit action span from the user request (after stripping 提醒老人… prefix).
    Returns None if nothing matches.
    """
    u = strip_reminder_prefix(user_request).strip()
    if not u:
        return None

    patterns: list[tuple[re.Pattern[str], str | None]] = [
        (re.compile(r"吃[^，。；;!]{0,14}药"), None),
        (re.compile(r"(?:服用|服|服上|服一粒)[^，。]{0,12}药"), None),
        (re.compile(r"打胰岛素"), None),
        (re.compile(r"雾化[^，。]{0,8}"), None),
        (re.compile(r"(?:测|量)血糖"), "测血糖"),
        (re.compile(r"(?:测|量)血压"), "测血压"),
        (re.compile(r"量一次血压"), "测血压"),
        (re.compile(r"量一次血糖"), "测血糖"),
        (re.compile(r"血氧[^，。]{0,6}"), None),
        (re.compile(r"称[^，。]{0,6}体重"), None),
        (re.compile(r"测体温"), None),
        (re.compile(r"出门[^，。]{0,22}"), None),
        (re.compile(r"去[^，。]{0,16}(?:医院|社区|超市|银行|体检|药店|理发店|菜市场|公园|活动中心)"), None),
        (re.compile(r"(?:慢走|快走|遛弯|散步|做操|打太极|八段锦|广场舞|晨练|广播操|练剑|活动筋骨|伸展运动)"), None),
        (re.compile(r"(?:午休|午睡|睡觉|入睡|小憩|休息)"), None),
        (re.compile(r"喝[^，。]{0,8}(?:水|牛奶|粥|茶|豆浆|蜂蜜水|酸奶|温牛奶)"), None),
        (re.compile(r"吃[^，。]{0,12}(?:早餐|午餐|晚饭|晚餐|午饭|水果|点心|坚果|蔬菜)"), None),
        (re.compile(r"(?:带|关|检查)[^，。]{0,10}(?:钥匙|煤气|门窗|水电|电器|医保卡|身份证|手机)"), None),
        (re.compile(r"看[^，。]{0,8}(?:新闻|戏曲|电视剧|报纸|综艺|天气预报|养生节目)"), None),
        (re.compile(r"(?:下棋|听广播|听评书|听音乐|画画|练书法|遛鸟|做手工)"), None),
        (re.compile(r"别空腹[^，。]{0,8}"), None),
        (re.compile(r"(?:少油少盐|细嚼慢咽|别立刻躺下)"), None),
    ]

    for rx, fixed in patterns:
        m = rx.search(u)
        if not m:
            continue
        s = fixed if fixed is not None else m.group(0).strip()
        s = s.strip()
        if len(s) > 26:
            s = s[:26]
        if s and not is_generic_action_phrase(s):
            return s
    return None


def resolve_action_for_reference(user_request: str, reminder_time: str, scene: str) -> str:
    """
    Final action string for reference_text / supervision: always concrete, never「完成相关安排」类。
    """
    def _normalize(scene_name: str, action: str) -> str:
        sc = (scene_name or "").strip()
        ac = (action or "").strip()
        if not ac:
            return ac
        # Convert noun-ish social/travel phrases into natural verb phrases.
        if sc == "social":
            if any(k in ac for k in ("活动", "讲座", "读书会", "聚会", "广场舞", "兴趣班", "茶话会", "义诊")) and not ac.startswith(("参加", "去参加")):
                return f"参加{ac}"
        if sc == "travel":
            if any(k in ac for k in ("医院", "银行", "超市", "公园", "活动中心", "体检", "药店", "理发店", "菜市场")) and not ac.startswith(("出门", "去")):
                return f"去{ac}"
        return ac

    ext = extract_concrete_action(user_request)
    if ext:
        return _normalize(scene, ext)

    text = strip_reminder_prefix(user_request)
    rt = (reminder_time or "").strip()
    if rt and text.startswith(rt):
        text = text[len(rt) :].lstrip("，,、 ")
    compact = text.strip()
    full = strip_reminder_prefix(user_request).strip()

    for cand in (compact, full):
        if len(cand) >= MIN_ACTION_DESC_CHARS and not is_generic_action_phrase(cand):
            return _normalize(scene, cand)

    ac = compact if len(compact) >= len(full) else full
    if ac and not is_generic_action_phrase(ac) and len(ac.strip()) >= 4:
        return _normalize(scene, ac.strip())

    return _normalize(scene, scene_default_action(scene))
