"""金句候选输出的 JSON Schema 校验（手写校验器，零第三方依赖）。"""

from __future__ import annotations

import json
from pathlib import Path

from .prompt_loader import PROMPT_VERSION

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "schema" / "quotes.schema.json"

MIN_QUOTES = 5
MAX_QUOTES = 10
MIN_TEXT_LEN = 12
MAX_TEXT_LEN = 40
MAX_REASON_LEN = 30
ALLOWED_ROLES = ("host", "guest")
ALLOWED_THEMES = ("观点", "经历", "方法", "反思")
QUOTE_KEYS = ("text", "seq", "speaker_role", "theme", "reason")


def load_schema() -> dict:
    """读入 schema/quotes.schema.json 原文。"""
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def validate_output(output: dict) -> list[str]:
    """按 schema 校验抽取输出；返回问题列表（空为通过）。"""
    problems: list[str] = []
    if not isinstance(output, dict):
        return ["output is not an object"]
    if set(output) != {"episode_id", "prompt_version", "quotes"}:
        problems.append("top-level keys must be episode_id, prompt_version, quotes")
    if not isinstance(output.get("episode_id"), str) or not output.get("episode_id"):
        problems.append("episode_id must be a non-empty string")
    if output.get("prompt_version") != PROMPT_VERSION:
        problems.append(
            "prompt_version must be %s, got %r" % (PROMPT_VERSION, output.get("prompt_version"))
        )
    quotes = output.get("quotes")
    if not isinstance(quotes, list):
        problems.append("quotes must be a list")
        return problems
    if not MIN_QUOTES <= len(quotes) <= MAX_QUOTES:
        problems.append("quotes count must be 5-10, got %d" % len(quotes))
    for index, quote in enumerate(quotes):
        tag = "quotes[%d]" % index
        if not isinstance(quote, dict):
            problems.append("%s is not an object" % tag)
            continue
        if set(quote) != set(QUOTE_KEYS):
            problems.append("%s keys must be exactly %s" % (tag, ", ".join(QUOTE_KEYS)))
        text = quote.get("text")
        if not isinstance(text, str) or not MIN_TEXT_LEN <= len(text) <= MAX_TEXT_LEN:
            problems.append(
                "%s.text length must be 12-40 chars, got %r" % (tag, text)
            )
        seq = quote.get("seq")
        if not isinstance(seq, int) or isinstance(seq, bool) or seq < 1:
            problems.append("%s.seq must be a positive integer, got %r" % (tag, seq))
        if quote.get("speaker_role") not in ALLOWED_ROLES:
            problems.append(
                "%s.speaker_role must be host or guest, got %r" % (tag, quote.get("speaker_role"))
            )
        if quote.get("theme") not in ALLOWED_THEMES:
            problems.append("%s.theme must be one of 观点/经历/方法/反思" % tag)
        reason = quote.get("reason")
        if not isinstance(reason, str) or not 1 <= len(reason) <= MAX_REASON_LEN:
            problems.append("%s.reason length must be 1-30 chars" % tag)
    return problems
