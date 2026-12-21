# Agentic Science Challenge 参赛作品

本仓库存放 [Agentic Science Challenge](https://play.bohrium.com)（科学领航大师赛 / Playground）的参赛作品。

## 作品目录

| 目录 | 题目 | 说明 |
|---|---|---|
| [reading01-pdf-parsing/](./reading01-pdf-parsing/) | Reading 01 · Research PDF Parsing（文献文档解析：科研阅读） | sci-pdf-layout-parser：版面感知的科研 PDF 解析 Skill，双栏阅读顺序、表格/图/公式/参考文献结构化提取，每个输出单元带 page+bbox 证据锚点 |

## reading01-pdf-parsing 快速了解

- `SKILL.md`：技能本体（触发条件、调用方式、方法、异常处理、限制）
- `README.md`：使用与方法说明
- `SUBMISSION.md`：提交说明（好任务 / 好作品 / 好效果）
- `scripts/parse_pdf.py`：解析器主体（PyMuPDF 首选 / pdfplumber 备选，确定性输出）
- `scripts/run_case.py`：平台案例驱动（`/input/case.json` → `/app/output/result.json`）
- `scripts/self_check.py`：六项自检（schema / 锚点 / 栏纯度 / 完整性 / 表格 / 确定性）
- `examples/`：合成样例生成器与示例输出（标注为 EXAMPLE）

运行方式见 [reading01-pdf-parsing/README.md](./reading01-pdf-parsing/README.md)。

## 声明

- 仓库内容与 Playground 平台提交包（attempt 173676 及后续）一致。
- 不含任何账号凭证、API Key 或平台案例的预制答案。
