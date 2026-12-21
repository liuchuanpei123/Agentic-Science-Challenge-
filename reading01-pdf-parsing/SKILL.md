---
name: sci-pdf-layout-parser
description: >-
  Layout-aware parser for scientific PDFs. Use when a task provides a research
  paper as PDF and asks for full-text reading, parsing, structured extraction,
  question answering with citations, translation preparation, or knowledge
  structuring. Produces a structured document (sections, paragraphs, tables,
  figures, formulas, references) where every unit carries a page+bbox evidence
  anchor, plus an honest status and uncertainty list. Handles multi-column
  reading order, running headers/footers, spanning elements, table/figure
  caption linking, and reports (never guesses) scanned pages without a text
  layer. Do not use for already-extracted text files or non-PDF inputs.
---

# sci-pdf-layout-parser — 科研 PDF 版面感知解析技能

## 1. 用途与适用条件

把一份科研 PDF 忠实解析成**可核验的结构化结果**：

- 正文、章节层级、表格、图、公式、参考文献全部提取；
- 每个输出单元（段落/章节/表格/图/公式/引用条目）都带 `page`（1 基）+ `bbox [x0,y0,x1,y1]`（PDF 点坐标）证据锚点；
- 双栏/多栏按正确阅读顺序输出，不串栏、不把相邻段落拼成一句；
- 页眉页脚剔除；跨栏元素（标题、通栏摘要）保持在真实位置；
- 扫描页/无文字层/加密文件等无法解析的情况**如实报告**，绝不猜测补齐。

适用：科研论文 PDF 的阅读、问答（附原文依据）、翻译前处理、知识结构化、表格/数据提取。
不适用：非 PDF 输入；已经提取好的纯文本；需要理解图表科学含义的任务（本技能只做结构定位）。

## 2. 依赖与安装

- Python 3.9+。
- 首选引擎 `pymupdf`（`pip install pymupdf`）；备选引擎 `pdfplumber`（`pip install pdfplumber`）。
- 两个引擎都缺失时技能拒绝产出正文并报 failed，不会用“看起来像全文”的文本代替。
- 无其他第三方依赖；不联网；完全本地确定性运行（同一输入两次运行输出字节一致）。

## 3. 调用方式

### 3.1 平台案例（推荐入口）

案例输入位于 `/input/case.json`，输出写到 `/app/output`：

```bash
python scripts/run_case.py --input /input/case.json --out /app/output
# 结果: /app/output/result.json（含 case_id、status、result、evidence、uncertainty）
#       /app/output/document.md（带页码锚点的人类可读全文）
#       /app/output/blocks.jsonl（逐块明细）
```

`run_case.py` 会自动：定位案例 PDF（支持 `pdf`/`file`/`material` 等字段或扫描 `/input` 下
`*.pdf`）、提取案例问题（`question`/`questions`/`query` 等字段）、对每个问题做**摘录式**
检索作答（answer + evidence 引用，绝不改写推断）、回显 `output_contract` 要求的字段。

### 3.2 单文件解析

```bash
python scripts/parse_pdf.py <paper.pdf> --out <outdir>
# 生成 <outdir>/result.json、document.md、blocks.jsonl
```

### 3.3 自查

```bash
python scripts/self_check.py --pdf <paper.pdf>          # 人类可读报告
python scripts/self_check.py --pdf <paper.pdf> --json   # JSON 报告
```

六个检查：schema 完整性、锚点在页面范围内、多栏段落不跨栏、原始行零丢失（round-trip）、
表格行列规整、两次运行字节一致。任何 FAIL 都意味着本次结果不可信，必须先修复再交付。

## 4. Agent 工作流程（加载本 Skill 后如何做一道题）

1. 识别输入：读 `/input/case.json`（或用户给的 PDF + 问题），确认问题边界。
2. 运行 `run_case.py`，得到 `result.json`。
3. 回答问题只能引用 `result.json` 里存在的文本/表格/图注：
   - 关键结论必须给出 `page` + `bbox`（或段落定位），格式建议 `（第 N 页, [x0,y0,x1,y1]）`；
   - 表格结论引用 `document.tables[i].rows`，图引用 `document.figures[i].caption`。
4. 不确定处理（必须遵守）：
   - `uncertainty` 中的任何条目都要在答案中如实转述（例如“第 3 页无文字层，未解析”）；
   - 材料中未报告的内容写“原文未报告”，不得补写；
   - 无法判断就写“无法判断”并说明缺少哪类证据。
5. 运行状态：`status` 为 `success`/`partial`/`failed`；`partial` 必须说明缺了什么；
   `failed` 必须保留失败原因，供人工接管。
6. 交付前跑 `self_check.py`，全部 PASS（或仅有 WARN 且已说明）才可提交。

## 5. 输出结构（result.json）

```jsonc
{
  "case_id": "...",
  "schema": "reading01.case/v1",
  "status": "success | partial | failed",
  "input": {"pdf": "...", "questions": [...]},
  "result": {
    "document": {
      "title": "...", "authors": [...], "abstract": "...",
      "sections": [{"title": "...", "level": 1, "page": 1,
                    "paragraphs": [{"text": "...", "page": 1, "bbox": [x0,y0,x1,y1],
                                    "column": 0, "confidence": 1.0}]}],
      "tables": [{"id": "T1", "page": 1, "bbox": [...], "rows": [[...]],
                  "caption": "Table 1. ..."}],
      "figures": [{"id": "F1", "page": 1, "bbox": [...], "caption": "Figure 1. ..."}],
      "formulas": [{"label": "1", "text": "y = a^{2} sin(t) + e, (1)", "page": 1}],
      "references": [{"text": "[1] ...", "page": 2, "bbox": [...]}]
    },
    "qa": [{"question": "...", "answer": "...", "answer_type": "extractive（原文摘录...）",
             "evidence": [{"page": 1, "bbox": [...], "quote": "..."}]}],
    "reading_order": [{"page": 1, "columns": 2, "order": [...]}]
  },
  "evidence": {"anchors": [...], "locator_format": "page(1-based) + bbox[x0,y0,x1,y1] in PDF points"},
  "output_contract": {"<field>": {"description": "...", "value": ...}},
  "uncertainty": ["pages_without_text_layer:[3]"],
  "run": {...}, "changes": []
}
```

## 6. 方法要点（为什么能排对、核得回）

- **栏检测**：对“窄行”（宽度 < 60% 页宽）做 x 覆盖直方图，覆盖度低于阈值
  （max(2, 25% 中位覆盖)）的连续空白带即栏间沟；居中作者行、页码等低覆盖桥接不会闭合沟。
  栏区间还需通过“每栏至少 10% 窄行”的份额校验，防止稀疏页误切。
- **阅读顺序**：宽行（跨栏元素）把页面切成竖向 band；band 内先左栏后右栏、栏内自上而下；
  通栏元素本身按 y 位置嵌入序列；跨栏摘要的短尾行归入通栏区，不撕裂段落。
- **页眉页脚**：跨页重复（≥2 页或 35% 页数）+ 期刊/Preprint/DOI/卷期/页码模式 + 纯页码行，
  三条规则任一命中即剔除；只有 6% 顶/底带内的行才可能被剔除，正文安全。
- **段落拼装**：同栏内按行距（>1.35 倍行高即分段）、行首缩进（右移 >7pt）分段；
  行尾连字符合并；上下标以 `^{}`/`_{}` 保留。
- **表格/图**：表格用 PyMuPDF `find_tables`（备选 pdfplumber），单元格文字不再流入正文；
  图 = 位图区域 + 矢量簇；题注（`Figure N.`/`Table N.` 带标点）按同页就近原则挂接，题注续行合并。
- **诚实性**：无法读出的字符计入 `text_coverage`；无文字层页列入 `scanned_pages` 并把
  status 降为 partial；加密文件报 failed。没有一条规则会“发明”内容。

## 7. 异常处理

| 情况 | 行为 |
|---|---|
| 加密 PDF（无密码/密码错） | `failed` + 原因；提供 `--password` 或 `PDF_PASSWORD` 可重试 |
| 无文字层扫描页 | 该页不产出正文；`uncertainty` 记 `pages_without_text_layer:[页码]`；status=partial |
| pymupdf 缺失 | 自动尝试 pdfplumber；两者都缺则 failed，不输出伪文本 |
| 乱码字体（替换字符） | 计入覆盖率，`unreadable_characters_ratio` 如实报告 |
| >4 栏或栏检测不稳 | 回退单栏并记 `multi_column_gt3_detected_order_heuristic` |

## 8. 限制

- 段落在跨页处会断成两段（文本与锚点完整，合并不做猜测）。
- 公式保真依赖提取器对字体的映射：提取器给出的码点原样保留（含 `^{}`/`_{}`），
  无法映射的字符按不可读报告，不猜。
- OCR 不在本技能范围内：扫描页只报告，不识别。
- 题注挂接使用同页就近启发式，与浮动体距离 >90pt 时不强行挂接（记 caption=None）。

## 9. 文件清单

```
SKILL.md                     本文件：触发条件、调用方式、方法、异常、限制
README.md                    使用与方法说明（人类视角，含最小调用示例）
scripts/parse_pdf.py         解析器主体（pymupdf 首选 / pdfplumber 备选）
scripts/run_case.py           案例驱动（/input/case.json -> /app/output/result.json）
scripts/self_check.py         六项自检（schema/锚点/栏纯度/完整性/表格/确定性）
examples/make_sample.py       生成合成双栏样例 PDF（文本脚本，不附二进制）
examples/example_output.json  最小调用示例输出（标注为 EXAMPLE，非正式案例结果）
```
