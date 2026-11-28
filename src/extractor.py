"""金句候选抽取：按提示词 ip.quotes.v1 的规则，从脱敏转写稿中抽取候选。

本模块是提示词的确定性参考实现：同一份输入永远得到同一份输出，
供测试、变异自证与引用守卫使用。生产调用大模型时，提示词文件
（prompts/ip.quotes.v1.md）不变，输出仍须过同一套 schema 校验与
引用守卫；大模型输出不直接采信。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .prompt_loader import PROMPT_VERSION, load_prompt, render_prompt
from .schema import MAX_QUOTES, MAX_TEXT_LEN, MIN_QUOTES, MIN_TEXT_LEN, validate_output

FILLER_WORDS = ("嗯", "啊", "那个", "就是说", "然后", "其实", "呃")
# 步骤连接词：只允许删句首，句中一律保留（M5：全局替换会删正常语义）。
CONNECTIVE_FILLERS = frozenset({"然后"})
# 统一保守的独立填充词判定（M18，承接 M13）。所有填充词删除前都过
# 词边界检查，无法确定时保留原文；不引入 NLP 模型。下列词头表示后接
# 从句（代词、指示词、副词、情态动词、常见动词、连词），此时句首填充
# 词是独立的，可删；未列出的词头一律保留——后紧跟名词/动词等内容词
# 时，填充词可能带正常语义（如句首“然后进入下一阶段”的“然后”有
# 步骤语义，“那个项目……”的“那个”是指示代词）。宁可多留一个填充
# 词，不删正常语义。
_FILLER_DELETE_FOLLOWERS = (
    "咱们", "我们", "你们", "他们", "她们", "它们",
    "我", "你", "他", "她", "它", "咱", "俺", "您",
    "这", "那", "这个", "那个", "这些", "那些", "这样", "那样", "这里", "那里",
    "先", "再", "就", "还", "也", "都", "只", "又",
    "要", "能", "会", "可", "得", "想", "觉得", "认为", "知道",
    "听说", "记得", "回头", "如果", "但是", "不过", "所以",
    "可是", "然而", "而且", "或者", "接着", "于是",
    "做", "说", "去", "来", "给", "让", "看", "听", "写", "试",
    "办", "弄", "搞", "拿", "用", "买", "卖", "找", "问", "选",
    "定", "改", "换", "走", "吃", "喝", "起", "睡", "干", "聊",
    "谈", "讲", "读", "学", "教", "帮", "等",
)
# M13 旧名保留：同一张从句开头词表，同一判定。
_NAGE_DELETE_FOLLOWERS = _FILLER_DELETE_FOLLOWERS
# 纯句末语气词：句尾即使直接贴着内容字，也只是语气，可删。其余填充
# 词（那个、就是说、然后、其实）句尾贴着内容字时可能带语义，须保留。
_PURE_PARTICLE_FILLERS = frozenset({"嗯", "啊", "呃"})
# 句子标点：独立填充词须被这类标点夹在中间才可删。
_SENTENCE_PUNCT = "，。；：、！？…"
PLACEHOLDER_RE = re.compile(r"\[[A-Z]+_\d+\]")
AMOUNT_RE = re.compile(r"[0-9]+(?:\.[0-9]+)?\s*(?:元|万|亿|美元|块|%|％)")
# 他人隐私与未公开商业数据的排除规则表（M7）。每条规则命中即拦截该分段，
# 动作一律是排除、不入选；未列入本表的类型不在样品识别边界内，须走生产
# 复核门禁人工复核，样品不得自行放宽或猜测。
SENSITIVE_MARKERS = ("身份证", "银行卡", "密码", "手机号码", "家庭住址")
COMMERCIAL_MARKERS = ("内部定价", "未公开", "商业机密", "合同金额", "底价")
EXCLUSION_RULES = (
    ("E-PLACEHOLDER", "含脱敏占位符（如 [PHONE_1]）", "排除该分段，不入选"),
    ("E-AMOUNT", "含金额数字", "排除该分段，不入选"),
    ("E-PRIVACY", "含他人隐私标记（身份证、银行卡、密码、手机号码、家庭住址）", "排除该分段，不入选"),
    ("E-COMMERCIAL", "含未公开商业数据标记（内部定价、未公开、商业机密、合同金额、底价）", "排除该分段，不入选"),
)
ALLOWED_ROLES = ("host", "guest")

THEME_KEYWORDS: dict[str, tuple[str, ...]] = {
    "观点": ("认为", "觉得", "判断", "我看", "关键是", "诚信"),
    "经历": ("那年", "当年", "第一次", "记得", "刚开始", "刚入行", "那次出差", "冬天"),
    "方法": ("先", "再", "步骤", "办法", "怎么做", "拆成", "试", "列出", "留出", "写下来", "做出"),
    "反思": ("回头看", "如果重来", "如果当时", "教训", "明白", "走弯路"),
}
REASON_BY_THEME: dict[str, str] = {
    "观点": "一句话点明判断，可直接引用。",
    "经历": "真实经历有画面感，容易记住。",
    "方法": "步骤清晰，读者可以照着做。",
    "反思": "有教训有转折，值得反复读。",
}


def _is_standalone_filler(rest: str) -> bool:
    """句首填充词后接 rest 时，是否可当作独立填充词删掉（M18）。

    适用全部填充词，不只“那个”。可删：后接为空、句子标点、空格、
    另一个填充词、代词/指示词或从句开头词。保留：其余一切情形，
    如后紧跟名词/动词等内容词（“那个项目……”“然后进入下一阶段”）。
    """
    if rest == "" or rest[:1] in _SENTENCE_PUNCT or rest[:1] in (" ", "\t"):
        return True
    if any(rest.startswith(word) for word in FILLER_WORDS):
        return True
    return any(rest.startswith(word) for word in _FILLER_DELETE_FOLLOWERS)


def _nage_is_standalone_filler(rest: str) -> bool:
    """M13 旧名保留：与 _is_standalone_filler 同一判定。"""
    return _is_standalone_filler(rest)


def _is_standalone_trailing_filler(word: str, head: str) -> bool:
    """句尾填充词 word 前接 head 时，是否可当作独立填充词删掉（M18）。

    可删：前面为空、句子标点、空格、另一个填充词，或 word 本身是纯
    句末语气词（嗯、啊、呃）。保留：其余一切情形，如直接贴着内容字
    的“那个”（“我说的就是那个”）、“然后”（“我们先做这个然后”）。
    """
    if head == "" or head[-1:] in _SENTENCE_PUNCT or head[-1:] in (" ", "\t"):
        return True
    if any(head.endswith(filler) for filler in FILLER_WORDS):
        return True
    return word in _PURE_PARTICLE_FILLERS


def strip_fillers(text: str) -> str:
    """按位置删口语填充词；其余字符一字不动，不得改写、不得拼接。

    统一保守的独立填充词判定（M18）：所有填充词删除前都过词边界
    检查，无法确定时保留原文；不引入 NLP 模型。
    1. 句首：反复删开头的填充词，可带一个后随标点或空格；删前先过
       边界检查——后接为空、标点、空格、另一填充词、代词/指示词或
       从句开头词时才可删，后紧跟名词/动词等内容词时保留（“然后进入
       下一阶段”的“然后”有步骤语义，不得删；“那个项目……”的
       “那个”是指示代词，不得删）；
    2. 句尾：反复删结尾的填充词，可带一个前随标点；删前先过边界
       检查——前面为空、标点、空格、另一填充词，或本身是纯句末语气
       词（嗯、啊、呃）时才可删，直接贴着内容字的“那个”“然后”等
       保留（“我说的就是那个”不得删）；
    3. 独立填充词：只有被句子标点夹在中间的非连接词填充词可删，
       并合掉一个标点；后接名词、无标点隔开时保留（如“嗯项目……”）；
    4. 句中作步骤连接词的“然后”等一律保留，原样不动。
    """
    out = text
    punct = _SENTENCE_PUNCT
    # 1. 句首。
    changed = True
    while changed:
        changed = False
        for word in FILLER_WORDS:
            if out.startswith(word):
                rest = out[len(word):]
                if not _is_standalone_filler(rest):
                    continue
                if rest[:1] in punct or rest[:1] in (" ", "\t"):
                    rest = rest[1:]
                out = rest
                changed = True
                break
    # 2. 句尾。
    changed = True
    while changed:
        changed = False
        for word in FILLER_WORDS:
            if out.endswith(word):
                head = out[: -len(word)]
                if not _is_standalone_trailing_filler(word, head):
                    continue
                if head[-1:] in punct:
                    head = head[:-1]
                out = head
                changed = True
                break
    # 3. 独立填充词（连接词除外）。
    for word in FILLER_WORDS:
        if word in CONNECTIVE_FILLERS:
            continue
        pattern = re.compile(
            "([" + re.escape(punct) + "])" + re.escape(word) + "([" + re.escape(punct) + "])"
        )
        out = pattern.sub(r"\1", out)
    return out


def contains_placeholder(text: str) -> bool:
    """是否含脱敏占位符，如 [PHONE_1]。"""
    return PLACEHOLDER_RE.search(text) is not None


def contains_amount(text: str) -> bool:
    """是否含金额数字，如 300万、500元。"""
    return AMOUNT_RE.search(text) is not None


def contains_sensitive(text: str) -> bool:
    """是否含他人隐私或未公开商业数据标记（见 EXCLUSION_RULES）。"""
    return any(
        marker in text for marker in SENSITIVE_MARKERS + COMMERCIAL_MARKERS
    )


def exclusion_reason(text: str) -> str | None:
    """命中排除规则时返回规则编号，未命中返回 None。"""
    if contains_placeholder(text):
        return "E-PLACEHOLDER"
    if contains_amount(text):
        return "E-AMOUNT"
    if any(marker in text for marker in SENSITIVE_MARKERS):
        return "E-PRIVACY"
    if any(marker in text for marker in COMMERCIAL_MARKERS):
        return "E-COMMERCIAL"
    return None


def classify_theme(text: str) -> str:
    """按关键词定 theme；命中多个时按 观点、经历、方法、反思的顺序取第一个。"""
    for theme in ("观点", "经历", "方法", "反思"):
        if any(keyword in text for keyword in THEME_KEYWORDS[theme]):
            return theme
    return "观点"


def score_quote(text: str, speaker_role: str) -> int:
    """适合程度打分：长度越接近 24 字越高，host 加 10 分；只用于排序。"""
    return 100 - abs(len(text) - 24) + (10 if speaker_role == "host" else 0)


def extract_quotes(
    transcript: list[dict], episode_id: str, prompt_path: str | Path | None = None
) -> dict:
    """从一期转写稿抽取 5–10 条金句候选。

    过滤顺序：角色 → 占位符 → 金额 → 隐私/商业数据排除 → 去填充词 → 长度。
    返回值已通过 schema 校验；候选不足 5 条时报错，不输出半成品，
    也不放宽任何安全规则去凑数（M7）。
    """
    if prompt_path is not None:
        load_prompt(prompt_path)
    candidates: list[dict] = []
    for segment in transcript:
        role = segment.get("speaker_role")
        if role not in ALLOWED_ROLES:
            continue
        raw = segment.get("text", "")
        if contains_placeholder(raw):
            continue
        if contains_amount(raw):
            continue
        if contains_sensitive(raw):
            continue
        text = strip_fillers(raw)
        if not MIN_TEXT_LEN <= len(text) <= MAX_TEXT_LEN:
            continue
        theme = classify_theme(text)
        candidates.append(
            {
                "text": text,
                "seq": segment["seq"],
                "speaker_role": role,
                "theme": theme,
                "reason": REASON_BY_THEME[theme],
                "_score": score_quote(text, role),
            }
        )
    candidates.sort(key=lambda item: (-item["_score"], item["seq"]))
    chosen = candidates[:MAX_QUOTES]
    if len(chosen) < MIN_QUOTES:
        raise ValueError(
            "episode %s: only %d eligible quotes, need 5-10" % (episode_id, len(chosen))
        )
    quotes = [
        {key: item[key] for key in ("text", "seq", "speaker_role", "theme", "reason")}
        for item in chosen
    ]
    output = {"episode_id": episode_id, "prompt_version": PROMPT_VERSION, "quotes": quotes}
    problems = validate_output(output)
    if problems:
        raise ValueError("schema validation failed: %s" % "; ".join(problems))
    return output


def render_prompt_for_episode(
    transcript: list[dict], episode_id: str, prompt_path: str | Path
) -> str:
    """把提示词模板按变量声明严格渲染成本期调用文本。"""
    text = load_prompt(prompt_path)
    return render_prompt(
        text,
        {
            "episode_id": episode_id,
            "transcript": json.dumps(transcript, ensure_ascii=False),
            "max_quotes": str(MAX_QUOTES),
        },
    )


def run_episode(data_path: str | Path, prompt_path: str | Path | None = None) -> dict:
    """读一期虚构转写稿 JSON，返回抽取输出。"""
    data = json.loads(Path(data_path).read_text(encoding="utf-8"))
    return extract_quotes(data["segments"], data["episode_id"], prompt_path)
