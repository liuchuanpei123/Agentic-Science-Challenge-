# Agentic Science Challenge 参赛作品

本仓库存放 [Agentic Science Challenge](https://play.bohrium.com)（科学领航大师赛 / Playground）的参赛作品。

## 作品目录

| 目录 | 题目 | 说明 | 成绩 |
|---|---|---|---|
| [reading01-pdf-parsing/](./reading01-pdf-parsing/) | Reading 01 · Research PDF Parsing（文献文档解析：科研阅读） | sci-pdf-layout-parser：版面感知的科研 PDF 解析 Skill，双栏阅读顺序、表格/图/公式/参考文献结构化提取，每个输出单元带 page+bbox 证据锚点 | attempt 173715，66.33/100 |
| [writing02-academic-language-editing/](./writing02-academic-language-editing/) | Writing 02 · Academic Language Editing（学术语言润色） | academic-minimal-editor：逐句最小编辑 + 确定性语义守恒守卫（数字/引用/图表指向/限定词/否定逐项保真）+ 术语表驱动全篇一致性 | 已提交 |

## 两个作品的共同设计

- **改写/解析与守卫双通道**：模型通道做事，规则通道（纯标准库、确定性、字节级可复现）验证"没改坏/提得全"；
- **每处产出可回溯**：Reading 01 带 page+bbox 锚点，Writing 02 带逐句原文/改文/类型/理由四要素 + 事实映射；
- **诚实性优先**：读不出/不确定/需人工确认的内容如实报告，绝不猜测补齐。

各目录内含 SKILL.md、README.md（使用说明）、scripts/、examples/，均可在本地零依赖复现。

## 声明

- 仓库内容与 Playground 平台提交包一致（Reading 01: attempt 173715；Writing 02: 见提交记录）。
- 不含任何账号凭证、API Key 或平台案例的预制答案。
