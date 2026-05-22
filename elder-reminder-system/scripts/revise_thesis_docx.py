from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from docx.text.paragraph import Paragraph
from PIL import Image, ImageDraw, ImageFont


SOURCE_DOCX = Path(os.environ["SOURCE_DOCX"])
OUTPUT_DOCX = Path(os.environ["OUTPUT_DOCX"])
ASSET_DIR = Path(__file__).resolve().parents[1] / "docx_revision_assets"

PAGE_WIDTH = Cm(21)
PAGE_HEIGHT = Cm(29.7)
MARGIN_TOP = Cm(2.0)
MARGIN_BOTTOM = Cm(2.0)
MARGIN_LEFT = Cm(3.0)
MARGIN_RIGHT = Cm(2.5)
BODY_FONT_SIZE = Pt(10.5)


CHAPTER_2_BLOCKS = [
    (
        "body",
        "本章仅保留与系统设计和实现直接相关的技术内容，围绕移动端开发、后端接口、生成式提醒、语音交互与效果评价进行说明。相关技术的作用不是孤立展示概念，而是支撑后续需求分析、架构设计、核心流程实现与系统测试；每项技术均对应第 4 章的模块划分或第 5 章的实现环节，避免形成与论文主体脱节的背景介绍。",
    ),
    ("h2", "软件开发相关技术"),
    (
        "body",
        "前端采用 React Native 与 Expo 作为移动端开发基础。React Native 使用 JavaScript/TypeScript 与 React 组件模型构建原生界面，适合在 Android 与 iOS 之间复用交互逻辑；Expo 在此基础上封装录音、音频播放、通知、路由等常用原生能力，可减少原生工程配置工作量[11][12]。本系统面向独居老人和家属两类用户，前端需要同时支持长者端的大字号、少步骤操作，以及家属端的表单化管理流程，因此选择该技术组合可以在保证移动端体验的同时降低双端维护成本。",
    ),
    (
        "body",
        "后端采用前后端分离与 RESTful API 组织业务接口。REST 架构强调以资源为中心组织网络接口，通过统一 HTTP 方法完成数据读取、创建、修改和删除，有利于移动端、调试工具和后续扩展端复用同一套服务能力[13]。本系统将提醒记录、语音识别、文本生成、语音合成、静态音频资源等能力封装为接口，由前端通过 JSON 数据与 URL 资源完成交互，保证交互链路清晰、接口职责稳定。",
    ),
    (
        "body",
        "后端框架选用 FastAPI。FastAPI 基于 Python 生态，支持类型标注、请求参数校验和自动生成接口文档，适合将模型推理、规则解析、音频处理等 Python 侧能力封装为可测试的 Web 服务[14]。在本系统中，FastAPI 主要承担 API 网关、业务编排、生成调度、时间解析和音频资源发布等职责；CORS 配置用于解决移动端调试与前后端分离部署中的跨域访问问题，正式部署时应通过来源白名单限制访问范围。",
    ),
    ("h2", "语音生成相关技术"),
    (
        "body",
        "生成式提醒的核心任务，是把用户口语化输入转化为清晰、自然且信息完整的提醒文本。传统 Seq2Seq 模型通过编码器和解码器完成输入序列到输出序列的映射，注意力机制与 Transformer 进一步提升了长距离依赖建模能力[5][6][7]。T5 将多类自然语言处理任务统一为文本到文本形式，适合将提醒改写、模板扩展和个性化表达统一到同一生成框架中[8]。本系统并不追求开放式长文本生成，而是将生成模型限定在提醒场景中使用。",
    ),
    (
        "body",
        "为避免生成结果遗漏时间、称呼、动作等关键信息，系统采用可控文本生成思路：先从输入中抽取提醒槽位，再把槽位写入约束提示，生成后进行硬约束校验与模板回退[9]。受控解码方法可以在生成阶段引入词汇或结构约束，降低模型输出偏离业务事实的风险[10]。因此，第 4 章将生成链路设计为“时间解析、槽位约束、模型/规则级联、约束校验、语音合成”的闭环，而不是单纯调用模型返回一句文本。",
    ),
    (
        "body",
        "语音交互由 ASR 与 TTS 共同支撑。ASR 将老人或家属的语音输入转为文本，是一键创建提醒的入口；可选的云端语音识别服务能够支持录音文件识别、多格式音频和 REST/SDK 调用[19]。TTS 将生成后的提醒文本转为可播放音频，本系统原型阶段使用 edge-tts 生成语音文件，并通过静态资源 URL 供移动端播放[20]。语音能力在系统中不单独存在，而是与文本生成、提醒保存和播放反馈共同组成完整业务流程。",
    ),
    (
        "body",
        "汉语口语时间解析是提醒类系统区别于普通文本生成应用的关键环节。老人输入的时间表达往往带有生活化特征，例如“明天早上”“饭后半小时”“每周三下午”等，如果只生成自然语言文本而不解析可调度时间，系统无法完成自动建单和后续提醒触发。因此，本系统将口语时间解析设计为生成前置步骤，先输出标准时间、口头播报时间和重复规则，再交由生成模块组织提醒话术，避免生成文本与实际调度时间不一致。",
    ),
    (
        "body",
        "生成效果评价采用自动指标与人工核验结合的方式。BLEU 通过 n-gram 重叠衡量生成文本与参考文本的字面一致性[15]，chrF 与 chrF++ 更适合从字符粒度补充评价中文短文本[16][17]；语义相似度指标可弥补字面指标无法识别同义表达的问题[18]。在提醒场景中，自动指标只能反映文本相似度，最终还需要重点检查时间、药品、事项、重复规则等关键信息是否准确。",
    ),
]


REFERENCES = [
    "民政部, 全国老龄工作委员会办公室. 2023年度国家老龄事业发展公报[EB/OL]. (2024-10-12)[2026-05-18]. https://www.gov.cn/lianbo/bumen/202410/content_6979487.htm.",
    "马宏茹. 基于Android平台的助老为老智能语音提醒系统的设计[J]. 大连科技学院学报, 2015.",
    "祝莹, 甄皓然. 基于主动交互的适老家居语音交互设计: 以智能音箱为例[J]. 创意与设计, 2024.",
    "钟聖伦, 李忆萱. 以资料为中心的中文医疗语音辨识技术开发[C]//全国计算语言学与语音处理学术会议, 2021.",
    "Sutskever I, Vinyals O, Le Q V. Sequence to Sequence Learning with Neural Networks[C]//Advances in Neural Information Processing Systems, 2014: 3104-3112.",
    "Bahdanau D, Cho K, Bengio Y. Neural Machine Translation by Jointly Learning to Align and Translate[C]//International Conference on Learning Representations, 2015.",
    "Vaswani A, Shazeer N, Parmar N, et al. Attention Is All You Need[C]//Advances in Neural Information Processing Systems, 2017.",
    "Raffel C, Shazeer N, Roberts A, et al. Exploring the Limits of Transfer Learning with a Unified Text-to-Text Transformer[J]. Journal of Machine Learning Research, 2020, 21(140): 1-67.",
    "王舰, 孙宇清. 可控文本生成技术研究综述[J]. 中文信息学报, 2024, 38(5): 1-18.",
    "Hokamp C, Liu Q. Lexically Constrained Decoding for Sequence Generation Using Grid Beam Search[C]//Proceedings of the 55th Annual Meeting of the Association for Computational Linguistics, 2017: 1535-1546.",
    "Meta Platforms, Inc. React Native Documentation[EB/OL]. [2026-05-18]. https://reactnative.dev/.",
    "Expo. Develop an app with Expo[EB/OL]. [2026-05-18]. https://docs.expo.dev/workflow/overview/.",
    "Fielding R T. Architectural Styles and the Design of Network-based Software Architectures[D]. Irvine: University of California, 2000.",
    "FastAPI. FastAPI Documentation[EB/OL]. [2026-05-18]. https://fastapi.tiangolo.com/.",
    "Papineni K, Roukos S, Ward T, Zhu W J. BLEU: A Method for Automatic Evaluation of Machine Translation[C]//Proceedings of the 40th Annual Meeting of the Association for Computational Linguistics, 2002: 311-318.",
    "Popović M. chrF: character n-gram F-score for automatic MT evaluation[C]//Proceedings of the Tenth Workshop on Statistical Machine Translation, 2015: 392-395.",
    "Popović M. chrF++: words helping character n-grams[C]//Proceedings of the Second Conference on Machine Translation, 2017: 612-618.",
    "齐士博, 金日泽. 基于增强型动量对比学习的句向量相似度表征方法[J]. 中文信息学报, 2025, 39(2): 56-65.",
    "阿里云. 录音文件识别-Fun-ASR/Paraformer/SenseVoice[EB/OL]. [2026-05-18]. https://help.aliyun.com/zh/model-studio/recording-file-recognition.",
    "rany2. edge-tts[EB/OL]. [2026-05-18]. https://github.com/rany2/edge-tts.",
]


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = [
        r"C:\Windows\Fonts\simhei.ttf" if bold else r"C:\Windows\Fonts\simsun.ttc",
        r"C:\Windows\Fonts\msyhbd.ttc" if bold else r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\arial.ttf",
    ]
    for candidate in candidates:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size=size)
    return ImageFont.load_default()


def text_size(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont) -> tuple[int, int]:
    box = draw.textbbox((0, 0), text, font=font)
    return box[2] - box[0], box[3] - box[1]


def wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_width: int) -> list[str]:
    lines: list[str] = []
    current = ""
    for char in text:
        if char == "\n":
            if current:
                lines.append(current)
            current = ""
            continue
        trial = current + char
        if text_size(draw, trial, font)[0] <= max_width or not current:
            current = trial
        else:
            lines.append(current)
            current = char
    if current:
        lines.append(current)
    return lines


def draw_centered_text(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    lines: list[str],
    font: ImageFont.ImageFont,
    fill: str = "#1f2937",
    line_gap: int = 10,
) -> None:
    widths_heights = [text_size(draw, line, font) for line in lines]
    total_h = sum(h for _, h in widths_heights) + line_gap * max(0, len(lines) - 1)
    y = box[1] + ((box[3] - box[1]) - total_h) / 2
    for line, (w, h) in zip(lines, widths_heights):
        x = box[0] + ((box[2] - box[0]) - w) / 2
        draw.text((x, y), line, font=font, fill=fill)
        y += h + line_gap


def draw_box(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int, int, int],
    title: str,
    body: str | None,
    fill: str,
    outline: str,
    title_font: ImageFont.ImageFont,
    body_font: ImageFont.ImageFont,
    radius: int = 18,
) -> None:
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=3)
    x1, y1, x2, y2 = xy
    if body:
        draw_centered_text(draw, (x1 + 18, y1 + 18, x2 - 18, y1 + 62), [title], title_font)
        lines = wrap_text(draw, body, body_font, x2 - x1 - 50)
        draw_centered_text(draw, (x1 + 22, y1 + 72, x2 - 22, y2 - 20), lines, body_font, fill="#374151", line_gap=8)
    else:
        lines = wrap_text(draw, title, title_font, x2 - x1 - 50)
        draw_centered_text(draw, (x1 + 22, y1 + 22, x2 - 22, y2 - 22), lines, title_font)


def arrow(draw: ImageDraw.ImageDraw, start: tuple[int, int], end: tuple[int, int], fill: str = "#475569") -> None:
    draw.line([start, end], fill=fill, width=5)
    sx, sy = start
    ex, ey = end
    if abs(ex - sx) >= abs(ey - sy):
        direction = 1 if ex >= sx else -1
        pts = [(ex, ey), (ex - 18 * direction, ey - 10), (ex - 18 * direction, ey + 10)]
    else:
        direction = 1 if ey >= sy else -1
        pts = [(ex, ey), (ex - 10, ey - 18 * direction), (ex + 10, ey - 18 * direction)]
    draw.polygon(pts, fill=fill)


def save_diagram_4_1(path: Path) -> None:
    img = Image.new("RGB", (2200, 1260), "#ffffff")
    draw = ImageDraw.Draw(img)
    title_font = load_font(46, True)
    label_font = load_font(34, True)
    body_font = load_font(28)
    draw.text((80, 50), "系统分层架构", font=title_font, fill="#111827")

    layers = [
        ("表示层", "#eef6ff", "#2563eb", [("长者端", "语音录入、一键生成、提醒播放、提醒列表"), ("家属端", "提醒创建、提醒管理、用户画像、数据同步")]),
        ("服务层", "#f0fdf4", "#16a34a", [("FastAPI API网关", "请求校验、跨域控制、静态资源发布"), ("业务逻辑层", "提醒管理、时间解析、生成调度、异常处理")]),
        ("能力与数据层", "#fff7ed", "#ea580c", [("ASR / 生成 / TTS", "语音识别、模型/规则级联、语音合成"), ("数据资源", "reminders.json、dataset.json、用户配置、音频文件")]),
    ]
    y = 150
    for title, fill, outline, boxes in layers:
        draw_box(draw, (80, y, 300, y + 260), title, None, "#f8fafc", "#94a3b8", label_font, body_font)
        x = 380
        for box_title, body in boxes:
            draw_box(draw, (x, y, x + 760, y + 260), box_title, body, fill, outline, label_font, body_font)
            x += 820
        if y < 770:
            arrow(draw, (1100, y + 280), (1100, y + 360))
        y += 360

    draw.text((80, 1165), "说明：双端通过统一接口访问服务层，服务层负责编排生成、语音与数据资源。", font=body_font, fill="#475569")
    img.save(path, "PNG", optimize=True)


def save_diagram_4_2(path: Path) -> None:
    img = Image.new("RGB", (2600, 1120), "#ffffff")
    draw = ImageDraw.Draw(img)
    title_font = load_font(46, True)
    box_font = load_font(29, True)
    small_font = load_font(24)
    draw.text((80, 50), "生成式提醒核心流程", font=title_font, fill="#111827")

    steps = [
        ("语音/文本输入", "长者端或家属端提交提醒需求"),
        ("ASR 转写", "语音输入转为文本；文本输入直接进入下一步"),
        ("时间解析", "识别口语时间与重复规则"),
        ("槽位约束", "锁定称呼、时间、事项、场景"),
        ("级联生成", "T5 / LLM / 规则模板按优先级调用"),
        ("约束校验", "检查关键信息完整性"),
        ("TTS 合成", "生成可播放提醒音频"),
        ("保存提醒", "写入记录并返回播放资源"),
    ]
    x, y = 90, 190
    w, h, gap = 270, 165, 42
    for idx, (title, body) in enumerate(steps):
        draw_box(draw, (x, y, x + w, y + h), title, body, "#f8fafc", "#64748b", box_font, small_font, radius=16)
        if idx < len(steps) - 1:
            arrow(draw, (x + w + 8, y + h // 2), (x + w + gap - 8, y + h // 2))
        x += w + gap

    decision = (1515, 500, 1875, 705)
    draw_box(draw, decision, "校验结果", "通过：进入合成\n不通过：切换下一级生成或模板回退", "#fef2f2", "#dc2626", box_font, small_font, radius=16)
    arrow(draw, (1650, 355), (1650, 500), "#dc2626")
    arrow(draw, (1515, 600), (1330, 600), "#dc2626")
    arrow(draw, (1330, 600), (1330, 350), "#dc2626")
    draw.text((1130, 610), "回退", font=small_font, fill="#dc2626")

    draw.text((95, 910), "设计重点：先结构化约束，再生成和校验；模型失败或输出不可信时，由规则模板保障有效提醒返回。", font=small_font, fill="#475569")
    img.save(path, "PNG", optimize=True)


def save_diagram_4_3(path: Path) -> None:
    img = Image.new("RGB", (2400, 1320), "#ffffff")
    draw = ImageDraw.Draw(img)
    title_font = load_font(46, True)
    lane_font = load_font(34, True)
    box_font = load_font(27, True)
    body_font = load_font(23)
    draw.text((80, 50), "功能模块协同关系", font=title_font, fill="#111827")

    lanes = [
        ("长者端", 150, "#eef2ff", "#4f46e5", [("语音录入", "录音/转写"), ("提醒生成", "场景选择/一键生成"), ("提醒播报", "播放/重播"), ("提醒列表", "查看/删除")]),
        ("家属端", 520, "#f0fdf4", "#16a34a", [("提醒创建", "结构化表单"), ("提醒管理", "编辑/删除/核对"), ("用户配置", "画像/场景"), ("数据同步", "同步长者端")]),
        ("后端与资源", 890, "#fff7ed", "#ea580c", [("API接口层", "统一请求入口"), ("业务服务", "生成调度/时间解析"), ("音频资源", "TTS文件/URL"), ("数据存储", "提醒/样本/配置")]),
    ]
    for lane_title, y, fill, outline, boxes in lanes:
        draw.rounded_rectangle((70, y, 2330, y + 285), radius=22, fill="#ffffff", outline="#cbd5e1", width=3)
        draw.text((100, y + 30), lane_title, font=lane_font, fill="#111827")
        x = 360
        for title, body in boxes:
            draw_box(draw, (x, y + 42, x + 410, y + 235), title, body, fill, outline, box_font, body_font, radius=16)
            x += 470
    arrow(draw, (560, 435), (560, 520), "#475569")
    arrow(draw, (1030, 805), (1030, 890), "#475569")
    arrow(draw, (1500, 805), (1500, 890), "#475569")
    arrow(draw, (1970, 805), (1970, 890), "#475569")
    arrow(draw, (2070, 1035), (2070, 760), "#475569")
    draw.text((1880, 800), "查询/同步", font=body_font, fill="#475569")
    draw.text((95, 1220), "说明：前端模块只负责交互与状态展示，后端统一承接识别、生成、合成、存储与资源发布。", font=body_font, fill="#475569")
    img.save(path, "PNG", optimize=True)


def generate_diagrams() -> dict[str, Path]:
    ASSET_DIR.mkdir(parents=True, exist_ok=True)
    paths = {
        "4-1": ASSET_DIR / "figure_4_1_system_architecture.png",
        "4-2": ASSET_DIR / "figure_4_2_generation_pipeline.png",
        "4-3": ASSET_DIR / "figure_4_3_module_collaboration.png",
    }
    save_diagram_4_1(paths["4-1"])
    save_diagram_4_2(paths["4-2"])
    save_diagram_4_3(paths["4-3"])
    return paths


def paragraph_index(doc: Document, paragraph: Paragraph) -> int:
    for index, item in enumerate(doc.paragraphs):
        if item._p is paragraph._p:
            return index
    raise ValueError("paragraph not found")


def insert_paragraph_after(paragraph: Paragraph, text: str = "", style: str | None = None) -> Paragraph:
    new_p = OxmlElement("w:p")
    paragraph._p.addnext(new_p)
    new_paragraph = Paragraph(new_p, paragraph._parent)
    if style:
        new_paragraph.style = style
    if text:
        new_paragraph.add_run(text)
    return new_paragraph


def delete_paragraph(paragraph: Paragraph) -> None:
    element = paragraph._element
    parent = element.getparent()
    if parent is not None:
        parent.remove(element)
    paragraph._p = paragraph._element = None


def paragraphs_between(doc: Document, start: Paragraph, end: Paragraph) -> list[Paragraph]:
    start_i = paragraph_index(doc, start)
    end_i = paragraph_index(doc, end)
    return doc.paragraphs[start_i + 1 : end_i]


def heading_1s(doc: Document) -> list[Paragraph]:
    return [p for p in doc.paragraphs if p.style and p.style.name == "Heading 1" and p.text.strip()]


def has_drawing(paragraph: Paragraph) -> bool:
    return bool(paragraph._p.xpath(".//w:drawing"))


def set_run_font(run, size=BODY_FONT_SIZE, bold: bool | None = None, east_asia: str = "宋体") -> None:
    run.font.name = "Times New Roman"
    run.font.size = size
    if bold is not None:
        run.font.bold = bold
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.rFonts
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), east_asia)
    rfonts.set(qn("w:ascii"), "Times New Roman")
    rfonts.set(qn("w:hAnsi"), "Times New Roman")


def format_paragraph(paragraph: Paragraph) -> None:
    text = paragraph.text.strip()
    style_name = paragraph.style.name if paragraph.style else ""
    fmt = paragraph.paragraph_format
    fmt.space_before = Pt(0)
    fmt.space_after = Pt(0)

    if style_name == "Heading 1":
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        fmt.line_spacing = 1.5
        fmt.first_line_indent = None
        for run in paragraph.runs:
            set_run_font(run, Pt(16), True, "黑体")
        return

    if style_name == "Heading 2":
        paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
        fmt.line_spacing = 1.5
        fmt.first_line_indent = None
        for run in paragraph.runs:
            set_run_font(run, Pt(14), True, "黑体")
        return

    if re.match(r"^[图表]\s*\d+[-－]\d+", text):
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        fmt.line_spacing = 1.0
        fmt.space_before = Pt(6)
        fmt.space_after = Pt(6)
        fmt.first_line_indent = None
        for run in paragraph.runs:
            set_run_font(run, BODY_FONT_SIZE, False)
        return

    if re.match(r"^\[\d+\]", text):
        paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        fmt.line_spacing = 1.0
        fmt.left_indent = Pt(21)
        fmt.first_line_indent = Pt(-21)
        for run in paragraph.runs:
            set_run_font(run, BODY_FONT_SIZE, False)
        return

    if style_name in {"Normal", "Body Text", "List Paragraph"} and text:
        paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        fmt.line_spacing = 1.5
        fmt.first_line_indent = Pt(21)
        for run in paragraph.runs:
            set_run_font(run, BODY_FONT_SIZE, False)


def format_tables(doc: Document) -> None:
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    paragraph.paragraph_format.line_spacing = 1.0
                    paragraph.paragraph_format.first_line_indent = None
                    for run in paragraph.runs:
                        set_run_font(run, Pt(10.5), False)


def normalize_sections(doc: Document) -> None:
    for section in doc.sections:
        section.start_type = WD_SECTION.NEW_PAGE
        section.page_width = PAGE_WIDTH
        section.page_height = PAGE_HEIGHT
        section.top_margin = MARGIN_TOP
        section.bottom_margin = MARGIN_BOTTOM
        section.left_margin = MARGIN_LEFT
        section.right_margin = MARGIN_RIGHT


def remove_body_section_breaks(doc: Document, chapter1: Paragraph) -> None:
    start_i = paragraph_index(doc, chapter1)
    for paragraph in doc.paragraphs[start_i:]:
        ppr = paragraph._p.pPr
        if ppr is None:
            continue
        for sect_pr in list(ppr.xpath("./w:sectPr")):
            ppr.remove(sect_pr)


def replace_chapter_2(doc: Document, ch2: Paragraph, ch3: Paragraph) -> None:
    for paragraph in reversed(paragraphs_between(doc, ch2, ch3)):
        delete_paragraph(paragraph)
    cursor = ch2
    for kind, text in CHAPTER_2_BLOCKS:
        style = "Heading 2" if kind == "h2" else "Body Text"
        cursor = insert_paragraph_after(cursor, text, style)


def remove_empty_headings(doc: Document) -> None:
    for paragraph in list(doc.paragraphs):
        if paragraph.style and paragraph.style.name.startswith("Heading") and not paragraph.text.strip():
            delete_paragraph(paragraph)


def insert_centered_picture_after(paragraph: Paragraph, image_path: Path, width_emu: int) -> Paragraph:
    pic_para = insert_paragraph_after(paragraph, "", None)
    pic_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = pic_para.add_run()
    run.add_picture(str(image_path), width=width_emu)
    pic_para.paragraph_format.first_line_indent = None
    pic_para.paragraph_format.line_spacing = 1.0
    return pic_para


def add_caption_after(paragraph: Paragraph, caption: str) -> Paragraph:
    caption_para = insert_paragraph_after(paragraph, caption, "Normal")
    format_paragraph(caption_para)
    return caption_para


def delete_range_by_indices(doc: Document, start_i: int, end_i: int) -> None:
    for idx in range(end_i, start_i - 1, -1):
        delete_paragraph(doc.paragraphs[idx])


def replace_chapter_4_figures(doc: Document, ch4: Paragraph, ch5: Paragraph, diagrams: dict[str, Path]) -> None:
    content_width = PAGE_WIDTH - MARGIN_LEFT - MARGIN_RIGHT
    figure_width = int(content_width * 0.93)

    ch4_start = paragraph_index(doc, ch4)
    ch5_start = paragraph_index(doc, ch5)

    caption_41_i = None
    anchor_41_i = None
    for i in range(ch4_start, ch5_start):
        text = doc.paragraphs[i].text.strip()
        if "整体架构如图 4-1 所示" in text or "整体架构如图4-1所示" in text:
            anchor_41_i = i
        if re.match(r"^图\s*4[-－]\s*1", text):
            caption_41_i = i
            break
    if anchor_41_i is None:
        raise RuntimeError("未找到图4-1正文引用位置")
    if caption_41_i is not None and caption_41_i > anchor_41_i:
        delete_range_by_indices(doc, anchor_41_i + 1, caption_41_i)

    anchor_41 = doc.paragraphs[anchor_41_i]
    pic = insert_centered_picture_after(anchor_41, diagrams["4-1"], figure_width)
    add_caption_after(pic, "图 4-1 系统分层架构图")

    h1s = heading_1s(doc)
    ch4 = h1s[3]
    ch5 = h1s[4]
    ch4_start = paragraph_index(doc, ch4)
    ch5_start = paragraph_index(doc, ch5)

    for paragraph in doc.paragraphs[ch4_start:ch5_start]:
        if paragraph.text.strip().startswith("针对纯端到端生成范式"):
            paragraph.text = (
                "针对纯端到端生成范式关键信息易缺失、输出不可控的问题，本系统设计“结构化编码-受控解码-约束校正”三阶段可控生成流水线，"
                "并结合模型、可选大语言模型 API 与规则模板的级联回退机制，实现称呼、时间、核心动作三类关键信息的全链路刚性约束。核心流程如图 4-2 所示。"
            )
            break

    ch4_start = paragraph_index(doc, ch4)
    ch5_start = paragraph_index(doc, ch5)
    insert_after_42 = None
    for paragraph in doc.paragraphs[ch4_start:ch5_start]:
        if paragraph.text.strip().startswith("为应对极端场景下的服务可用性问题"):
            insert_after_42 = paragraph
            break
    if insert_after_42 is None:
        raise RuntimeError("未找到图4-2插入位置")
    pic = insert_centered_picture_after(insert_after_42, diagrams["4-2"], figure_width)
    add_caption_after(pic, "图 4-2 生成式提醒核心流程图")

    h1s = heading_1s(doc)
    ch4 = h1s[3]
    ch5 = h1s[4]
    ch4_start = paragraph_index(doc, ch4)
    ch5_start = paragraph_index(doc, ch5)
    for paragraph in doc.paragraphs[ch4_start:ch5_start]:
        if paragraph.text.strip().startswith("基于系统分层架构与核心业务流程"):
            paragraph.text = (
                "基于系统分层架构与核心业务流程，系统整体功能拆分为前端双端功能模块与后端核心服务模块两大体系。"
                "各模块职责清晰、协同联动，完整覆盖需求分析中的所有功能要求，与第三章功能需求一一对应，模块协同关系如图 4-3 所示。"
            )
            pic = insert_centered_picture_after(paragraph, diagrams["4-3"], figure_width)
            add_caption_after(pic, "图 4-3 功能模块协同图")
            break


def replace_references(doc: Document, ref_heading: Paragraph, thanks_heading: Paragraph) -> None:
    for paragraph in reversed(paragraphs_between(doc, ref_heading, thanks_heading)):
        delete_paragraph(paragraph)
    cursor = ref_heading
    for index, ref in enumerate(REFERENCES, start=1):
        cursor = insert_paragraph_after(cursor, f"[{index}]{ref}", "Normal")
        format_paragraph(cursor)


def resize_images(doc: Document) -> None:
    content_width = PAGE_WIDTH - MARGIN_LEFT - MARGIN_RIGHT
    max_width = int(content_width * 0.93)
    max_height = int(Cm(15.8))
    for shape in doc.inline_shapes:
        width = int(shape.width)
        height = int(shape.height)
        if width <= 0 or height <= 0:
            continue
        ratio = min(max_width / width, max_height / height, 1.0)
        if ratio < 1.0:
            shape.width = int(width * ratio)
            shape.height = int(height * ratio)


def ensure_chapter_page_breaks(doc: Document) -> None:
    for paragraph in heading_1s(doc)[1:]:
        paragraph.paragraph_format.page_break_before = True


def update_fields_on_open(doc: Document) -> None:
    settings = doc.settings._element
    existing = settings.xpath("./w:updateFields")
    if existing:
        existing[0].set(qn("w:val"), "true")
        return
    update = OxmlElement("w:updateFields")
    update.set(qn("w:val"), "true")
    settings.append(update)


def audit(docx_path: Path) -> dict[str, object]:
    doc = Document(docx_path)
    h1s = [p.text.strip() for p in doc.paragraphs if p.style and p.style.name == "Heading 1" and p.text.strip()]
    ref_started = False
    references: list[str] = []
    captions: list[str] = []
    ch2_chars = 0
    in_ch2 = False
    for paragraph in doc.paragraphs:
        text = paragraph.text.strip()
        if text == "第 2 章 相关技术":
            in_ch2 = True
            continue
        if text.startswith("第 3 章"):
            in_ch2 = False
        if in_ch2:
            ch2_chars += len(text)
        if text == "参考文献":
            ref_started = True
            continue
        if text == "致 谢":
            ref_started = False
        if ref_started and re.match(r"^\[\d+\]", text):
            references.append(text)
        if re.match(r"^[图表]\s*\d+[-－]\d+", text):
            captions.append(text)

    content_width = PAGE_WIDTH - MARGIN_LEFT - MARGIN_RIGHT
    max_width = int(content_width * 0.93)
    max_height = int(Cm(15.8))
    oversized = []
    for idx, shape in enumerate(doc.inline_shapes, start=1):
        if shape.width > max_width + 1000 or shape.height > max_height + 1000:
            oversized.append((idx, int(shape.width), int(shape.height)))

    ref_numbers = [int(re.match(r"^\[(\d+)\]", ref).group(1)) for ref in references]
    return {
        "paragraphs": len(doc.paragraphs),
        "sections": len(doc.sections),
        "h1": h1s,
        "inline_shapes": len(doc.inline_shapes),
        "captions": captions,
        "caption_count": len(captions),
        "references": len(references),
        "reference_numbers": ref_numbers,
        "chapter2_chars": ch2_chars,
        "oversized_images": oversized,
    }


def main() -> None:
    if not SOURCE_DOCX.exists():
        raise FileNotFoundError(SOURCE_DOCX)
    OUTPUT_DOCX.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SOURCE_DOCX, OUTPUT_DOCX)
    diagrams = generate_diagrams()

    doc = Document(OUTPUT_DOCX)
    normalize_sections(doc)
    h1s = heading_1s(doc)
    if len(h1s) < 8:
        raise RuntimeError(f"未识别到完整章节标题，当前 Heading 1 数量：{len(h1s)}")
    chapter1, chapter2, chapter3, chapter4, chapter5 = h1s[0], h1s[1], h1s[2], h1s[3], h1s[4]
    ref_heading, thanks_heading = h1s[-2], h1s[-1]

    remove_body_section_breaks(doc, chapter1)
    replace_chapter_2(doc, chapter2, chapter3)
    replace_chapter_4_figures(doc, chapter4, chapter5, diagrams)
    h1s = heading_1s(doc)
    replace_references(doc, h1s[-2], h1s[-1])
    remove_empty_headings(doc)
    resize_images(doc)

    for paragraph in doc.paragraphs:
        format_paragraph(paragraph)
    ensure_chapter_page_breaks(doc)
    format_tables(doc)
    update_fields_on_open(doc)
    doc.save(OUTPUT_DOCX)

    result = audit(OUTPUT_DOCX)
    print(result)


if __name__ == "__main__":
    main()
