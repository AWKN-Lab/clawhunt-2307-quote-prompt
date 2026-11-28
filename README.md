# clawhunt-2307-quote-prompt

ClawHunt #2307（S5-IP-016）样品：会员空间平台 · 金句候选抽取提示词与逐字引用约束。

## 内容

- `prompts/ip.quotes.v1.md`：金句候选抽取提示词，版本 `ip.quotes.v1`，含变量声明（episode_id、transcript、max_quotes）、严格渲染规则与 3 条虚构 few-shot 示例。
- `src/prompt_loader.py`：模板加载、变量声明、严格渲染（缺失或未声明的变量一律报错）。
- `src/extractor.py`：按提示词规则抽取候选的确定性参考实现（角色过滤、占位符过滤、金额过滤、去填充词、12–40 字、5–10 条、按适合程度排序）。
- `src/schema.py`：输出 JSON Schema 校验（手写校验器，零第三方依赖），对照 `schema/quotes.schema.json`。
- `src/quote_guard.py`：逐字引用守卫——每条候选必须等于其 seq 对应分段去掉口语填充词后的原文，seq 与 speaker_role 必须与出处一致；不符拒收。
- `data/episode-01.json` ~ `data/episode-05.json`：5 期虚构转写稿，每期 12 条分段（7 条合格、1 条占位符、1 条听众、1 条金额、1 条过短、1 条过长）。
- `tests/test_quotes.py`：pytest 测试，覆盖 4 条验收标准与逐字引用约束。
- `scripts/mutation_check.py`：变异自证，8 个变异须全部被对应检查抓住。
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

## 实测结果（2026-11-28）

- pytest：见 `evidence/pytest-20261128.log`。
- 变异自证：`MUTATION CHECK: PASS`，8/8 变异均被对应检查抓住，见 `evidence/mutation-check-20261128.log`。
- 引用守卫：`QUOTE GUARD CHECK: PASS`，5 期共 35 条候选逐字核对通过，伪造引用负控被拦截，见 `evidence/quote-guard-20261128.log`。
- 一键复跑：`SELFTEST: PASS`。

## 生产接线点

- 本样品的抽取逻辑是确定性参考实现；生产调用大模型时提示词文件不变，输出仍须过同一套 schema 校验与引用守卫，大模型输出不直接采信。
- 调用前经统一脱敏入口；输出作为 L1 草稿进入复核队列，由员工挑选，不得直接对外发送。
- 脱敏占位符格式、金额判定口径、填充词表如有变化，只改 `src/extractor.py` 里的常量与正则，测试与变异自证同步更新。

## 数据与保密

全部数据虚构，不含真实个人信息、企业信息与客户名称。AI 不计算金额。
