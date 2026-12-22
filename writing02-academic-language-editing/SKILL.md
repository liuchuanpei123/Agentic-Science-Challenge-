---
name: academic-minimal-editor
description: >-
  Sentence-level minimal-edit academic language polishing with a deterministic
  semantic-preservation guard. Use when a task provides a manuscript/draft
  (English or Chinese, plain text/Markdown/LaTeX) and asks for academic language
  editing, proofreading, terminology unification, register/tone correction, or
  Chinese-to-English polishing. Delivers the fully edited text PLUS a
  per-sentence edit table (original, edited, type, reason) and runs rule-based
  guards that reject edits changing numbers/units, citations, figure/table
  references, hedging strength, negation scope, or glossary-terminology
  consistency. Do not use for translation from scratch, content generation,
  or pure content questions that require no rewriting.
---

# academic-minimal-editor — 逐句最小编辑 + 语义守恒守卫的学术润色技能

## 1. 用途与适用条件

对学术稿件做**可核验的语言润色**：交付"润色后的完整文本 + 逐句修改说明"，
并用确定性脚本守卫"没改坏"这条底线。

- 适用：期刊论文/摘要/基金申请书/审稿回复/学位论文的语言编辑、校对、
  术语统一、语气语域修正、中译英润色（输入为纯文本、Markdown 或 LaTeX 片段）。
- 不适用：从零生成内容、整段重写式"深度改写"、不需要改写的纯内容问答
  （此时只回答，不改文）。

## 2. 依赖与安装

- Python 3.9+，**无任何第三方依赖**（纯标准库），离线确定性运行。
- 不需要模型 API；改写由 harness 模型完成，本 Skill 提供流程、守卫与交付格式。

## 3. 调用方式

平台案例（案例输入在 `/input/case.json`，稿件为其指向的文本文件）：

```bash
# 步骤 1：分句（产出带定位的句子清单）
python scripts/sent_split.py --input <原稿> --jsonl /app/work/sents.jsonl

# 步骤 2：逐句最小编辑（由 Agent 按第 4 节流程完成，产出 edits.jsonl）

# 步骤 3：守卫与组装（产出 /app/output/result.json、edits.md、fact_map.json）
python scripts/build_result.py --case /input/case.json \
    --original <原稿> --edited <改稿> --edits /app/work/edits.jsonl \
    [--glossary <术语表.tsv>] --out /app/output

# 步骤 4：交付前自检（六项，须无 FAIL 才可交付）
python scripts/self_check.py --case /input/case.json \
    --original <原稿> --edited <改稿> --edits /app/work/edits.jsonl \
    [--glossary <术语表.tsv>] --out /app/output
```

单点工具也可独立使用：

```bash
python scripts/preservation.py --original old.md --edited new.md          # 文档级守卫
python scripts/preservation.py --original s1.txt --edited s2.txt --sentence-pair  # 句级守卫
python scripts/glossary.py --input draft.md --glossary terms.tsv          # 术语一致性扫描
```

## 4. Agent 工作流程（加载本 Skill 后如何润色一份稿子）

1. **读清约束**：从 case.json 读取受众、目标文体（journal/thesis/grant/review
   response）、术语表（若提供）。术语表缺失时先从稿件中提取高频术语建立
   初稿表（canonical/allowed/forbidden 三列，格式见 `resources/glossary_template.tsv`），
   并把它记入 `uncertainty`（"术语表为自动初稿，需作者确认"）。
2. **分句**：`sent_split.py`（LaTeX 引用、数学、缩写不切断，每句带 start/end 偏移）。
3. **逐句最小编辑**（核心纪律）：
   - 只改确有问题的句子；每句先判定错误类型（`grammar/punctuation/terminology/
     tone_register/clarity/structure/translation/other`）；
   - **最小编辑**：能改词不改句、能改句不改段；禁止整段重写；
   - 逐条写入 `/app/work/edits.jsonl`，每行
     `{"sentence_index": i, "original": "...", "edited": "...", "type": "...",
       "reason": "具体到第三方可判断的理由", "style_rule": "resources/style_guide.md 条目"}`；
   - 理由禁止空话（"improved readability" 不合格）。
4. **守卫回扫**：`preservation.py` 自动比对数字/单位/引用/图表指向/限定词/否定；
   `glossary.py` 扫术语漂移与缩写首现。有任何 high 级违规 → 修正编辑后重跑，
   **不得带着违规交付**；确属作者原意必须改的（如数据勘误），单独列入
   `uncertainty` 并标注 needs_human_review。
5. **组装交付**：`build_result.py` 生成 result.json（含 output_contract 回显）、
   `edits.md`（对照表）、`fact_map.json`（改文中全部事实载体及位置）。
6. **自检**：`self_check.py` 六项（schema/对齐/重建/保真/术语/确定性）
   无 FAIL 才算完成；有 WARN 必须在 result 的 `uncertainty` 中解释。

## 5. 禁止清单（编辑时不可触碰，脚本会逐项核查）

1. 数字、单位、百分比、区间不得增删改（`11.3 K`、`4,120`、`30%`、`3–5 nm` 原样）。
2. 引用不得增删改写：`\cite{...}`、`[n]`、`(Smith et al., 2020)` 原样保留。
3. 图表指向不得改变：Figure 2b、Table 1、Eq. (5)、图 3、表 2。
4. 限定强度守恒：suggest/show/prove/may 四级词表内，单句最大限定级别不得升/降；
   文档级限定词增删一律报 high。
5. 否定范围不变：not/no/never/未/不 的数量与辖域。
6. 不引入材料外事实；不改实验结论的方向与强度。
7. 每处修改必须给出原文、改文、类型、理由（缺一即 edits_schema FAIL）。

## 6. 输出结构（result.json）

```jsonc
{
  "case_id": "...", "schema": "writing02.edit/v1",
  "status": "success | partial",
  "edited_text": "润色后的完整稿件",
  "edits": [{"sentence_index": 3, "original": "...", "edited": "...",
             "type": "grammar", "reason": "主谓一致 set→achieves；引用原样保留"}],
  "edit_summary": {"total": 5, "by_type": {"grammar": 4, "terminology": 1}},
  "fact_source_map": {
    "protected_tokens": {"numbers_with_units": [...], "citations": [...],
                          "float_references": [...], "urls_dois": [...]},
    "per_edit_preservation_flags": [],
    "document_level_flags": []
  },
  "glossary_report": {"issues_before": [...], "issues_after": [...], "fixed_count": 3},
  "uncertainty": [{"kind": "hedging_words_changed", "severity": "high",
                    "needs_human_review": true, "detail": {...}}],
  "output_contract": {"<field>": {"description": "...", "value": ...}}
}
```

`status` 规则：存在任何 high 级守卫违规 → `partial`，且违规必须同时出现在
`uncertainty`（needs_human_review=true）；无违规且有修改 → `success`。

## 7. 异常处理

| 情况 | 处置 |
|---|---|
| 目标文体不明 | 按"期刊论文正文+摘要"默认语域处理，并在 uncertainty 标注 "register_assumed" |
| 无术语表 | 自动建术语表初稿（标注待作者确认）；仍执行缩写首现检查 |
| 术语表内部冲突（同一写法既允许又禁止） | glossary.py 报 glossary_conflict，不改写该术语，列入 uncertainty |
| 中英/中日混排 | 分句器支持中文句读；润色按对应语言规则，跨语言不改语义 |
| 超长稿件 | 按节分批处理，每批独立跑守卫与自检，最后合并 edits.jsonl |
| 改文与 edits.jsonl 不一致 | self_check 的 reconstruction 项会 FAIL（<0.95），必须回改 |
| 公式/引用混杂的 LaTeX | 分句保护 `$...$`、`\[...\]`、`\cite{}` 不切断；守卫将 `\cite` 列为保护对象 |
| 编辑导致重复润色 | 全流程确定性：同一输入重复运行产出字节一致（自检第 6 项验证），不漂移 |

## 8. 限制

- 守卫是规则级（词表+正则），不是语义级：它能拦住"数字变了/引用没了/限定词
  升降级"，不能证明改写在人类语义上完全等价——所以高危改动一律转人工确认。
- 限定词词表为通用学术英语/中文高频词（约 60 词），学科特殊表述需扩充词表
  （格式见 `resources/glossary_template.tsv` 同目录约定，词表在
  `preservation.py` 的 HEDGES 中，可按需扩展）。
- 分句器不解析 LaTeX 宏环境嵌套（如 align 环境按整块保护处理）。
- 不做拼写检查以外的语法生成：改写质量取决于 harness 模型；本 Skill 的是
  流程、纪律与守卫。

## 9. 文件清单

```
SKILL.md                     本文件
README.md                    使用与方法说明
resources/style_guide.md     语域与最小编辑风格指南（禁止清单+体裁速查）
resources/glossary_template.tsv  术语表模板（含示例与冲突演示）
scripts/sent_split.py        中英 LaTeX 感知分句器（带偏移定位）
scripts/preservation.py      语义守恒守卫（数字/引用/图表/限定词/否定）
scripts/glossary.py          术语一致性扫描（禁用变体/缩写首现/漂移/内部冲突）
scripts/build_result.py      结果组装（result.json / edits.md / fact_map.json）
scripts/self_check.py        六项自检（schema/对齐/重建/保真/术语/确定性）
examples/make_sample.py      生成含植入错误的样例（好/坏两种改稿）
examples/example_output.json 示例输出（标注 EXAMPLE）
```
