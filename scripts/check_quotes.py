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
