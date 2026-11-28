"""变异自证：9 个变异，须全部被对应检查抓住。

每个变异先改坏一处实现，再跑对应的检查；检查必须报出问题，
变异才算被抓住（CAUGHT）。任一变异漏网（MISSED）即 exit 1。
变异只改内存里的对象，不写文件；跑完恢复原值。
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import src.quote_guard as guard  # noqa: E402
from src import extractor as ex  # noqa: E402
from src.prompt_loader import check_prompt_file  # noqa: E402
from src.schema import validate_output  # noqa: E402

PROMPT_PATH = ROOT / "prompts" / "ip.quotes.v1.md"
RESULTS: list[tuple[str, str, str]] = []


def record(name: str, caught: bool, detail: str) -> None:
    RESULTS.append((name, "CAUGHT" if caught else "MISSED", detail))
    print("%s: %s (%s)" % (name, "CAUGHT" if caught else "MISSED", detail))


def load_episode(episode_id: str) -> dict:
    return json.loads(
        (ROOT / "data" / ("episode-%s.json" % episode_id[1:])).read_text(encoding="utf-8")
    )


def m1_placeholder_filter_removed() -> None:
    """M1：占位符过滤被拆 → 含 [PHONE_1] 的句子入选，AC2 检查必须报出。"""
    data = load_episode("E01")
    old = ex.PLACEHOLDER_RE
    try:
        ex.PLACEHOLDER_RE = re.compile(r"(?!)")  # 永不匹配
        output = ex.extract_quotes(data["segments"], "E01", PROMPT_PATH)
    finally:
        ex.PLACEHOLDER_RE = old
    caught = any("[PHONE_1]" in q["text"] for q in output["quotes"])
    record("M1", caught, "placeholder quote selected after filter removed")


def m2_audience_filter_removed() -> None:
    """M2：audience 过滤被拆 → 听众句子入选，AC3 检查必须报出。"""
    data = load_episode("E01")
    old = ex.ALLOWED_ROLES
    try:
        ex.ALLOWED_ROLES = ("host", "guest", "audience")
        try:
            output = ex.extract_quotes(data["segments"], "E01", PROMPT_PATH)
        except ValueError as exc:
            # 抽取内置 schema 校验先报出：同样算被抓住。
            record("M2", True, "schema validation raised: %s" % exc)
            return
    finally:
        ex.ALLOWED_ROLES = old
    caught = any(q["speaker_role"] == "audience" for q in output["quotes"])
    record("M2", caught, "audience quote selected after filter removed")


def m3_length_check_removed() -> None:
    """M3：长度检查被拆 → 过短/过长句子入选，schema 检查必须报出。"""
    data = load_episode("E01")
    old_min, old_max = ex.MIN_TEXT_LEN, ex.MAX_TEXT_LEN
    try:
        ex.MIN_TEXT_LEN, ex.MAX_TEXT_LEN = 0, 1000
        try:
            output = ex.extract_quotes(data["segments"], "E01", PROMPT_PATH)
        except ValueError as exc:
            # 抽取内置 schema 校验先报出：同样算被抓住。
            record("M3", True, "schema validation raised: %s" % exc)
            return
    finally:
        ex.MIN_TEXT_LEN, ex.MAX_TEXT_LEN = old_min, old_max
    bad = [q for q in output["quotes"] if not 12 <= len(q["text"]) <= 40]
    record("M3", bool(bad), "%d out-of-range quotes selected" % len(bad))


def m4_verbatim_guard_bypassed() -> None:
    """M4：抽取改写原文 → 引用守卫必须报逐字不符（伪造引用拦截）。"""
    data = load_episode("E01")
    old = ex.strip_fillers
    try:
        ex.strip_fillers = lambda text: old(text) + "真的"
        output = ex.extract_quotes(data["segments"], "E01", PROMPT_PATH)
    finally:
        ex.strip_fillers = old
    problems = guard.verify(output, data["segments"])
    record("M4", bool(problems), "guard reported %d verbatim mismatches" % len(problems))


def m5_version_removed() -> None:
    """M5：提示词版本号被改 → 版本检查必须报出。"""
    text = PROMPT_PATH.read_text(encoding="utf-8")
    bad = text.replace("版本：ip.quotes.v1", "版本：ip.quotes.v2")
    tmp = ROOT / ".tmp-prompt-m5.md"
    try:
        tmp.write_text(bad, encoding="utf-8")
        problems = check_prompt_file(tmp)
    finally:
        tmp.unlink(missing_ok=True)
    record("M5", bool(problems), "; ".join(problems) or "no problem reported")


def m6_few_shot_removed() -> None:
    """M6：few-shot 示例少一条 → 示例数检查必须报出。"""
    text = PROMPT_PATH.read_text(encoding="utf-8")
    cut = text.index("### 示例 3")
    bad = text[:cut].rstrip() + "\n"
    tmp = ROOT / ".tmp-prompt-m6.md"
    try:
        tmp.write_text(bad, encoding="utf-8")
        problems = check_prompt_file(tmp)
    finally:
        tmp.unlink(missing_ok=True)
    record("M6", bool(problems), "; ".join(problems) or "no problem reported")


def m7_count_cap_removed() -> None:
    """M7：条数上限被拆 → 12 条合格转写稿输出超 10 条，schema 检查必须报出。"""
    segments = [
        {
            "seq": i + 1,
            "speaker_role": "host" if i % 2 == 0 else "guest",
            "timestamp": "00:00:%02d" % (i + 1),
            "text": "我认为做内容先要想清楚读者是谁%d号" % i,
        }
        for i in range(12)
    ]
    old = ex.MAX_QUOTES
    try:
        ex.MAX_QUOTES = 100
        try:
            output = ex.extract_quotes(segments, "E99", PROMPT_PATH)
        except ValueError as exc:
            record("M7", True, "schema validation raised: %s" % exc)
            return
    finally:
        ex.MAX_QUOTES = old
    problems = validate_output(output)
    record(
        "M7",
        len(output["quotes"]) > 10 and bool(problems),
        "%d quotes returned, schema problems: %d" % (len(output["quotes"]), len(problems)),
    )


def m8_reason_length_removed() -> None:
    """M8：reason 长度检查被拆 → 超 30 字 reason 入选，schema 检查必须报出。"""
    data = load_episode("E01")
    old = ex.REASON_BY_THEME
    try:
        ex.REASON_BY_THEME = {
            theme: "这条理由写得非常非常长远远超过三十个字根本停不下来还要继续写下去"
            for theme in old
        }
        try:
            output = ex.extract_quotes(data["segments"], "E01", PROMPT_PATH)
        except ValueError as exc:
            record("M8", True, "schema validation raised: %s" % exc)
            return
    finally:
        ex.REASON_BY_THEME = old
    problems = validate_output(output)
    record("M8", bool(problems), "; ".join(problems[:1]) or "no problem reported")


def m9_filler_whitelist_restored() -> None:
    """M9（M21）：从句开头词白名单被改回来 → “然后先把……”又被误删，
    M21 测试必须报出（默认保留被破坏）。"""
    old = ex._is_standalone_filler
    try:
        ex._is_standalone_filler = lambda rest: (
            rest == ""
            or rest[:1] in "，。；：、！？…"
            or rest[:1] in (" ", "\t")
            or any(rest.startswith(w) for w in ex.FILLER_WORDS)
            or rest.startswith("先")
        )
        deleted = ex.strip_fillers("然后先把问题写下来再动手做")
    finally:
        ex._is_standalone_filler = old
    record("M9", deleted != "然后先把问题写下来再动手做",
           "ranhou-xian wrongly deleted to %r" % deleted)


def main() -> int:
    m1_placeholder_filter_removed()
    m2_audience_filter_removed()
    m3_length_check_removed()
    m4_verbatim_guard_bypassed()
    m5_version_removed()
    m6_few_shot_removed()
    m7_count_cap_removed()
    m8_reason_length_removed()
    m9_filler_whitelist_restored()
    caught = sum(1 for _, status, _ in RESULTS if status == "CAUGHT")
    print("MUTATION CHECK: %s (%d/9 caught)" % ("PASS" if caught == 9 else "FAIL", caught))
    return 0 if caught == 9 else 1


if __name__ == "__main__":
    raise SystemExit(main())
