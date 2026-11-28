# clawhunt-2307-quote-prompt

ClawHunt #2307（S5-IP-016）样品：会员空间平台 · 金句候选抽取提示词与逐字引用约束。

## 内容

- `prompts/ip.quotes.v1.md`：金句候选抽取提示词，版本 `ip.quotes.v1`，含变量声明（episode_id、transcript、max_quotes）、严格渲染规则与 3 条虚构 few-shot 示例。
- `src/prompt_loader.py`：模板加载、变量声明、严格渲染（缺失或未声明的变量一律报错）。
- `src/extractor.py`：按提示词规则抽取候选的确定性参考实现（角色过滤、占位符过滤、金额过滤、隐私/商业数据排除、去填充词、12–40 字、5–10 条、按适合程度排序）。去填充词只按位置删（句首、句尾、独立填充词；句中作步骤连接词的“然后”等保留），且所有填充词删除前都过统一保守的独立词边界检查，默认保留原文（M21）：句首只在后接为空、标点、空格或另一填充词时才可删，后接任何内容词（步骤语义词先/再/就/开始/进入/下一步等、代词、指示词、动词、名词）一律保留（“然后先把……”的“然后”不得删，“然后进入下一阶段”的“然后”有步骤语义不得删）；句尾只有前面是标点、空格、另一填充词或是纯语气词（嗯、啊、呃）时才可删（“我说的就是那个”的“那个”不得删）；句中只有被标点夹住的才可删，后接名词时保留。M13/M18 的从句开头词白名单已删除，不再用于删除判定。隐私/商业数据排除按 `EXCLUSION_RULES` 规则表执行（占位符、金额、隐私标记、商业标记四类，命中即排除）；候选不足 5 条时直接报错，不放宽任何安全规则去凑数。
- `src/schema.py`：输出 JSON Schema 校验，实际执行 `schema/quotes.schema.json`（只用标准库解析并执行该文件：type、required、additionalProperties、长度、enum、const、条数均由 schema 文件驱动；改 schema 文件即改校验行为）。手写校验器已删除，不再作为校验依据。
- `src/quote_guard.py`：逐字引用守卫——每条候选必须等于其 seq 对应分段去掉口语填充词后的原文，seq 与 speaker_role 必须与出处一致；不符拒收。守卫还重新检查原始分段：含占位符、金额或敏感标记的来源分段一律拦截，即使候选逐字与原文一致。
- `data/episode-01.json` ~ `data/episode-05.json`：5 期虚构转写稿，每期 12 条分段（7 条合格、1 条占位符、1 条听众、1 条金额、1 条过短、1 条过长）。
- `tests/test_quotes.py`：pytest 测试，覆盖 4 条验收标准与逐字引用约束。
- `scripts/mutation_check.py`：变异自证，9 个变异须全部被对应检查抓住。
- `scripts/check_quotes.py`：引用守卫脚本（逐字比对 + 伪造引用负控）。

## 运行

```bash
bash setup.sh
```

一键复跑：1/4 pytest、2/4 变异自证、3/4 引用守卫、4/4 MANIFEST 核验，全过输出 `SELFTEST: PASS`。

单项运行：

```bash
python3 -m pytest -q tests/
python3 scripts/mutation_check.py
python3 scripts/check_quotes.py
```

## 实测结果（2026-11-28 返工后）

- pytest：98 passed，见 `evidence/pytest-20261128.log`。
- 变异自证：`MUTATION CHECK: PASS`，9/9 变异均被对应检查抓住（含 M9：白名单删法改回时 M21 测试抓住误删），见 `evidence/mutation-check-20261128.log`。
- 引用守卫：`QUOTE GUARD CHECK: PASS`，5 期共 35 条候选逐字核对通过，伪造引用负控与占位符/金额/敏感标记三类来源复查负控均被拦截，见 `evidence/quote-guard-20261128.log`。
- 一键复跑：`SELFTEST: PASS`。

## 生产接线点

- 本样品的抽取逻辑是确定性参考实现；生产调用大模型时提示词文件不变，输出仍须过同一套 schema 校验与引用守卫，大模型输出不直接采信。
- 调用前经统一脱敏入口；输出作为 L1 草稿进入复核队列，由员工挑选，不得直接对外发送。
- 样品识别边界：隐私/商业数据排除只覆盖 `EXCLUSION_RULES` 列出的四类（占位符、金额、隐私标记、商业标记）；未覆盖的类型不在样品识别边界内，须走生产复核门禁人工复核，样品不得自行放宽或猜测。候选不足 5 条时样品直接报错，不放宽规则；生产上是否沿用该做法须核心团队确认。
- 脱敏占位符格式、金额判定口径、填充词表如有变化，只改 `src/extractor.py` 里的常量与正则，测试与变异自证同步更新。

## 数据与保密

全部数据虚构，不含真实个人信息、企业信息与客户名称。AI 不计算金额。
