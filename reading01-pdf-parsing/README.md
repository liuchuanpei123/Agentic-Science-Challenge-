# sci-pdf-layout-parser — 使用与方法说明

科研 PDF 的版面感知解析器：把论文解析成结构化、可回溯原文的 JSON/Markdown，
专为“文献文档解析：科研阅读——回答问题，也给出依据”场景设计。

## 1. 解决什么问题

双栏论文用朴素文本提取会**串栏**（右栏接到左栏句子后面）、把页眉页脚混进正文、
丢表格结构、无法回答“这个结论在第几页哪里”。本技能用版面分析解决这四件事：

- **提得全**：正文/题注/参考文献逐行提取，自检脚本验证原始行零丢失；
- **排得对**：栏间沟检测 + band 切分 + 栏内自上而下，跨栏元素保位；
- **拆得清**：章节层级（编号深度+字号）、表格行列、公式上下标（`^{}`/`_{}`）；
- **核得回**：每个输出单元带 `page + bbox + confidence`，读不出的如实标注。

## 2. 快速开始

```bash
# 依赖（任装其一即可运行，两者都装最稳）
pip install pymupdf        # 首选
pip install pdfplumber     # 备选

# 1) 解析单个 PDF
python scripts/parse_pdf.py paper.pdf --out out/
#    -> out/result.json  out/document.md  out/blocks.jsonl

# 2) 平台案例模式（评测环境入口）
python scripts/run_case.py --input /input/case.json --out /app/output

# 3) 自检（交付前必须全 PASS）
python scripts/self_check.py --pdf paper.pdf
```

最小调用示例见 `examples/`：`make_sample.py` 生成一个含双栏、通栏摘要、
表格、矢量图、编号公式、参考文献、以及一页“无文字层”的合成 PDF；
`example_output.json` 是对它的真实解析输出（**标注为 EXAMPLE，示意用途**）。

## 3. 输入输出

输入：一个 PDF（`parse_pdf.py`），或 `case.json`（含 PDF 路径与问题列表，
字段名兼容 `pdf/file/material/question/questions/query` 等）。

输出（`--out` 目录）：

| 文件 | 内容 |
|---|---|
| `result.json` | 完整结构化结果：document（title/authors/abstract/sections/tables/figures/formulas/references）+ qa（摘录式问答与证据）+ reading_order + uncertainty + stats |
| `document.md` | 人类可读全文，每段带 `<sup>p.页码 x,y</sup>` 锚点，表格渲染为 Markdown |
| `blocks.jsonl` | 逐块明细（line/table/figure/table_text/margin_text），便于逐条核验 |

坐标口径：`page` 为 1 基页码；`bbox` 为 PDF 点（左上原点），`[x0, y0, x1, y1]`。

## 4. 关键方法

1. **行提取**（pymupdf `get_text("dict")`；备选 pdfplumber 词聚合）：保留字号、粗体、
   行 bbox、上下标（基线偏移 + 字号比 <0.85 判上下标，包裹为 `^{}`/`_{}`）、旋转行。
2. **页眉页脚剔除**：顶/底 6% 带内的行，满足跨页重复（≥2 页或 35% 页）、
   期刊/Preprint/DOI/卷期模式、纯页码（数字归一为 `#`）任一条即剔除。
3. **栏检测**：仅用窄行（<60% 页宽）建 x 覆盖直方图；覆盖度 < max(2, 25% 中位) 的
   连续空白带（宽 ≥12pt，位于页面 18%–82%）为栏间沟；切分后每栏需 ≥10% 窄行份额，
   否则放弃该切分。≤4 栏，超过则回退单栏并报告。
4. **阅读顺序**：跨栏宽行作为 band 边界；band 内 (栏号, y) 排序；跨栏元素按 y 嵌入；
   跨栏块 y 范围内的窄行（如通栏摘要的短尾行）归入通栏区，避免段落撕裂。
5. **段落拼装**：同区连续行按行距（>1.35×行高）与缩进（行首右移 >7pt）分段，
   连字符合并，行内空白归一。
6. **章节树**：编号（`1`/`2.1`）深度 + 别名词表（Abstract/Methods/References…）+ 字号分层。
7. **表格/图/公式/引用**：`find_tables` 提表格（单元格文字不再流入正文）；
   位图 + 矢量簇判图；`... (N)` 结尾且含 `=`/数学符号的行判公式；
   References 节内按 `[n]` 切分条目。题注按同页就近（<90pt）挂接并合并续行。
8. **诚实性设计**：全流程无任何“补内容”分支——无文字层页报 `scanned_pages`、
   乱码计 `text_coverage`、加密报 failed；两次运行输出字节一致（自检第 6 项验证）。

## 5. 自查方法（交付标准）

`self_check.py` 六项：schema 键齐全 / 锚点在页面范围内 / 多栏段落不跨栏 /
原始行零丢失 / 表格行列规整且空格率 <40% / 确定性（字节一致）。
全部 PASS 才可交付；WARN 需在结果中说明原因。

## 6. 适用场景与限制

适用：双栏/单栏英文或中文论文、会议录；问答、翻译前结构化、表格数据提取。

限制（详见 SKILL.md 第 8 节）：不做 OCR（扫描页只报告）；段落跨页处断开不猜合并；
公式符号保真受提取器字体映射约束；题注挂接为就近启发式。

## 7. 版本

- 解析器 v1.0.0；schema `reading01.parse/v1`、`reading01.case/v1`。
- 依赖：pymupdf ≥1.23（开发验证于 1.28.7）或 pdfplumber ≥0.10；Python ≥3.9。
