# SUBMISSION — Reading 01 · Research PDF Parsing（文献文档解析：科研阅读）

作品：**sci-pdf-layout-parser** —— 版面感知的科研 PDF 解析 Skill（v1.0.0）

## 好任务（这道题解决什么真实问题）

科研 PDF 是文献问答、翻译、知识提取的入口，但朴素文本提取在双栏论文上会**串栏**
（右栏文字接到左栏句子后面）、把页眉页脚混进正文、把表格拍平成一行乱文、
丢掉上下标——下游任何“读文献”的 Agent 都会读到拼接错误的句子。
本题要求“回答问题，也给出依据”：答案不仅要对，还要能**回到原文页码与区块**。
这是一个高频、输入输出明确、且可以直接被复用的基础能力：只要版面解析可靠，
问答、翻译、知识结构化才谈得上忠实。

## 好作品（方案怎么用，关键流程、输入输出和适用条件）

- **是什么**：一个可被 Agent 调用的 Skill（`SKILL.md` + 三个 Python 脚本），
  把科研 PDF 解析成结构化 JSON / Markdown，每个输出单元（段落/章节/表格/图/公式/引用）
  都带 `page + bbox` 证据锚点。
- **怎么用**：
  - 平台案例：`python scripts/run_case.py --input /input/case.json --out /app/output`，
    自动定位案例 PDF、提取问题、产出 `result.json`（含 `case_id`、status、
    摘录式问答+证据、uncertainty）；
  - 单文件：`python scripts/parse_pdf.py paper.pdf --out out/`；
  - 交付前自查：`python scripts/self_check.py --pdf paper.pdf`（六项检查，须全 PASS）。
- **关键流程**：页眉页脚剔除（跨页重复+模式规则）→ 窄行 x 覆盖直方图检测栏间沟
  （低覆盖阈值滤掉居中作者行/页码的桥接，栏份额校验防误切）→ 跨栏元素切 band、
  band 内先左栏后右栏按 y 排序、通栏元素按真实位置嵌入 → 行距/缩进分段（连字符合并，
  上下标保留为 `^{}`/`_{}`）→ 编号深度+字号建章节树 → 表格（`find_tables`，单元格文字
  不再流入正文）/图（位图+矢量簇）/公式（`(N)` 编号）/引用（`[n]` 切分）提取，
  题注就近挂接并合并续行。
- **适用条件**：带文字层的英文/中文科研 PDF（单栏或 ≤4 栏）。扫描页、加密文件、
  乱码字体**如实报告**（status=partial/failed + uncertainty 列表），绝不猜测补齐；
  本技能不做 OCR。
- **依赖**：pymupdf（首选）或 pdfplumber（备选），二者皆缺则拒绝输出。

## 好效果（有无对比，效果如何）

在自带合成样例（`examples/make_sample.py` 生成：双栏正文、通栏标题/摘要、页眉页脚、
规则表格、矢量图+题注、编号公式、参考文献、一页无文字层）上的可核验结果：

- **阅读顺序**：左栏 Introduction→Methods→2.1→Results（含表/图）→右栏 Discussion→
  References，无串栏；朴素 `pdftotext -layout` 类提取会得到左右交错文本。
- **页眉页脚**：`Journal of Synthetic Layout Tests 12 (2026) 1-6`、`Preprint - not for citation`、
  页码全部剔除，不残留进正文。
- **表格**：4×4 规则表格完整还原（行列/单元格归属正确），单元格文字不再混入正文段落；
  题注 `Table 1. Synthetic control parameters...` 完整（含续行）挂接到表。
- **公式**：`y = a^{2} sin(t) + e, (1)` 独立成段，上标保留为 `^{2}`，编号可检索。
- **诚实性**：无文字层的第 3 页不产出任何正文，`uncertainty` 记
  `pages_without_text_layer:[3]`，status=partial——对照“看起来像全文”的输出，
  这是本题“核得回”要求的直接体现。
- **可核验/可复现**：`self_check.py` 六项全 PASS——schema 完整、125 个块锚点全部
  在页面范围内、19 个双栏段落零跨栏、原始行零丢失（round-trip 校验）、表格规整、
  两次运行 `result.json` 字节一致（确定性）。
- **问答依据**：对样例问题“What are the synthetic control parameters in Table 1?”，
  返回表格本体作为证据（page 1 + bbox + 逐格引用），答案为原文摘录并明确标注
  `answer_type: extractive`，不做改写推断。

对比说明：以上为开发者本机对合成样例的实测记录（命令与输出见
`examples/example_output.json`，标注为 EXAMPLE）。平台固定案例的增益以平台
“基础 Agent vs 加载 Skill Agent”白板对照为准，本提交不预设任何正式案例结果。

## 提交材料清单

```
SKILL.md                     Skill 本体（触发条件/调用/方法/异常/限制）
README.md                    使用与方法说明
scripts/parse_pdf.py         解析器主体
scripts/run_case.py          案例驱动入口
scripts/self_check.py        六项自检
examples/make_sample.py      合成样例生成器（文本脚本）
examples/example_output.json 示例输出（标注 EXAMPLE）
SUBMISSION.md                本文件
```

全部为 UTF-8 文本文件，无二进制、无凭证、无预制答案；未附 GitHub 链接（无公开仓库，放弃该项附加分）。
