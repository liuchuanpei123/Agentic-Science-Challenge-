# 学术语域与最小编辑风格指南（style_guide.md）

本指南约束 `academic-minimal-editor` 的改写行为：**只做必要的最小编辑**，
不追求“更漂亮”，只追求“更对、更统一、更像同行写的”。每次编辑必须可归入
`build_result.py` 定义的修改类型之一，并给出理由。

## 修改类型（edit type，必须二选一标注）

| type | 含义 | 典型场景 |
|---|---|---|
| `grammar` | 语法硬错误：主谓一致、时态、冠词、介词、单复数、悬垂修饰 | "The samples was" → "The samples were" |
| `punctuation` | 标点与断句 | 逗号拼接句切分、中英文标点混排 |
| `terminology` | 术语统一（依据术语表/缩写首现规则） | "ML" → "machine learning (ML)" |
| `tone_register` | 语域与语气：去口语化、去绝对化、去宣传腔、人称规范 | "very huge" → "substantial"；"we prove" → "our results support" |
| `clarity` | 消歧、去冗余名词化、修正逻辑连接词滥用 | "in order to" → "to"；"due to the fact that" → "because" |
| `structure` | 句序/主语重心调整（不改事实） | 中译英时信息重心前移 |
| `translation` | 中译英直译腔修正（仅双语任务） | “进行研究” → "we studied" |
| `other` | 以上都不是（须在 reason 里说明） | 罕用 |

## 禁止清单（出现即为违规）

1. **不得改变任何数字、单位、百分比、区间**（`preservation.py` 会逐项比对）。
2. **不得增删/改写引用编号**：`\cite{...}`、`[n]`、`(Author, Year)` 必须原样保留。
3. **不得改变图表指向**：Figure 3a、Table 2、Eq. (5)、图 3、表 2 等原样保留。
4. **不得改变限定强度**：
   - 弱化禁：suggest→show、may→does、possible→significant（含中文“可能→表明”等）；
   - 加强禁：show→suggest、显著→可能。
   - 判定依据 `preservation.py` 内置的四级限定词词表（4 证明/3 显示/2 提示/1 可能）。
5. **不得改变否定范围**：not/no/never/未/不 的数量与辖域必须不变。
6. **不得增删材料外事实**：改写不能引入原文没有的参数、结论、文献。
7. **不得整段重写**：每处修改以句子为单位，能改词不改句。

## 语域速查

| 体裁 | 人称 | 时态基调 | 语气红线 |
|---|---|---|---|
| 期刊论文（方法/结果） | we（或被动） | 方法过去时、结果过去/现在时 | 禁宣传腔（novel、remarkable 慎用）、禁绝对化（never/always/obvious） |
| 英文摘要 | 少用 we，可用 this study/we presents 谨慎 | 结果现在/过去时 | 不留 "will be discussed" 之类的占位话 |
| 基金申请书 | we/our project | 一般现在时（愿景）+将来计划 | 允许前瞻性，但不得写 "guarantee" 式承诺 |
| 审稿回复 | we（礼貌坚定） | 过去时叙述修改 | 禁辩解腔、禁 "obviously the reviewer is wrong" |
| 学位论文 | 避免 you/one 泛指 | 同期刊论文 | 禁口语（a lot of、kind of、get） |

## 中译英直译腔修正清单

- 进行/开展 + 名词 → 直接动词：carry out an investigation into → investigate
- 被动滥用 → 主语前置：It was found that X promoted Y → X promoted Y
- 逻辑连接词滥用：On the one hand…on the other hand（非对比时删除）
- “认为/据认为” 堆叠 → 单层 hedging：It is believed that it may suggest → suggests

## 每处修改的交付格式（edits.jsonl 每行）

```json
{"sentence_index": 7, "original": "…", "edited": "…",
 "type": "grammar", "reason": "主谓一致：samples 与 were", "style_rule": "禁止清单 §1"}
```

`reason` 必须写到第三方能独立判断“该不该改”；禁止"improved readability"这类空话。
