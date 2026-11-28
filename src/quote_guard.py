"""逐字引用守卫：每条候选必须逐字出自原文，带出处定位。

规则：quote.text 必须等于其 seq 对应分段去掉口语填充词后的原文；
seq 必须存在；speaker_role 必须与该分段一致；不符的候选一律拒收，
不在输出里留、不改写、不补位。
守卫还须重新检查原始分段（M6）：对每条候选回查其来源分段原文，
含占位符、金额或敏感标记的分段一律拦截，不得入选——模型输出
可能绕过抽取阶段过滤，守卫是第二道关，不能只信抽取结果。
"""

from __future__ import annotations

from .extractor import (
    contains_amount,
    contains_placeholder,
    contains_sensitive,
    strip_fillers,
)


def verify(output: dict, transcript: list[dict]) -> list[str]:
    """逐字核对抽取输出与转写稿；返回问题列表（空为通过）。"""
    problems: list[str] = []
    by_seq = {segment["seq"]: segment for segment in transcript}
    quotes = output.get("quotes", [])
    for index, quote in enumerate(quotes):
        tag = "quotes[%d]" % index
        segment = by_seq.get(quote.get("seq"))
        if segment is None:
            problems.append("%s.seq %r has no source segment" % (tag, quote.get("seq")))
            continue
        raw = segment.get("text", "")
        # M6：重新检查原始分段，占位符、金额、敏感标记三类一律拦截。
        if contains_placeholder(raw):
            problems.append(
                "%s source seq %s contains placeholder, must not be selected"
                % (tag, quote.get("seq"))
            )
        if contains_amount(raw):
            problems.append(
                "%s source seq %s contains amount, must not be selected"
                % (tag, quote.get("seq"))
            )
        if contains_sensitive(raw):
            problems.append(
                "%s source seq %s contains private or commercial marker, must not be selected"
                % (tag, quote.get("seq"))
            )
        expected = strip_fillers(raw)
        if quote.get("text") != expected:
            problems.append(
                "%s.text is not verbatim from seq %s: got %r, source says %r"
                % (tag, quote.get("seq"), quote.get("text"), expected)
            )
        if quote.get("speaker_role") != segment.get("speaker_role"):
            problems.append(
                "%s.speaker_role %r does not match source seq %s role %r"
                % (tag, quote.get("speaker_role"), quote.get("seq"), segment.get("speaker_role"))
            )
    return problems
