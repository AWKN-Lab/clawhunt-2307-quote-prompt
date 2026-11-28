"""引用守卫：逐字比对 + 伪造引用拦截。

对 5 期虚构转写稿各跑一次抽取，逐条核对：
1. 每条候选逐字出自原文（去填充词后一字不差），带 seq 出处定位；
2. 伪造引用负控：改写一条候选，守卫必须拦截；
3. 提示词文件版本号为 ip.quotes.v1，few-shot 示例为 3 条。
全部通过才打印 QUOTE GUARD CHECK: PASS，任一失败 exit 1。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import src.quote_guard as guard  # noqa: E402
from src import extractor as ex  # noqa: E402
from src.prompt_loader import check_prompt_file  # noqa: E402
from src.schema import validate_output  # noqa: E402

PROMPT_PATH = ROOT / "prompts" / "ip.quotes.v1.md"
EPISODES = ["E01", "E02", "E03", "E04", "E05"]


def main() -> int:
    problems: list[str] = []
    total = 0
    for episode_id in EPISODES:
        data = json.loads(
            (ROOT / "data" / ("episode-%s.json" % episode_id[1:])).read_text(encoding="utf-8")
        )
        output = ex.extract_quotes(data["segments"], episode_id, PROMPT_PATH)
        total += len(output["quotes"])
        problems += validate_output(output)
        problems += guard.verify(output, data["segments"])
        print("%s: %d quotes, schema + verbatim OK" % (episode_id, len(output["quotes"])))
    # 负控：伪造引用必须被拦截。
    data = json.loads((ROOT / "data" / "episode-01.json").read_text(encoding="utf-8"))
    output = ex.extract_quotes(data["segments"], "E01", PROMPT_PATH)
    output["quotes"][0] = dict(output["quotes"][0])
    output["quotes"][0]["text"] = "这句话根本不在转写稿里面出现过呀"
    negative = guard.verify(output, data["segments"])
    if not negative:
        problems.append("negative control FAILED: fabricated quote was not intercepted")
        print("negative control: FAILED (fabricated quote passed)")
    else:
        print("negative control: fabricated quote intercepted")
    # M6/M7 负控：守卫重新检查原始分段，占位符、金额、敏感标记三类都须拦截，
    # 即使候选逐字与原文一致（模型输出可能绕过抽取阶段过滤）。
    by_seq = {s["seq"]: s for s in data["segments"]}
    for label, seq in (
        ("placeholder", 8),
        ("amount", 10),
    ):
        segment = by_seq[seq]
        crafted = {
            "text": ex.strip_fillers(segment["text"]),
            "seq": segment["seq"],
            "speaker_role": segment["speaker_role"],
            "theme": "观点",
            "reason": "一句话点明判断，可直接引用。",
        }
        found = guard.verify({"quotes": [crafted]}, data["segments"])
        if not found:
            problems.append(
                "negative control FAILED: %s source seq %d was not intercepted" % (label, seq)
            )
            print("negative control %s: FAILED" % label)
        else:
            print("negative control %s: source seq %d intercepted" % (label, seq))
    sensitive_transcript = [
        {
            "seq": 1,
            "speaker_role": "host",
            "timestamp": "00:00:01",
            "text": "这次合作的内部定价千万不要告诉别人呀",
        }
    ]
    segment = sensitive_transcript[0]
    crafted = {
        "text": ex.strip_fillers(segment["text"]),
        "seq": segment["seq"],
        "speaker_role": segment["speaker_role"],
        "theme": "观点",
        "reason": "一句话点明判断，可直接引用。",
    }
    found = guard.verify({"quotes": [crafted]}, sensitive_transcript)
    if not found:
        problems.append("negative control FAILED: sensitive source was not intercepted")
        print("negative control sensitive: FAILED")
    else:
        print("negative control sensitive: source seq 1 intercepted")
    prompt_problems = check_prompt_file(PROMPT_PATH)
    problems += prompt_problems
    print("prompt file: %s" % ("OK" if not prompt_problems else prompt_problems))
    print("total quotes checked: %d" % total)
    if problems:
        print("QUOTE GUARD CHECK: FAIL")
        for problem in problems:
            print("  - %s" % problem)
        return 1
    print("QUOTE GUARD CHECK: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
