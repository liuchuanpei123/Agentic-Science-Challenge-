# SUBMISSION — 科研绘图·系列图的素材与风格统一（G01/S07）

作品：**series-style-unifier** —— 系列图确定性风格统一 + 素材复用 Skill（v1.0.0）

## 好任务

一套论文/汇报 SVG 插图中，同类对象画法不一、配色混乱、字体不一致，
新增或替换一张图时视觉细节要重调。本 Skill 面向其中最能保证质量的
一类：**输入为 SVG 图稿 + style.json 样式配置 + assets_map.json 素材映射
（含素材 SVG）的系列图统一任务**。SVG 是文本可编辑的，确定性变换可以
做到"配色/字体/线宽归一 + 素材画法对齐"的同时**逐字保留全部科学标签、
不改写任何内容、不增删信息节点**——这是生图模型改写整图做不到的。
新增或替换图稿时，把已确认的 style_unified.json / assets_map_unified.json
作为输入重跑一条命令即可沿用规则。不处理位图/照片风格迁移，不做科学
内容创作——边界在 SKILL.md 与日志中明确声明。

## 好作品

入口 `SKILL.md`；主脚本 `scripts/unify.py` 一条命令完成全部工作，
`scripts/make_fixture.py` 生成镜像题目公开 input_manifest 两种结构的
合成案例，`scripts/self_check.py` 做交付前自检。管线五步，全部确定性、
零模型调用：

1. **配色归一**：遍历全部 fill/stroke/stop-color，按 RGB 最近色映射到
   调色板（带缓存），调色板外颜色零残留；
2. **字体/线宽归一**：所有 text 节点与 SVG 根统一 font-family，
   字号吸附声明阶梯，描边统一 stroke-width；
3. **素材嵌入**：assets_map 键匹配对象（id/class/文字，最内层优先，
   跳过 defs/symbol 子树防自引用），素材规范化为 `<symbol viewBox>` +
   `<use>` 嵌入原位置、尺寸自适应，对象内文字标签逐字保留；
4. **诚实日志**：`applied_log.json` 记录每图的标签保真校验、节点数
   前后对比、素材命中/未命中/缺失、预览渲染结果——未命中的素材如实
   报告，绝不伪造使用；
5. **交付与复用**：`previews/*.png`（PyMuPDF 真实栅格化）、
   `style_unified.json` / `assets_map_unified.json`（已确认规则存档）、
   `result.json`（按 case.json 的 output_contract 填骨架，
   `unfilled_fields` 如实列出待补字段）。

复用到新案例：换一份 case 目录（图稿 + 样式 + 素材映射），同一条命令。

## 好效果

用 `scripts/make_fixture.py` 生成两种合成案例（01-01 仅样式、01-03
样式+素材映射+3 个素材 SVG，结构与题目公开 input_manifest 一致），
`scripts/self_check.py` 端到端实测，**全部 PASS**（示例输出节选见
examples/example_output.json，标注 EXAMPLE）：

- **风格统一**：30 处杂色全部映射入调色板、字体全量统一、线宽统一；
  程序化断言输出 SVG 中所有颜色 ∈ 调色板、所有字体 = 声明字体；
- **素材保真**：3 类仪器对象全部命中并以 `<use>` 引用素材 symbol，
  missing/unmatched 均为空；修复过 symbol 内部自引用的隐患
  （defs/symbol 子树完全不参与匹配）；
- **内容保真**：每图文字标签逐字一致（labels_preserved 全 true），
  文本节点数不变；
- **交付契约**：result.json 的 case_id 与 output_contract 全部字段非空，
  unfilled_fields 为空；PNG 预览真实渲染（魔数校验 1584×667）；
- **确定性**：两次运行 unified SVG 字节一致；
- **视觉核验**：用图像理解模型复核渲染预览——图标造型可辨认、文字
  完整无乱码；同时如实记录其反馈的排版细节限制（素材尺寸自适应
  继承对象原锚点，紧凑版式中图标可能与标签贴近）。

已知限制（如实说明）：素材定位依赖元素坐标声明，纯 path 对象不替换
（记入 assets_unmatched）；配色按最近调色板色映射，语义色需在调色板
中完整声明；素材嵌入会增加视觉节点（`<symbol>`/`<use>`）。以上均写入
SKILL.md 第 7 节，未做过的检查不声称。

## 提交材料清单

```
SKILL.md                       Skill 本体（frontmatter/调用/规则/异常/限制）
README.md                      使用与方法说明
scripts/unify.py               主脚本（配色/字体/线宽归一 + 素材嵌入 + 预览 + 配置回写）
scripts/make_fixture.py        合成案例生成器（镜像公开 input_manifest 结构）
scripts/self_check.py          自检（2 案例 × 6 组不变量 + 确定性）
examples/example_output.json   示例输出（标注 EXAMPLE）
SUBMISSION.md                  本文件
```

全部为 UTF-8 文本文件（无二进制/图片，符合提交规则），无凭证、无预制答案。

## 作品链接

GitHub（公开仓库，免登录可看）：
https://github.com/liuchuanpei123/Agentic-Science-Challenge-/tree/main/drawing07-series-style-unify
