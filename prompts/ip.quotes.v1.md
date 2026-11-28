# 金句候选抽取提示词

版本：ip.quotes.v1

## 任务

从一期脱敏转写稿中抽取金句候选，输出 JSON。转写稿已脱敏，输入变量在下方声明。

## 变量声明

- {{episode_id}}：期次编号，如 E01。
- {{transcript}}：本期转写稿 JSON 字符串，每条含 seq、speaker_role、timestamp、text。
- {{max_quotes}}：本期最多返回的候选条数，取 10。

## 规则

1. 只从转写稿原文中逐字抽取，不得改写，不得拼接不同分段的句子。
2. 可以去掉口语填充词（嗯、啊、那个、就是说、然后、其实、呃），只删句首、句尾或独立出现的填充词；句中作步骤连接词的“然后”等保留；句首的“那个”后紧跟名词或指代内容时不得删，只删真正独立的填充词；去掉后仍须与原文其余部分逐字一致。
3. 每条候选 12–40 字（含标点，按字符计）。
4. speaker_role 只取 host 或 guest，audience 的句子不得入选。
5. 含脱敏占位符（如 [PHONE_1]）的句子不得入选。
6. 含金额数字的句子不得入选；含他人隐私、未公开商业数据的句子不得入选。
7. 每项输出 text、seq、speaker_role、theme、reason 五个字段，不多不少。
8. theme 只取观点、经历、方法、反思之一。
9. reason 不超过 30 字，说明为何适合做金句。
10. 每期返回 5–10 条候选，按适合程度从高到低排序。
11. 输出须通过 JSON Schema 校验（见 schema/quotes.schema.json）。
12. 输出作为 L1 草稿进入复核队列，由员工挑选，不得直接对外发送。

## 严格渲染

- 模板只含已声明的三个变量，未声明的变量一律报错，不做猜测填充。
- 变量缺失时报错，不输出半成品。

## Few-shot 示例（全部虚构，与任何真实人物、企业无关）

### 示例 1

输入转写稿（节选）：
{"seq": 1, "speaker_role": "host", "timestamp": "00:00:12", "text": "我认为做内容先要想清楚读者是谁"}
{"seq": 2, "speaker_role": "audience", "timestamp": "00:00:20", "text": "请问老师这个方法适合新手吗"}

输出：
{"episode_id": "E00", "prompt_version": "ip.quotes.v1", "quotes": [{"text": "我认为做内容先要想清楚读者是谁", "seq": 1, "speaker_role": "host", "theme": "观点", "reason": "一句话点明判断，可直接引用。"}]}

说明：audience 的句子不入选。

### 示例 2

输入转写稿（节选）：
{"seq": 1, "speaker_role": "guest", "timestamp": "00:01:05", "text": "嗯那个先把问题写下来再动手做就不会乱"}
{"seq": 2, "speaker_role": "guest", "timestamp": "00:01:30", "text": "有问题可以打我电话[PHONE_1]随时联系"}

输出：
{"episode_id": "E00", "prompt_version": "ip.quotes.v1", "quotes": [{"text": "先把问题写下来再动手做就不会乱", "seq": 1, "speaker_role": "guest", "theme": "方法", "reason": "步骤清晰，读者可以照着做。"}]}

说明：口语填充词可以去掉；含占位符的句子不入选。

### 示例 3

输入转写稿（节选）：
{"seq": 1, "speaker_role": "host", "timestamp": "00:02:10", "text": "这个项目一共投入了300万元资金"}
{"seq": 2, "speaker_role": "host", "timestamp": "00:02:40", "text": "回头看那次失败教会我先验证再投入"}

输出：
{"episode_id": "E00", "prompt_version": "ip.quotes.v1", "quotes": [{"text": "回头看那次失败教会我先验证再投入", "seq": 2, "speaker_role": "host", "theme": "反思", "reason": "有教训有转折，值得反复读。"}]}

说明：含金额数字的句子不入选。
