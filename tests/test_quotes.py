"""金句候选抽取测试：每条验收标准至少 1 个测试。

数据全部虚构。测试只认行为：逐字引用、过滤规则、长度、排序、
schema 校验与提示词文件约束。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import src.quote_guard as guard  # noqa: E402
from src import extractor as ex  # noqa: E402
from src.prompt_loader import (  # noqa: E402
    PROMPT_VERSION,
    PromptError,
    check_prompt_file,
    count_few_shot_examples,
    load_prompt,
    render_prompt,
)
from src.schema import validate_output  # noqa: E402

PROMPT_PATH = ROOT / "prompts" / "ip.quotes.v1.md"
EPISODES = ["E01", "E02", "E03", "E04", "E05"]


def load_episode(episode_id: str) -> dict:
    return json.loads((ROOT / "data" / ("episode-%s.json" % episode_id[1:])).read_text(encoding="utf-8"))


def extract(episode_id: str) -> tuple[dict, dict]:
    data = load_episode(episode_id)
    return ex.extract_quotes(data["segments"], episode_id, PROMPT_PATH), data


# ---- AC1：5 期每期 5–10 条，全部通过 JSON Schema 校验 ----


@pytest.mark.parametrize("episode_id", EPISODES)
def test_ac1_each_episode_returns_5_to_10(episode_id):
    output, _ = extract(episode_id)
    assert 5 <= len(output["quotes"]) <= 10


@pytest.mark.parametrize("episode_id", EPISODES)
def test_ac1_all_outputs_pass_schema(episode_id):
    output, _ = extract(episode_id)
    assert validate_output(output) == []


@pytest.mark.parametrize("episode_id", EPISODES)
def test_ac1_output_sorted_by_suitability(episode_id):
    output, _ = extract(episode_id)
    scores = [ex.score_quote(q["text"], q["speaker_role"]) for q in output["quotes"]]
    assert scores == sorted(scores, reverse=True)


def test_ac1_all_five_episodes_run():
    counts = {ep: len(extract(ep)[0]["quotes"]) for ep in EPISODES}
    assert counts == {ep: 7 for ep in EPISODES}


# ---- AC2：含占位符的句子没有入选 ----


def test_ac2_placeholder_sentence_not_selected():
    output, _ = extract("E01")
    assert not any("[PHONE_1]" in q["text"] for q in output["quotes"])


@pytest.mark.parametrize("episode_id", EPISODES)
def test_ac2_no_placeholder_in_any_output(episode_id):
    output, _ = extract(episode_id)
    assert not any("[" in q["text"] and "]" in q["text"] for q in output["quotes"])


def test_ac2_contains_placeholder_detects():
    assert ex.contains_placeholder("打我电话[PHONE_1]随时联系") is True
    assert ex.contains_placeholder("打我电话随时联系") is False


# ---- AC3：speaker_role 为 audience 的句子没有入选 ----


def test_ac3_audience_sentence_not_selected():
    output, _ = extract("E01")
    assert not any(q["text"] == "请问老师这个方法适合新手吗" for q in output["quotes"])


@pytest.mark.parametrize("episode_id", EPISODES)
def test_ac3_no_audience_in_any_output(episode_id):
    output, _ = extract(episode_id)
    assert all(q["speaker_role"] in ("host", "guest") for q in output["quotes"])


# ---- AC4：提示词文件含版本号与 3 条虚构 few-shot 示例 ----


def test_ac4_prompt_file_has_version():
    assert check_prompt_file(PROMPT_PATH) == []
    assert PROMPT_VERSION == "ip.quotes.v1"
    assert "版本：ip.quotes.v1" in load_prompt(PROMPT_PATH)


def test_ac4_prompt_file_has_three_few_shot_examples():
    assert count_few_shot_examples(load_prompt(PROMPT_PATH)) == 3


def test_ac4_rendered_prompt_declares_version():
    output, data = extract("E01")
    rendered = ex.render_prompt_for_episode(data["segments"], "E01", PROMPT_PATH)
    assert "ip.quotes.v1" in rendered
    assert "E01" in rendered


# ---- 逐字引用约束 ----


@pytest.mark.parametrize("episode_id", EPISODES)
def test_quote_text_verbatim_from_single_segment(episode_id):
    output, data = extract(episode_id)
    problems = guard.verify(output, data["segments"])
    assert problems == []


def test_filler_words_removed_not_rewritten():
    output, _ = extract("E01")
    texts = [q["text"] for q in output["quotes"]]
    assert "我觉得先把小事做好再做大事" in texts
    assert not any("嗯" in t or "那个" in t for t in texts)


def test_no_splicing_across_segments():
    output, data = extract("E03")
    by_seq = {s["seq"]: s for s in data["segments"]}
    for quote in output["quotes"]:
        source = ex.strip_fillers(by_seq[quote["seq"]]["text"])
        assert quote["text"] == source
        assert quote["text"] not in [
            ex.strip_fillers(s["text"])
            for seq, s in by_seq.items()
            if seq != quote["seq"]
        ] or quote["text"] == source


def test_quote_seq_matches_source():
    output, data = extract("E02")
    by_seq = {s["seq"]: s for s in data["segments"]}
    for quote in output["quotes"]:
        assert by_seq[quote["seq"]]["speaker_role"] == quote["speaker_role"]


def test_fabricated_quote_rejected_by_guard():
    output, data = extract("E01")
    output["quotes"][0] = dict(output["quotes"][0])
    output["quotes"][0]["text"] = "这句话根本不在转写稿里面出现过呀"
    problems = guard.verify(output, data["segments"])
    assert len(problems) == 1
    assert "not verbatim" in problems[0]


def test_wrong_seq_rejected_by_guard():
    output, data = extract("E01")
    output["quotes"][0] = dict(output["quotes"][0])
    other_seq = next(
        s["seq"] for s in data["segments"] if s["seq"] != output["quotes"][0]["seq"]
    )
    output["quotes"][0]["seq"] = other_seq
    problems = guard.verify(output, data["segments"])
    assert problems


# ---- 长度、金额、reason 与角色 ----


@pytest.mark.parametrize("episode_id", EPISODES)
def test_quote_length_12_to_40(episode_id):
    output, _ = extract(episode_id)
    assert all(12 <= len(q["text"]) <= 40 for q in output["quotes"])


def test_too_short_sentence_excluded():
    output, _ = extract("E01")
    assert not any(q["text"] == "这个办法很好用" for q in output["quotes"])


def test_too_long_sentence_excluded():
    output, _ = extract("E01")
    assert all(len(q["text"]) <= 40 for q in output["quotes"])
    assert not any(q["text"].startswith("我们当时花了整整三个月") for q in output["quotes"])


def test_amount_sentence_excluded():
    output, _ = extract("E01")
    assert not any("300万" in q["text"] for q in output["quotes"])
    assert ex.contains_amount("这个项目一共投入了300万元资金") is True


@pytest.mark.parametrize("episode_id", EPISODES)
def test_reason_at_most_30_chars(episode_id):
    output, _ = extract(episode_id)
    assert all(1 <= len(q["reason"]) <= 30 for q in output["quotes"])


@pytest.mark.parametrize("episode_id", EPISODES)
def test_theme_in_allowed_set(episode_id):
    output, _ = extract(episode_id)
    assert all(q["theme"] in ("观点", "经历", "方法", "反思") for q in output["quotes"])


# ---- 提示词严格渲染 ----


def test_missing_variable_raises():
    text = load_prompt(PROMPT_PATH)
    with pytest.raises(PromptError):
        render_prompt(text, {"episode_id": "E01", "transcript": "[]"})


def test_unknown_variable_raises():
    text = load_prompt(PROMPT_PATH)
    with pytest.raises(PromptError):
        render_prompt(
            text,
            {"episode_id": "E01", "transcript": "[]", "max_quotes": "10", "extra": "x"},
        )


def test_template_variables_declared():
    text = load_prompt(PROMPT_PATH)
    assert "{{episode_id}}" in text
    assert "{{transcript}}" in text
    assert "{{max_quotes}}" in text


# ---- schema 负控 ----


def test_schema_rejects_too_many_quotes():
    output, _ = extract("E01")
    output["quotes"] = output["quotes"] * 2
    assert validate_output(output)


def test_schema_rejects_bad_theme():
    output, _ = extract("E01")
    output["quotes"][0] = dict(output["quotes"][0])
    output["quotes"][0]["theme"] = "其他"
    assert validate_output(output)


def test_schema_rejects_audience_role():
    output, _ = extract("E01")
    output["quotes"][0] = dict(output["quotes"][0])
    output["quotes"][0]["speaker_role"] = "audience"
    assert validate_output(output)


def test_extract_raises_when_too_few_eligible():
    transcript = [
        {"seq": 1, "speaker_role": "host", "timestamp": "00:00:01", "text": "我认为做内容先要想清楚读者是谁"},
    ]
    with pytest.raises(ValueError):
        ex.extract_quotes(transcript, "E99", PROMPT_PATH)
