"""逐字引用守卫：每条候选必须逐字出自原文，带出处定位。

规则：quote.text 必须等于其 seq 对应分段去掉口语填充词后的原文；
seq 必须存在；speaker_role 必须与该分段一致；不符的候选一律拒收，
不在输出里留、不改写、不补位。
"""

from __future__ import annotations

from .extractor import strip_fillers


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
        expected = strip_fillers(segment.get("text", ""))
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
