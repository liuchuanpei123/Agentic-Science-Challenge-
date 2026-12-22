# academic-minimal-editor — 使用与方法说明

学术语言润色技能：**逐句最小编辑** + **确定性语义守恒守卫** + **术语表驱动全篇一致性**。
针对题目四问：改得对 / 说得像 / 没改坏 / 讲得清。

## 1. 解决什么问题

基础 Agent 润色学术稿件时的三类高发事故：

1. **整段重写**：限定词消失（suggest 变 show）、否定被抹掉、结论被悄悄加强；
2. **事实漂移**：数字/单位/引用编号/图表指向在"顺手改写"中丢失或改变；
3. **术语漂移**：同一概念在引言与方法里写法不一、缩写未先定义。

本技能把"改句子"交给模型，把"验证没改坏"交给确定性脚本：每一处修改必须通过
守卫才能交付，每处修改都有原文/改文/类型/理由四要素，第三方可逐条复核。

## 2. 快速开始

```bash
# 依赖：无（纯 Python 标准库，3.9+）

# 1) 分句
python scripts/sent_split.py --input draft.md --jsonl sents.jsonl

# 2) 按 resources/style_guide.md 逐句编辑，写 edits.jsonl（每行一条，见下）

# 3) 组装 + 守卫
python scripts/build_result.py --case case.json --original draft.md \
    --edited draft_edited.md --edits edits.jsonl --glossary terms.tsv --out out/

# 4) 自检（无 FAIL 才可交付）
python scripts/self_check.py --case case.json --original draft.md \
    --edited draft_edited.md --edits edits.jsonl --glossary terms.tsv --out out/
```

`edits.jsonl` 每行格式：

```json
{"sentence_index": 4, "original": "The results indicate that the proposed descriptor set achieve ...",
 "edited": "The results indicate that the proposed descriptor set achieves ...",
 "type": "grammar", "reason": "主谓一致 set→achieves；11.3 K 与 \\cite{wang2021} 原样保留",
 "style_rule": "禁止清单 §1/§2"}
```

最小调用示例见 `examples/`：`make_sample.py` 生成一份带植入错误的英文摘要
（主谓一致 ×5、术语连字符变体、缩写未定义、以及一份"坏改稿"：删引用、
改图表指向、加强限定词、去否定），`example_output.json` 展示好/坏两条完整
管线的真实输出（**标注 EXAMPLE，示意用途**）。

## 3. 守卫规则（preservation.py）

| 检查 | 级别 | 说明 |
|---|---|---|
| numbers_with_units 变化 | high | 数字+单位/百分比/区间多重集比对（支持 SI 常用单位、`4,120` 千分位、`3–5` 区间） |
| citations 变化 | high | `\cite{}`、`[n]`、`(Author, Year)` 多重集比对 |
| float_references 变化 | high | Figure 2b / Table 1 / Eq. (5) / 图 3 等图表指向比对 |
| urls/dois 变化 | high | URL、DOI 原样 |
| hedging 强度变化（句级） | high(Δ≥2)/medium | 四级限定词表（4 证明 / 3 显示 / 2 提示 / 1 可能），取句内最大级别比对，词干匹配屈折形式 |
| hedging 词增删（文档级） | high | 任何限定词的增删都暴露（support→demonstrate 这类换词无处遁形） |
| negation 范围变化 | high | not/no/never/未/不 计数与辖域 |
| 全称量词变化 | medium | all/none/most/some/全部/多数 |

## 4. 术语扫描（glossary.py）

- 术语表 TSV：`canonical<TAB>allowed<TAB>forbidden<TAB>zh<TAB>note`；
- 检查：禁用变体命中（带偏移与修复建议）、缩写首现纪律
  （"machine learning (ML)" 先于裸用 ML，定义处不算违规）、
  允许形式漂移（仅统计全称形式，已定义缩写与全称共存不算漂移）、
  术语表内部冲突（同一写法既允许又禁止 → 报错不改写）；
- 提供前后对比：`issues_before` → `issues_after` + `fixed_count`，
  佐证"使用增益"。

## 5. 六项自检（self_check.py，交付标准）

| 检查 | 判定 |
|---|---|
| edits_schema | 每条编辑五字段齐全、type 合法、reason 非空 |
| alignment | 每条 edit.original 空白不敏感匹配回原稿（折行不断对齐） |
| reconstruction | 把 edits 逐条套回原稿能重建改稿（相似度 ≥0.95），防止"改稿里藏着 edits.jsonl 之外的改动" |
| preservation | 文档级守卫重跑，任何 high 级违规 = FAIL |
| glossary | 改稿术语扫描的全部问题都已列入 result.uncertainty |
| determinism | 组装两次 result.json 字节一致 |

## 6. 方法要点

- **最小编辑原则**：以句为编辑单位，错误类型先判类再动手；禁止整段重写。
- **改写与守卫双通道**：模型通道产出编辑，规则通道验证保真——两个通道独立，
  守卫不信任模型，模型不能绕过守卫。
- **屈折鲁棒的限定词匹配**：suggest→suggests 的语法修正不会误报为"限定词
  变化"（词干+屈折后缀匹配），而 support→demonstrate 的换词必被文档级
  检查抓住。
- **可复核交付**：edits.md 对照表 + fact_map.json（改文中全部事实载体位置）
  + uncertainty（需人工确认项，含句子定位）。

## 7. 适用与限制

适用：中英文学术文本（纯文本/Markdown/LaTeX 片段）的润色、校对、术语统一；
体裁覆盖期刊论文、摘要、基金申请书、审稿回复、学位论文（语域速查见
style_guide.md）。

限制：守卫是规则级而非语义级，不能替代人工语义审读——所以一切 high 级
改动强制转人工确认；限定词表为通用学术高频词，学科特殊表述需扩充；
分句器按整块保护 LaTeX 显示环境。

## 8. 版本

- v1.0.0；schema `writing02.edit/v1`；Python ≥3.9，零第三方依赖。
