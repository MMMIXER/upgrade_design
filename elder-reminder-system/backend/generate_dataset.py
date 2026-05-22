"""
Generate elderly reminder dataset (default ~1750 samples, configurable 1500–2000+).

Each sample:
- id
- scene
- user_request
- user_profile (name, age, gender, health_conditions, habits)
- reminder_time
- repeat_type
- reminder_text (from generator)
- reference_text (full reminder: 称呼 + 时间 + 事项，避免过短标签)

Scenes follow 8 main types:
medicine, diet, travel, safety, health_monitoring, social, entertainment, routine.

Saves to dataset.json.
"""

import argparse
import json
import random
import re
from pathlib import Path

from action_phrases import resolve_action_for_reference
from reminder_generator import generate_reminder_extended, normalize_scene

# ---------------------------------------------------------------------------
# Scenes (8 main scenes aligned with proposal)
# ---------------------------------------------------------------------------

SCENES = [
    "medicine",
    "diet",
    "travel",
    "safety",
    "health_monitoring",
    "social",
    "entertainment",
    "routine",
]

# ---------------------------------------------------------------------------
# User request templates per scene (simple, varied)
# ---------------------------------------------------------------------------

SCENE_TEMPLATES = {
    "medicine": [
        "提醒老人早上7点吃高血压药",
        "提醒老人早上8点吃降压药",
        "提醒老人饭后吃维生素",
        "提醒老人中午12点吃降糖药",
        "提醒老人晚上8点吃感冒药",
        "提醒老人早上6点吃胃药",
        "提醒老人下午3点吃钙片",
        "提醒老人晚上睡前吃安眠药",
        "提醒老人早上7点半吃心脑血管药",
        "提醒老人饭后半小时吃消化药",
        "提醒老人早上9点吃骨质疏松药",
        "提醒老人中午饭后吃护肝片",
        "提醒老人晚上7点吃降脂药",
        "提醒老人早上8点半吃糖尿病药",
        "提醒老人下午4点吃消炎药",
        "麻烦提醒老人晚饭后服用阿司匹林",
        "提醒老人上午10点按时吃降压药",
        "记得让老人睡前服一粒助眠药",
        "提醒老人外出前带好急救硝酸甘油",
        "提醒老人午餐后吃肠胃调理药",
        "提醒老人隔日上午9点打胰岛素",
        "提醒老人雾化治疗安排在下午4点",
    ],
    "diet": [
        "提醒老人早上7点吃早餐",
        "提醒老人中午12点吃午餐",
        "提醒老人下午3点喝水",
        "提醒老人晚上6点吃晚饭",
        "提醒老人早上8点喝牛奶",
        "提醒老人睡前喝温牛奶",
        "提醒老人上午10点吃水果",
        "提醒老人下午2点喝酸奶",
        "提醒老人早上7点半喝粥",
        "提醒老人中午11点半吃午饭",
        "提醒老人下午4点吃点心",
        "提醒老人晚上8点前吃完晚饭",
        "提醒老人早上6点喝温水",
        "提醒老人下午3点半喝茶",
        "提醒老人晚上9点喝蜂蜜水",
        "提醒老人早餐搭配一份蔬菜",
        "提醒老人午饭少油少盐",
        "提醒老人加餐吃一小把坚果",
        "提醒老人晚饭后别立刻躺下",
        "提醒老人上午喝点豆浆补钙",
        "提醒老人别空腹喝浓茶",
    ],
    # travel: 出行相关，如出门办事、就医出行等
    "travel": [
        "提醒老人明天上午9点出门去医院复诊",
        "提醒老人下午3点出门去社区活动中心",
        "提醒老人周六早上8点出门去公园散步",
        "提醒老人明天上午10点出门去超市买菜",
        "提醒老人下午2点出门去银行办事",
        "提醒老人早上9点出门去老年大学上课",
        "提醒老人周三上午9点出门去体检中心体检",
        "提醒老人周五下午3点出门去理发店理发",
        "提醒老人明天上午8点出门去药店拿药",
        "提醒老人下午4点出门去小区活动室打牌",
        "提醒老人周日上午9点出门去社区听讲座",
        "提醒老人明天中午11点出门去菜市场买菜",
        "提醒老人晚上7点出门去广场散步",
        "提醒老人下午5点出门去附近超市逛逛",
        "提醒老人明天上午9点出门去银行取养老金",
        "提醒老人周一下午去社区医院拿化验单",
        "提醒老人傍晚去快递点取包裹",
        "提醒老人上午去菜市场买新鲜蔬果",
        "提醒老人预约了出租车去医院复查",
    ],
    "safety": [
        "提醒老人出门记得带钥匙",
        "提醒老人出门关煤气",
        "提醒老人睡前检查门窗",
        "提醒老人下雨天注意防滑",
        "提醒老人出门记得带手机",
        "提醒老人出门关好水电",
        "提醒老人睡前关好煤气",
        "提醒老人出门带好身份证",
        "提醒老人天冷注意保暖",
        "提醒老人出门带好药",
        "提醒老人睡前锁好门",
        "提醒老人出门注意安全",
        "提醒老人洗澡注意防滑",
        "提醒老人出门带好医保卡",
        "提醒老人睡前检查电器",
        "提醒老人洗澡时开好排气扇",
        "提醒老人电热毯睡前拔掉插头",
        "提醒老人阳台收好花盆防坠落",
        "提醒老人雪天出门穿防滑鞋",
    ],
    # health_monitoring: 量血压、测血糖等健康监测
    "health_monitoring": [
        "提醒老人早上7点量血压",
        "提醒老人早上8点测血糖",
        "提醒老人每天早上起床后量血压",
        "提醒老人晚饭前测一次血糖",
        "提醒老人早上7点半量一次血压并记录",
        "提醒老人每周一早上8点做血压记录",
        "提醒老人每天晚饭后散步前量血压",
        "提醒老人早上空腹测血糖",
        "提醒老人中午饭前测一次血糖",
        "提醒老人晚上睡前量血压",
        "提醒老人早上8点量血压并拍照发给家人",
        "提醒老人下午3点测血糖并记录在本子上",
        "提醒老人周末早上9点做一次血压血糖自测",
        "提醒老人早上起床先量血压再吃药",
        "提醒老人每晚睡前量血压，观察最近变化",
        "提醒老人用家用血氧仪测一次血氧",
        "提醒老人称一下体重并记下来",
        "提醒老人测体温看是否发烧",
        "提醒老人把心率手环数据同步给家人",
    ],
    "social": [
        "提醒老人周六上午10点去公园",
        "提醒老人下午3点和老朋友聚会",
        "提醒老人明天上午9点参加社区活动",
        "提醒老人周末上午参加老年大学",
        "提醒老人周五下午2点合唱团排练",
        "提醒老人周六上午9点书法班",
        "提醒老人周日下午3点棋牌活动",
        "提醒老人明天上午10点老同学聚会",
        "提醒老人周三下午2点社区讲座",
        "提醒老人周六上午8点晨练队",
        "提醒老人周日下午4点广场舞",
        "提醒老人明天下午3点邻里茶话会",
        "提醒老人周五上午9点兴趣班",
        "提醒老人周六下午2点读书会",
        "提醒老人周日上午10点老年活动中心",
        "提醒老人周三上午去志愿者服务站",
        "提醒老人周五傍晚和子女视频通话",
        "提醒老人参加社区义诊活动",
        "提醒老人周日家庭聚餐别迟到",
    ],
    "entertainment": [
        "提醒老人下午3点看戏曲",
        "提醒老人晚上8点看新闻",
        "提醒老人下午4点听广播",
        "提醒老人下午2点下棋",
        "提醒老人晚上7点看电视剧",
        "提醒老人上午10点听评书",
        "提醒老人下午5点看养生节目",
        "提醒老人晚上8点半看天气预报",
        "提醒老人下午3点半听音乐",
        "提醒老人晚上6点看新闻联播",
        "提醒老人上午9点练书法",
        "提醒老人下午4点半看报纸",
        "提醒老人晚上7点半看综艺",
        "提醒老人下午2点半画画",
        "提醒老人晚上9点听戏曲",
        "提醒老人上午去公园遛鸟",
        "提醒老人下午做手工编织",
        "提醒老人晚饭后听一段相声",
        "提醒老人周末看一场老电影",
    ],
    # routine: 作息 / 运动类日常安排（由原 exercise + sleep 合并而来）
    "routine": [
        "提醒老人早上8点散步",
        "提醒老人下午4点运动",
        "提醒老人下午3点做操",
        "提醒老人上午9点打太极",
        "提醒老人早上7点晨练",
        "提醒老人下午5点慢走",
        "提醒老人上午10点活动筋骨",
        "提醒老人下午2点做伸展运动",
        "提醒老人早上6点半快走",
        "提醒老人下午3点半练八段锦",
        "提醒老人上午8点半广场舞",
        "提醒老人下午4点半散步",
        "提醒老人早上7点半做广播操",
        "提醒老人下午5点半遛弯",
        "提醒老人上午9点半练剑",
        "提醒老人晚上10点睡觉",
        "提醒老人中午12点午休",
        "提醒老人下午2点午睡",
        "提醒老人晚上9点准备睡觉",
        "提醒老人晚上9点半上床",
        "提醒老人中午1点休息",
        "提醒老人晚上10点半关灯睡觉",
        "提醒老人中午11点半午睡",
        "提醒老人晚上8点半放松休息",
        "提醒老人下午2点半小憩",
        "提醒老人晚上9点前休息",
        "提醒老人中午12点半午休",
        "提醒老人晚上10点前入睡",
        "提醒老人下午1点半休息",
        "提醒老人傍晚做眼保健操",
        "提醒老人晚饭后散步半小时",
        "提醒老人上午做手指操",
        "提醒老人午休别超过一小时",
    ],
}

# ---------------------------------------------------------------------------
# Realistic elderly profiles
# ---------------------------------------------------------------------------

ELDER_NAMES = [
    "张爷爷", "李奶奶", "王大爷", "刘阿姨", "陈爷爷", "杨奶奶", "赵大爷", "黄阿姨",
    "周爷爷", "吴奶奶", "徐大爷", "孙阿姨", "马爷爷", "朱奶奶", "胡大爷", "郭阿姨",
    "林爷爷", "何奶奶", "高大爷", "罗阿姨", "郑爷爷", "梁奶奶", "谢大爷", "宋阿姨",
]

HEALTH_CONDITIONS_POOL = [
    [],
    ["高血压"],
    ["糖尿病"],
    ["高血压", "糖尿病"],
    ["骨质疏松"],
    ["高血压", "骨质疏松"],
    ["心脏病"],
    ["高血糖"],
    ["高血压", "高血糖"],
]

HABITS_POOL = [
    [],
    ["早起"],
    ["午睡"],
    ["早起", "午睡"],
    ["晨练"],
    ["喝茶"],
    ["早起", "晨练"],
    ["午睡", "散步"],
]

# Time strings for reminder_time (period + hour)
TIME_PERIODS = ["早上", "上午", "中午", "下午", "晚上"]
TIME_HOURS = {
    "早上": [6, 7, 8, 9],
    "上午": [9, 10, 11],
    "中午": [11, 12],
    "下午": [2, 3, 4, 5],
    "晚上": [6, 7, 8, 9, 10],
}

REPEAT_TYPES = ["once", "daily", "weekly"]

# Default size sits in the 1500–2000 band requested for diversity experiments.
DEFAULT_NUM_SAMPLES = 1750


_RE_TIME_IN_TEXT = re.compile(r"(早上|上午|中午|下午|晚上)\s*[0-9一二三四五六七八九十]+\s*点(?:半)?")


def _align_user_request_time(user_request: str, reminder_time: str) -> str:
    """
    Align any explicit clock mention in user_request to reminder_time.
    This removes conflicting time supervision between "时间" line and "内容" line.
    """
    rt = (reminder_time or "").strip()
    if not rt:
        return user_request
    text = str(user_request or "").strip()
    if not text:
        return text
    if _RE_TIME_IN_TEXT.search(text):
        return _RE_TIME_IN_TEXT.sub(rt, text, count=1)
    return text


def _random_profile() -> dict:
    """Build one random elderly user_profile."""
    name = random.choice(ELDER_NAMES)
    age = random.randint(60, 85)
    gender = "男" if "爷爷" in name or "大爷" in name else "女"
    health_conditions = random.choice(HEALTH_CONDITIONS_POOL)
    habits = random.choice(HABITS_POOL)
    return {
        "name": name,
        "age": age,
        "gender": gender,
        "health_conditions": health_conditions,
        "habits": habits,
    }


def _random_reminder_time() -> str:
    """e.g. 早上7点, 下午3点半."""
    period = random.choice(TIME_PERIODS)
    hour = random.choice(TIME_HOURS[period])
    half = "半" if random.random() < 0.3 else ""
    return f"{period}{hour}点{half}"


# 第二句收束：避免「并按提醒完成相关安排」类泛化套话，用语义自然的短句。
_NATURAL_ENDINGS = (
    "注意安全。",
    "记得按时完成。",
    "对身体更有帮助。",
)


def _optional_scene_tail(display_scene: str, *, main_len: int) -> str:
    """Second sentence only when the main line is already long (keeps focus on full first sentence)."""
    if main_len < 28 or random.random() > 0.28:
        return ""
    tails = {
        "health_monitoring": ["有空把数值记一下。", "测完不妨歇一会儿。"],
        "travel": ["出门慢点走。", "路上注意安全。"],
        "safety": ["多留意身边环境。", "细心一点更安心。"],
        "routine": ["作息稳一点对身体好。", "别熬太晚。"],
        "medicine": ["别漏服就好。", "按医嘱最稳妥。"],
        "diet": ["适量最要紧。", "细嚼慢咽更好。"],
        "social": ["玩得开心。", "别太累着自己。"],
        "entertainment": ["适度最舒服。", "注意休息眼睛。"],
    }
    scene_opts = [x for x in tails.get(display_scene, []) if x]
    opts = list(_NATURAL_ENDINGS) + scene_opts
    return random.choice(opts)


def _build_reference_text(
    user_request: str,
    user_profile: dict,
    scene: str,
    reminder_time: str,
) -> str:
    """
    Full reminder: every line still has 称呼 + 时间 + 事项，但句式从较大候选池中随机抽取，
    避免单一模板；包含「现在是…该…了」「提醒您…记得」「…到了，别忘了」等多种说法。
    """
    name = str(user_profile.get("name") or "这位长辈")
    display_scene = normalize_scene(scene)
    time_part = (reminder_time or "").strip() or "稍后"
    ac = resolve_action_for_reference(user_request, reminder_time, display_scene)

    def t_join(main: str, extra: str) -> str:
        s = main.strip()
        if not s.endswith(("。", "！", "？", "～")):
            s += "。"
        if extra:
            s += extra
        return s

    # Prefer robust templates with explicit subject/time/action to reduce malformed outputs.
    main_candidates = [
        f"{name}，现在是{time_part}，请记得{ac}",
        f"{name}，提醒您{time_part}记得{ac}",
        f"{time_part}到了，{name}，别忘了{ac}",
        f"{name}，{time_part}了，请记得{ac}",
        f"{name}，现在是{time_part}，请记得{ac}",
        f"{name}，{time_part}了，别忘了{ac}",
        f"{time_part}啦，{name}，请记得{ac}",
        f"{name}，到{time_part}了，麻烦您{ac}",
        f"{name}，{time_part}左右，请记得{ac}",
        f"{name}，提醒您一声：{time_part}请{ac}",
        f"{name}，已经{time_part}了，请记得{ac}",
        f"{name}，快到{time_part}了，别忘了{ac}",
        f"{time_part}前后，{name}，请记得{ac}",
        f"{name}，{time_part}这个点，记得{ac}",
        f"{name}，趁{time_part}，请记得{ac}",
    ]
    main = random.choice(main_candidates)

    tail_extra = _optional_scene_tail(display_scene, main_len=len(main))
    out = t_join(main, tail_extra)

    if random.random() < 0.06 and out.endswith("。"):
        out = out[:-1] + "～"

    # 保证参考句字面包含 canonical 时间串，便于训练「输出时间必须与输入完全一致」
    if time_part and time_part not in out:
        main = f"{name}，现在是{time_part}，请记得{ac}"
        out = t_join(main, tail_extra)

    # 保证称呼出现，避免无主语句（与训练侧「称呼锁定」一致）
    if name and name not in out:
        main = f"{name}，现在是{time_part}，请记得{ac}"
        out = t_join(main, tail_extra)

    return out


def generate_dataset(n: int | None = None) -> list[dict]:
    """
    Generate n samples (default DEFAULT_NUM_SAMPLES), one per scene round-robin.

    Each sample has: id, scene, user_request, user_profile,
    reminder_time, repeat_type, reminder_text, reference_text.
    """
    if n is None:
        n = DEFAULT_NUM_SAMPLES
    samples: list[dict] = []
    sample_id = 0
    scene_index = 0
    scenes = SCENES

    while len(samples) < n:
        scene = scenes[scene_index % len(scenes)]
        scene_index += 1

        templates = SCENE_TEMPLATES[scene]
        raw_user_request = random.choice(templates)
        user_profile = _random_profile()
        reminder_time = _random_reminder_time()
        user_request = _align_user_request_time(raw_user_request, reminder_time)
        repeat_type = random.choice(REPEAT_TYPES)

        reminder_text, _, _ = generate_reminder_extended(
            user_request=user_request,
            scene=scene,
            reminder_time=reminder_time,
            repeat_type=repeat_type,
            user_profile=user_profile,
        )

        reference_text = _build_reference_text(
            user_request=user_request,
            user_profile=user_profile,
            scene=scene,
            reminder_time=reminder_time,
        )

        sample_id += 1
        samples.append(
            {
                "id": f"sample_{sample_id:04d}",
                "scene": scene,
                "user_request": user_request,
                "user_profile": user_profile,
                "reminder_time": reminder_time,
                "repeat_type": repeat_type,
                "reminder_text": reminder_text,
                "reference_text": reference_text,
            }
        )

    return samples


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate elderly reminder dataset (JSON) for training / evaluation."
    )
    parser.add_argument(
        "--num_samples",
        type=int,
        default=DEFAULT_NUM_SAMPLES,
        help=f"How many samples to generate (default: {DEFAULT_NUM_SAMPLES}, within 1500–2000 recommended).",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="",
        help="Output JSON path (default: backend/dataset.json next to this script).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="RNG seed for reproducible datasets (default: 42).",
    )
    args = parser.parse_args()

    if args.num_samples < 1:
        raise SystemExit("--num_samples must be >= 1")

    random.seed(args.seed)
    samples = generate_dataset(args.num_samples)
    out_path = Path(args.output) if args.output else Path(__file__).parent / "dataset.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(samples, f, ensure_ascii=False, indent=2)
    print(f"Generated {len(samples)} samples (seed={args.seed}) -> {out_path.resolve()}")

    from collections import Counter

    print("Scene distribution:", dict(Counter(s["scene"] for s in samples)))


if __name__ == "__main__":
    main()
