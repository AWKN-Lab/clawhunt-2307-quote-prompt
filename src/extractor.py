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
PLACEHOLDER_RE = re.compile(r"\[[A-Z]+_\d+\]")
AMOUNT_RE = re.compile(r"[0-9]+(?:\.[0-9]+)?\s*(?:元|万|亿|美元|块|%|％)")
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


def strip_fillers(text: str) -> str:
    """去掉口语填充词；其余字符一字不动，不得改写、不得拼接。"""
    out = text
    for word in FILLER_WORDS:
        out = out.replace(word, "")
    return out


def contains_placeholder(text: str) -> bool:
    """是否含脱敏占位符，如 [PHONE_1]。"""
    return PLACEHOLDER_RE.search(text) is not None


def contains_amount(text: str) -> bool:
    """是否含金额数字，如 300万、500元。"""
    return AMOUNT_RE.search(text) is not None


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

    过滤顺序：角色 → 占位符 → 金额 → 去填充词 → 长度。
    返回值已通过 schema 校验；候选不足 5 条时报错，不输出半成品。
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
