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
from src.schema import load_schema, validate_output  # noqa: E402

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
    # M21 修正：E01 seq 7 是“嗯那个我觉得……”，只删真正独立的“嗯”，
    # “那个”后接代词“我”，有语义，保留；不再要求整期无“那个”。
    output, _ = extract("E01")
    texts = [q["text"] for q in output["quotes"]]
    assert "那个我觉得先把小事做好再做大事" in texts
    assert not any(t.startswith("嗯") for t in texts)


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


# ---- M5：去填充词只按位置删，句中步骤连接词保留 ----


def test_m5_mid_sentence_connector_ranhou_kept():
    sentence = "先把问题写下来，然后动手做就不会乱"
    assert ex.strip_fillers(sentence) == sentence


def test_m5_leading_filler_only_standalone_removed():
    # M21 修正：后接内容词时保留，只删真正独立的填充词（后接标点）。
    assert (
        ex.strip_fillers("嗯那个我觉得先把小事做好再做大事")
        == "那个我觉得先把小事做好再做大事"
    )
    assert ex.strip_fillers("然后我们就决定先试一个月看看") == "然后我们就决定先试一个月看看"
    assert (
        ex.strip_fillers("嗯，我觉得先把小事做好再做大事")
        == "我觉得先把小事做好再做大事"
    )
    assert (
        ex.strip_fillers("然后，我们就决定先试一个月看看") == "我们就决定先试一个月看看"
    )


def test_m5_trailing_filler_removed():
    assert (
        ex.strip_fillers("我觉得先把小事做好再做大事啊")
        == "我觉得先把小事做好再做大事"
    )


def test_m5_standalone_filler_removed():
    assert (
        ex.strip_fillers("我觉得，嗯，先把小事做好再做大事")
        == "我觉得，先把小事做好再做大事"
    )


# ---- M6：引用守卫重新检查原始分段（占位符 / 金额 / 敏感标记） ----


def _crafted_quote_from_segment(segment: dict) -> dict:
    return {
        "text": ex.strip_fillers(segment["text"]),
        "seq": segment["seq"],
        "speaker_role": segment["speaker_role"],
        "theme": "观点",
        "reason": "一句话点明判断，可直接引用。",
    }


def test_m6_guard_rejects_placeholder_source():
    data = load_episode("E01")
    segment = next(s for s in data["segments"] if s["seq"] == 8)
    output = {"quotes": [_crafted_quote_from_segment(segment)]}
    problems = guard.verify(output, data["segments"])
    assert any("placeholder" in p for p in problems)


def test_m6_guard_rejects_amount_source():
    data = load_episode("E01")
    segment = next(s for s in data["segments"] if s["seq"] == 10)
    output = {"quotes": [_crafted_quote_from_segment(segment)]}
    problems = guard.verify(output, data["segments"])
    assert any("amount" in p for p in problems)


def test_m6_guard_rejects_sensitive_source():
    transcript = [
        {
            "seq": 1,
            "speaker_role": "host",
            "timestamp": "00:00:01",
            "text": "这次合作的内部定价千万不要告诉别人呀",
        }
    ]
    quote = _crafted_quote_from_segment(transcript[0])
    output = {"quotes": [quote]}
    problems = guard.verify(output, transcript)
    assert any("private or commercial" in p for p in problems)


def test_m6_guard_positive_still_passes():
    output, data = extract("E02")
    assert guard.verify(output, data["segments"]) == []


# ---- M7：隐私 / 未公开商业数据排除有执行机制，候选不足不放宽 ----


def test_m7_sensitive_sentence_excluded():
    data = load_episode("E01")
    segments = list(data["segments"]) + [
        {
            "seq": 13,
            "speaker_role": "host",
            "timestamp": "00:13:00",
            "text": "这次合作的内部定价千万不要告诉别人呀",
        },
        {
            "seq": 14,
            "speaker_role": "guest",
            "timestamp": "00:14:00",
            "text": "请把身份证号码发给我先登记一下吧",
        },
    ]
    output = ex.extract_quotes(segments, "E01", PROMPT_PATH)
    texts = [q["text"] for q in output["quotes"]]
    assert len(output["quotes"]) == 7
    assert "这次合作的内部定价千万不要告诉别人呀" not in texts
    assert "请把身份证号码发给我先登记一下吧" not in texts


def test_m7_exclusion_reason_table():
    assert ex.exclusion_reason("有问题可以打我电话[PHONE_1]随时联系") == "E-PLACEHOLDER"
    assert ex.exclusion_reason("这个项目一共投入了300万元资金") == "E-AMOUNT"
    assert ex.exclusion_reason("请把身份证号码发给我先登记一下吧") == "E-PRIVACY"
    assert ex.exclusion_reason("这次合作的内部定价千万不要告诉别人呀") == "E-COMMERCIAL"
    assert ex.exclusion_reason("我认为做内容先要想清楚读者是谁") is None
    rule_ids = [rule[0] for rule in ex.EXCLUSION_RULES]
    assert rule_ids == ["E-PLACEHOLDER", "E-AMOUNT", "E-PRIVACY", "E-COMMERCIAL"]
    assert all(len(rule) == 3 and rule[2] for rule in ex.EXCLUSION_RULES)


def test_m7_insufficient_candidates_not_relaxed():
    transcript = [
        {"seq": 1, "speaker_role": "host", "timestamp": "00:00:01", "text": "我认为做内容先要想清楚读者是谁"},
        {"seq": 2, "speaker_role": "guest", "timestamp": "00:00:02", "text": "先把问题写下来再动手做就不会乱"},
        {"seq": 3, "speaker_role": "host", "timestamp": "00:00:03", "text": "那年我们三个人挤在一间办公室里"},
        {"seq": 4, "speaker_role": "guest", "timestamp": "00:00:04", "text": "回头看那次失败教会我先验证再投入"},
        {"seq": 5, "speaker_role": "host", "timestamp": "00:00:05", "text": "这次合作的内部定价千万不要告诉别人呀"},
        {"seq": 6, "speaker_role": "host", "timestamp": "00:00:06", "text": "有问题可以打我电话[PHONE_1]随时联系"},
    ]
    with pytest.raises(ValueError, match="only 4 eligible"):
        ex.extract_quotes(transcript, "E99", PROMPT_PATH)


def test_m7_contains_sensitive_detects():
    assert ex.contains_sensitive("请把身份证号码发给我先登记一下吧") is True
    assert ex.contains_sensitive("这次合作的内部定价千万不要告诉别人呀") is True
    assert ex.contains_sensitive("我认为做内容先要想清楚读者是谁") is False


# ---- M12：校验由交付的 schema 文件驱动 ----


def test_m12_schema_file_drives_validation(tmp_path):
    output, _ = extract("E01")
    assert validate_output(output) == []
    schema = json.loads((ROOT / "schema" / "quotes.schema.json").read_text(encoding="utf-8"))
    schema["properties"]["quotes"]["items"]["required"] = [
        "text",
        "seq",
        "speaker_role",
        "theme",
        "reason",
        "source_note",
    ]
    tmp_schema = tmp_path / "quotes.schema.json"
    tmp_schema.write_text(json.dumps(schema, ensure_ascii=False), encoding="utf-8")
    problems = validate_output(output, schema_path=tmp_schema)
    assert problems
    assert any("source_note" in p for p in problems)


def test_m12_schema_min_length_change_flips_result(tmp_path):
    output, _ = extract("E01")
    assert validate_output(output) == []
    schema = json.loads((ROOT / "schema" / "quotes.schema.json").read_text(encoding="utf-8"))
    schema["properties"]["quotes"]["items"]["properties"]["text"]["minLength"] = 41
    tmp_schema = tmp_path / "quotes.schema.json"
    tmp_schema.write_text(json.dumps(schema, ensure_ascii=False), encoding="utf-8")
    assert validate_output(output, schema_path=tmp_schema)


def test_m12_default_schema_is_delivered_file():
    schema = load_schema()
    assert schema["title"] == "金句候选抽取输出"
    assert schema["properties"]["prompt_version"]["const"] == "ip.quotes.v1"
    output, _ = extract("E01")
    output["extra_key"] = "x"
    assert validate_output(output)


# ---- M13：句首“那个”先过独立词边界检查，后紧跟名词/指代内容时保留 ----


def test_m13_leading_nage_with_noun_kept():
    # 裁决原例：句首“那个项目……”是指示代词，不得删。
    sentence = "那个项目我们做了整整三年时间"
    assert ex.strip_fillers(sentence) == sentence


def test_m13_leading_nage_with_classifier_noun_kept():
    assert ex.strip_fillers("那个人教会我先验证再投入") == "那个人教会我先验证再投入"
    assert ex.strip_fillers("那个东西一直放在办公室里没人动") == "那个东西一直放在办公室里没人动"


def test_m13_leading_nage_with_adjective_noun_kept():
    assert ex.strip_fillers("那个大项目我们做了三年时间") == "那个大项目我们做了三年时间"


def test_m13_leading_true_filler_nage_still_removed():
    # 正控：真正独立的填充词仍可删（后接标点、句末、另一填充词后接标点）。
    assert (
        ex.strip_fillers("那个，我觉得先把小事做好再做大事")
        == "我觉得先把小事做好再做大事"
    )
    # M21 修正：“那个我觉得……”后接代词“我”，有语义，保留，不再删。
    assert (
        ex.strip_fillers("那个我觉得先把小事做好再做大事")
        == "那个我觉得先把小事做好再做大事"
    )
    # M21 修正：“嗯那个先把……”只删“嗯”，“那个”后接步骤词“先”，保留。
    assert ex.strip_fillers("嗯那个先把问题写下来再动手做") == "那个先把问题写下来再动手做"
    assert ex.strip_fillers("那个") == ""


def test_m13_extract_keeps_nage_project_sentence():
    transcript = [
        {"seq": 1, "speaker_role": "host", "timestamp": "00:00:01", "text": "那个项目我们做了整整三年时间"},
        {"seq": 2, "speaker_role": "host", "timestamp": "00:00:02", "text": "我认为做内容先要想清楚读者是谁"},
        {"seq": 3, "speaker_role": "guest", "timestamp": "00:00:03", "text": "先把问题写下来再动手做就不会乱"},
        {"seq": 4, "speaker_role": "host", "timestamp": "00:00:04", "text": "那年我们三个人挤在一间办公室里"},
        {"seq": 5, "speaker_role": "guest", "timestamp": "00:00:05", "text": "回头看那次失败教会我先验证再投入"},
    ]
    output = ex.extract_quotes(transcript, "E99", PROMPT_PATH)
    texts = [q["text"] for q in output["quotes"]]
    assert "那个项目我们做了整整三年时间" in texts
    assert guard.verify(output, transcript) == []


# ---- M18：统一保守的独立填充词判定，所有填充词删前都过词边界检查 ----


def test_m18_leading_ranhou_with_step_verb_kept():
    # 裁决原例：句首“然后进入下一阶段”的“然后”有步骤语义，不得删。
    assert ex.strip_fillers("然后进入下一阶段") == "然后进入下一阶段"
    assert ex.strip_fillers("然后进入下一阶段再做决定") == "然后进入下一阶段再做决定"
    assert ex.strip_fillers("然后开始下一步工作") == "然后开始下一步工作"
    assert ex.strip_fillers("然后项目要先做就不会乱") == "然后项目要先做就不会乱"


def test_m18_leading_ranhou_only_standalone_removed():
    # M21 修正：后接代词或步骤语义词时，“然后”有语义，保留；只在
    # 后接标点时才是独立填充词，可删。原正控“然后先把……”仍可删是错的。
    assert (
        ex.strip_fillers("然后我们就决定先试一个月看看") == "然后我们就决定先试一个月看看"
    )
    assert (
        ex.strip_fillers("然后，我觉得先把小事做好再做大事")
        == "我觉得先把小事做好再做大事"
    )
    assert ex.strip_fillers("然后先把问题写下来再动手做") == "然后先把问题写下来再动手做"


def test_m18_leading_other_fillers_kept_before_noun():
    # 其余填充词同样过边界检查：后紧跟名词时保留，只删真正独立的。
    assert ex.strip_fillers("其实项目要先做就不会乱") == "其实项目要先做就不会乱"
    assert ex.strip_fillers("就是说项目要先做就不会乱") == "就是说项目要先做就不会乱"
    assert ex.strip_fillers("呃项目要先做就不会乱") == "呃项目要先做就不会乱"
    assert ex.strip_fillers("嗯项目要先做就不会乱") == "嗯项目要先做就不会乱"
    # M21 修正：5 期数据里这三句的填充词后接内容词，同样保留，不再删。
    assert ex.strip_fillers("其实做产品就是解决一个具体问题") == "其实做产品就是解决一个具体问题"
    assert ex.strip_fillers("呃这个办法我试过三次都挺管用") == "呃这个办法我试过三次都挺管用"
    assert ex.strip_fillers("就是说先把服务做好口碑自然会来") == "就是说先把服务做好口碑自然会来"


def test_m18_trailing_filler_with_content_kept():
    # 句尾反例：直接贴着内容字的“那个”“然后”“其实”不得删。
    assert ex.strip_fillers("我说的就是那个") == "我说的就是那个"
    assert ex.strip_fillers("我们先做这个然后") == "我们先做这个然后"
    assert ex.strip_fillers("这其实") == "这其实"
    # 正控：纯句末语气词（啊）贴着内容字仍可删。
    assert (
        ex.strip_fillers("我觉得先把小事做好再做大事啊")
        == "我觉得先把小事做好再做大事"
    )


def test_m18_mid_filler_before_noun_kept():
    # 句中反例：填充词后接名词、无标点隔开时保留，不是独立填充词。
    assert ex.strip_fillers("我觉得，嗯项目要先做就不会乱") == "我觉得，嗯项目要先做就不会乱"
    assert ex.strip_fillers("我们先讨论嗯项目细节再做决定") == "我们先讨论嗯项目细节再做决定"
    # 正控：被标点夹住的独立填充词仍可删。
    assert (
        ex.strip_fillers("我觉得，嗯，先把小事做好再做大事")
        == "我觉得，先把小事做好再做大事"
    )


def test_m18_extract_keeps_ranhou_step_sentence():
    transcript = [
        {"seq": 1, "speaker_role": "host", "timestamp": "00:00:01", "text": "然后进入下一阶段再做决定"},
        {"seq": 2, "speaker_role": "host", "timestamp": "00:00:02", "text": "我认为做内容先要想清楚读者是谁"},
        {"seq": 3, "speaker_role": "guest", "timestamp": "00:00:03", "text": "先把问题写下来再动手做就不会乱"},
        {"seq": 4, "speaker_role": "host", "timestamp": "00:00:04", "text": "那年我们三个人挤在一间办公室里"},
        {"seq": 5, "speaker_role": "guest", "timestamp": "00:00:05", "text": "回头看那次失败教会我先验证再投入"},
    ]
    output = ex.extract_quotes(transcript, "E99", PROMPT_PATH)
    texts = [q["text"] for q in output["quotes"]]
    assert "然后进入下一阶段再做决定" in texts
    assert guard.verify(output, transcript) == []


# ---- M21：默认保留——连接词/指示词后接内容词一律保留，只删真正独立的填充词 ----


def test_m21_leading_ranhou_before_step_words_kept():
    # 裁决原例：“然后先把问题写下来再动手做”的“然后”不得删。
    # 同类步骤语义词（先/再/就/开始/进入/下一步/接下来）开头一律保留。
    assert ex.strip_fillers("然后先把问题写下来再动手做") == "然后先把问题写下来再动手做"
    assert ex.strip_fillers("然后再做决定就不会乱") == "然后再做决定就不会乱"
    assert ex.strip_fillers("然后就开始下一步工作") == "然后就开始下一步工作"
    assert ex.strip_fillers("然后开始下一步工作") == "然后开始下一步工作"
    assert ex.strip_fillers("然后进入下一阶段再做决定") == "然后进入下一阶段再做决定"
    assert ex.strip_fillers("然后下一步先验证再投入") == "然后下一步先验证再投入"
    assert ex.strip_fillers("然后接下来先做最小版本") == "然后接下来先做最小版本"


def test_m21_leading_other_fillers_before_content_kept():
    # 其他连接词/指示词后接内容词同样保留：步骤词、代词、动词、名词。
    assert ex.strip_fillers("其实先把问题写下来再动手做") == "其实先把问题写下来再动手做"
    assert ex.strip_fillers("就是说再做决定就不会乱") == "就是说再做决定就不会乱"
    assert ex.strip_fillers("呃开始下一步工作要先验证") == "呃开始下一步工作要先验证"
    assert ex.strip_fillers("嗯进入下一阶段再做决定") == "嗯进入下一阶段再做决定"
    assert ex.strip_fillers("那个先把问题写下来再动手做") == "那个先把问题写下来再动手做"
    assert ex.strip_fillers("其实我觉得先把小事做好再做大事") == "其实我觉得先把小事做好再做大事"
    assert ex.strip_fillers("就是说我们先做最小版本再听反馈") == "就是说我们先做最小版本再听反馈"
    assert ex.strip_fillers("呃做产品就是解决一个具体问题") == "呃做产品就是解决一个具体问题"
    assert ex.strip_fillers("嗯项目要先做就不会乱") == "嗯项目要先做就不会乱"


def test_m21_only_standalone_fillers_still_removed():
    # 正控：只在确实无语义的独立场景才删——后接标点、空格、另一填充词、句末。
    assert (
        ex.strip_fillers("嗯，我觉得先把小事做好再做大事")
        == "我觉得先把小事做好再做大事"
    )
    assert (
        ex.strip_fillers("然后，我觉得先把小事做好再做大事")
        == "我觉得先把小事做好再做大事"
    )
    assert (
        ex.strip_fillers("那个，我觉得先把小事做好再做大事")
        == "我觉得先把小事做好再做大事"
    )
    assert ex.strip_fillers("嗯那个，先把问题写下来再动手做") == "先把问题写下来再动手做"
    assert ex.strip_fillers("嗯那个先把问题写下来再动手做") == "那个先把问题写下来再动手做"
    assert ex.strip_fillers("那个") == ""
    assert (
        ex.strip_fillers("我觉得先把小事做好再做大事啊")
        == "我觉得先把小事做好再做大事"
    )


def test_m21_trailing_and_mid_step_words_kept():
    # 句尾与句中同理：贴着内容字的填充词、句中步骤连接词一律保留。
    assert ex.strip_fillers("我们先做这个然后") == "我们先做这个然后"
    assert ex.strip_fillers("先把问题写下来，然后先动手做") == "先把问题写下来，然后先动手做"
    assert ex.strip_fillers("我们先讨论，然后再做决定就不会乱") == "我们先讨论，然后再做决定就不会乱"


def test_m21_extract_keeps_ranhou_xian_sentence():
    transcript = [
        {"seq": 1, "speaker_role": "host", "timestamp": "00:00:01", "text": "然后先把问题写下来再动手做"},
        {"seq": 2, "speaker_role": "host", "timestamp": "00:00:02", "text": "我认为做内容先要想清楚读者是谁"},
        {"seq": 3, "speaker_role": "guest", "timestamp": "00:00:03", "text": "先把问题写下来再动手做就不会乱"},
        {"seq": 4, "speaker_role": "host", "timestamp": "00:00:04", "text": "那年我们三个人挤在一间办公室里"},
        {"seq": 5, "speaker_role": "guest", "timestamp": "00:00:05", "text": "回头看那次失败教会我先验证再投入"},
    ]
    output = ex.extract_quotes(transcript, "E99", PROMPT_PATH)
    texts = [q["text"] for q in output["quotes"]]
    assert "然后先把问题写下来再动手做" in texts
    assert guard.verify(output, transcript) == []
