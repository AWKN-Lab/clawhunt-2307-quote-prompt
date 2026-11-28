"""金句候选抽取提示词：模板加载、变量声明、严格渲染。"""

from __future__ import annotations

import re
from pathlib import Path

PROMPT_VERSION = "ip.quotes.v1"
DECLARED_VARIABLES = ("episode_id", "transcript", "max_quotes")
PLACEHOLDER_RE = re.compile(r"\{\{([a-zA-Z_][a-zA-Z0-9_]*)\}\}")
VERSION_RE = re.compile(r"^版本：(\S+)\s*$", re.MULTILINE)
FEWSHOT_RE = re.compile(r"^### 示例 \d+\s*$", re.MULTILINE)


class PromptError(ValueError):
    """提示词加载或渲染失败。"""


def load_prompt(path: str | Path) -> str:
    """读入提示词文件原文；文件不存在或版本行缺失时报错。"""
    text = Path(path).read_text(encoding="utf-8")
    match = VERSION_RE.search(text)
    if match is None:
        raise PromptError("prompt file has no version line: %s" % path)
    if match.group(1) != PROMPT_VERSION:
        raise PromptError(
            "prompt version mismatch: got %s, want %s" % (match.group(1), PROMPT_VERSION)
        )
    return text


def count_few_shot_examples(text: str) -> int:
    """数提示词里的 few-shot 示例块数（### 示例 N）。"""
    return len(FEWSHOT_RE.findall(text))


def check_prompt_file(path: str | Path) -> list[str]:
    """检查提示词文件：版本号与 few-shot 示例数；返回问题列表（空为通过）。"""
    problems: list[str] = []
    try:
        text = load_prompt(path)
    except PromptError as exc:
        return [str(exc)]
    n = count_few_shot_examples(text)
    if n != 3:
        problems.append("few-shot examples: got %d, want 3" % n)
    return problems


def render_prompt(text: str, variables: dict[str, str]) -> str:
    """严格渲染：只认已声明变量；缺失或未声明的变量一律报错，不猜测填充。"""
    unknown = sorted(set(variables) - set(DECLARED_VARIABLES))
    if unknown:
        raise PromptError("undeclared variables: %s" % ", ".join(unknown))
    missing = [name for name in DECLARED_VARIABLES if name not in variables]
    if missing:
        raise PromptError("missing variables: %s" % ", ".join(missing))
    used = set(PLACEHOLDER_RE.findall(text))
    undeclared_in_template = sorted(used - set(DECLARED_VARIABLES))
    if undeclared_in_template:
        raise PromptError(
            "template uses undeclared variables: %s" % ", ".join(undeclared_in_template)
        )

    def _replace(match: re.Match[str]) -> str:
        return variables[match.group(1)]

    return PLACEHOLDER_RE.sub(_replace, text)
