# Agentic Science Challenge 参赛作品

本仓库存放 [Agentic Science Challenge](https://play.bohrium.com)（科学领航大师赛 / Playground）的参赛作品。

## 作品目录

| 目录 | 题目 | 说明 | 成绩 |
|---|---|---|---|
| [reading01-pdf-parsing/](./reading01-pdf-parsing/) | Reading 01 · Research PDF Parsing（文献文档解析：科研阅读） | sci-pdf-layout-parser：版面感知的科研 PDF 解析 Skill，双栏阅读顺序、表格/图/公式/参考文献结构化提取，每个输出单元带 page+bbox 证据锚点 | attempt 173715，66.33/100 |
| [writing02-academic-language-editing/](./writing02-academic-language-editing/) | Writing 02 · Academic Language Editing（学术语言润色） | academic-minimal-editor：逐句最小编辑 + 确定性语义守恒守卫（数字/引用/图表指向/限定词/否定逐项保真）+ 术语表驱动全篇一致性 | 已提交 |
| [drawing05-curve-digitize/](./drawing05-curve-digitize/) | 科研绘图·曲线图片的数据恢复与可编辑重绘（S05） | curvedigitize-svg：确定性像素→数值标定（线性/对数/比例轴）+ 按申报颜色分系列提取 + 真矢量 SVG 重绘（文字可编辑、无位图嵌入） | 已提交 |
| [drawing06-export-preflight/](./drawing06-export-preflight/) | 科研绘图·规范导出与文件检查（S06） | artwork-export-preflight：按期刊要求导出 TIFF/PDF/EPS（尺寸/线宽/透明度拼合/字体嵌入或转曲/位图 dpi），preflight 全部量测自实际导出文件 | 已提交 |

## 四个作品的共同设计

- **模型做事、规则把关**：确定性脚本管线完成解析、编辑、提取或导出，另一条规则通道验证"没改坏/提得全/画得对/导得合规"；
- **每处产出可回溯**：Reading 01 带 page+bbox 锚点，Writing 02 带逐句四要素修改表，Drawing 05 带像素↔数值标定映射，Drawing 06 预检 required/measured/pass 全部来自对真实文件的量测；
- **诚实性优先**：读不出/不确定/未达标的项如实报告（uncertainty / pass=false），绝不猜测补齐、绝不抄配置当实测。

各目录内含 SKILL.md、README.md（使用说明）、scripts 或入口脚本、examples/，均可本地复现。

## 声明

- 仓库内容与 Playground 平台提交包一致（各题 attempt 号见目录内 SUBMISSION.md）。
- 不含任何账号凭证、API Key 或平台案例的预制答案。
