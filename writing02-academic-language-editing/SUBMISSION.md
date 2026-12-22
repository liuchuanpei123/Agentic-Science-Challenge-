# SUBMISSION — Writing 02 · Academic Language Editing（学术语言润色）

作品：**academic-minimal-editor** —— 逐句最小编辑 + 确定性语义守恒守卫（v1.0.0）

## 好任务（这道题解决什么真实问题）

学术润色的最大风险不是"改得不够漂亮"，而是"改坏了没人发现"：基础 Agent
润色时经常整段重写，限定词悄悄从 suggest 变成 show、否定被抹掉、引用编号
和图表指向在"顺手改写"中丢失、同一术语在引言和方法里写法漂移。题目四问
（改得对/说得像/没改坏/讲得清）里，"没改坏"最难也最要命——它要求每一处
修改可回溯、可复核。这是一个高频、输入输出明确、直接影响稿件命运的任务。

## 好作品（方案怎么用，关键流程、输入输出和适用条件）

- **是什么**：可被 Agent 调用的 Skill（SKILL.md + 5 个纯标准库 Python 脚本 +
  2 份资源），把"改写"与"验证没改坏"拆成独立双通道：
  - 模型通道：按 style_guide.md 逐句最小编辑（先判错误类型，再最小改动），
    每处修改写 `edits.jsonl`（原文/改文/类型/理由四要素，reason 具体到
    第三方可判断）；
  - 规则通道（确定性、零依赖）：`preservation.py` 守卫数字/单位/引用/图表
    指向/限定词强度/否定范围；`glossary.py` 守卫术语变体、缩写首现与
    全篇漂移；`sent_split.py` 提供 LaTeX/引用不切断的带偏移分句。
- **怎么用**：分句 → 逐句编辑 → `build_result.py` 组装（result.json 含
  output_contract 回显 + edits.md 对照表 + fact_map.json 事实映射）→
  `self_check.py` 六项自检（schema/对齐/重建/保真/术语/确定性），无 FAIL
  才可交付；high 级守卫违规自动把 status 降为 partial 并列入
  uncertainty（needs_human_review）。
- **适用条件**：中英文学术文本（纯文本/Markdown/LaTeX 片段）；期刊论文、
  摘要、基金申请书、审稿回复、学位论文（语域速查内置）。无术语表时自动
  建初稿并标注待作者确认；目标文体不明时按期刊默认语域并标注
  register_assumed。

## 好效果（有无对比，效果如何）

自带合成样例（`examples/make_sample.py`：含 5 处主谓一致错误、术语连字符
变体、缩写未定义的英文摘要）上的可核验结果（详见 `examples/example_output.json`，
标注 EXAMPLE）：

- **好修改全流程**：5 处编辑全部带四要素，`preservation.py` 零违规；
  术语扫描从 original 3 个问题（machine-learning / randomforest /
  multiobjective optimization）清零；六项自检全 PASS（重建相似度 1.000，
  两次运行 result.json 字节一致）。
- **坏修改被完整拦截**（对照演示）：对同一原文做"删引用、改图表指向
  (Figure 2b→3a)、加强限定词(support→demonstrate)、去否定(does not prove→
  demonstrate)、保留术语漂移"的坏改稿，守卫报出 **5 项 high 级违规**：
  citations / float_references / numbers / hedging_words / negation 全命中，
  术语扫描另报缩写首现未定义 + 术语漂移；`build_result.py` 把 status 降为
  partial、11 项待人工确认；`self_check.py` preservation 项 FAIL（exit 1）。
  ——这正是基础 Agent 最容易犯、且无守卫时无法被发现的错误类别。
- **可核验性**：每处修改可回到句子编号与原文；改文中全部数字/引用/图表指向
  在 fact_map.json 中有清单；重复运行字节一致，不漂移。

对比说明：以上为开发者本机对合成样例的实测记录（命令与输出见
example_output.json，标注 EXAMPLE）。平台固定案例的增益以平台"基础 Agent
vs 加载 Skill Agent"白板对照为准，本提交不预设任何正式案例结果。

## 提交材料清单

```
SKILL.md                        Skill 本体（触发条件/流程/禁止清单/异常/限制）
README.md                        使用与方法说明
resources/style_guide.md         语域与最小编辑风格指南
resources/glossary_template.tsv 术语表模板
scripts/sent_split.py           中英 LaTeX 感知分句器
scripts/preservation.py          语义守恒守卫
scripts/glossary.py              术语一致性扫描
scripts/build_result.py          结果组装
scripts/self_check.py            六项自检
examples/make_sample.py          样例生成器（好/坏改稿）
examples/example_output.json     示例输出（标注 EXAMPLE）
SUBMISSION.md                    本文件
GITHUB_URL.txt                   公开仓库链接
```

全部为 UTF-8 文本文件，无二进制、无凭证、无预制答案；脚本零第三方依赖。
