---
name: series-style-unifier
description: >-
  Unify the visual style of a series of related scientific figures and reuse
  declared assets across them. Use when a task provides several existing SVG
  figures plus a style config (palette, fonts, stroke widths) and optionally
  an assets map with canonical object SVGs (e.g. lab-equipment icons), and
  asks for consistent object rendering, colors and fonts across the series
  while preserving every original scientific label, layout position and node
  count; also use when adding or replacing one figure in the series so it
  follows the confirmed style and asset rules. Produces unified editable SVGs,
  raster PNG previews, reusable style/asset configuration files, and a
  result.json scaffold per the case output_contract. Deterministic SVG
  transformation - no image model calls, no content rewriting. Do not use for
  raster photo restoration, bitmap style transfer, or inventing new scientific
  content.
---

# series-style-unifier — 系列图素材与风格统一（确定性 SVG 管线）

## 1. 用途与适用条件

一套论文/汇报插图（SVG 图稿）中同类对象画法不一、配色混乱、字体不一致时，
本 Skill 用**确定性 SVG 变换**统一整组图的视觉规则，并复用案例给定的素材：

- 输入：一组 `*.svg` 图稿 + `style.json`（调色板/字体/线宽）+
  可选 `assets_map.json`（对象→素材 SVG 映射）与素材 SVG 文件 +
  `case.json`（case_id、output_contract）；
- 输出：`<figure>_unified.svg`（可编辑）、`previews/<figure>.png`（栅格预览）、
  `style_unified.json` 与 `assets_map_unified.json`（可继续复用的配置）、
  `applied_log.json`（全部变换与未匹配项的诚实记录）、
  `result.json`（按案例 output_contract 填骨架）。

新增或替换图稿时：把新图放进系列目录重跑一条命令，即自动沿用已确认的
调色板、字体、线宽与素材映射。

不适用（明确边界）：位图/照片的风格迁移、需要重绘科学内容（本 Skill 从不
改写任何文字标签或增删信息节点）、非 SVG 输入的矢量化重建。

## 2. 依赖与安装

- Python 3.9+；SVG 解析用标准库 `xml.etree`；
- PNG 预览用 `pymupdf`（评测环境随镜像预装；不可用时如实报告，
  SVG 交付不受影响）；无模型调用、离线、确定性（同输入字节一致）。

## 3. 调用方式

```bash
python scripts/unify.py <case_dir> <out_dir>
# case_dir: 含 case.json / *.svg / style.json / assets_map.json 的目录
#           （Harbor 布局下即 /input 的拷贝；series 图也可在 inputs/series/ 下）
```

交付前自检（两个镜像公开清单结构的合成案例 + 6 组不变量，须全 PASS）：

```bash
python self_check.py
```

## 4. Agent 工作流程（加载本 Skill 后处理一个案例）

1. **读输入**：`case.json`（case_id 与 output_contract）、`style.json`
   （调色板/字体/线宽）、`assets_map.json` 与素材 SVG；字段名有变体
   （colors/color_palette、fontFamily、strokeWidth、keys/match/objects）
   脚本自动兼容。
2. **运行 unify.py**（一条命令完成配色归一→字体归一→线宽归一→
   素材嵌入→预览渲染→配置回写→result 骨架）。
3. **核对 applied_log.json**：
   - `labels_preserved`：每张图文字标签逐字未变（必须全 true）；
   - `nodes_before_after`：每张图节点数变化（素材嵌入属新增视觉节点，
     文本/信息节点数不变）；
   - `assets_unmatched / assets_missing`：未命中的素材键——如实报告，
     不伪造使用；
   - `previews`：PNG 是否真实渲染成功。
4. **填 result.json**：脚本已按 output_contract 填出 figures/previews/
   style_config/assets_map/status 等字段；`unfilled_fields` 列出仍需
   Agent 补充的案例专属字段——逐项补齐后再交付。
5. **复用**：把 `style_unified.json` 与 `assets_map_unified.json` 存档，
   新增图稿时作为输入再次运行即可。

## 5. 统一规则（判定标准）

| 维度 | 规则 |
|---|---|
| 配色 | 图中所有 fill/stroke/stop-color 映射到调色板最近色（RGB 距离，带缓存），调色板外颜色零残留 |
| 字体 | 全部 text 节点与 SVG 根的 font-family 统一为 style 声明；font-size 吸附到声明字号阶梯（若提供） |
| 线宽 | 有描边的元素 stroke-width 统一为 style.stroke_width（若提供） |
| 素材 | assets_map 声明的对象按"最内层匹配"替换为素材 `<symbol>+<use>`（位置/尺寸自适应，文字标签逐字保留）；嵌套结构不被误吞 |
| 内容 | 文字标签从不改写；元素 id 保留；不做任何科学内容创作 |

## 6. 异常处理

| 情况 | 行为 |
|---|---|
| 素材文件缺失/不可解析 | 记入 `assets_missing` / `assets_unparsable`，其余照常输出 |
| 素材键未命中任何对象 | 记入 `assets_unmatched`，不伪造引用 |
| SVG 解析失败 / 预览渲染失败 | 如实记入 applied_log.previews，SVG 交付不受影响 |
| style.json 缺失 | 使用默认调色板并在日志中声明 |
| case.json 缺 output_contract | result.json 给出通用字段，`unfilled_fields` 如实列出 |

## 7. 限制

- 素材替换位置/尺寸来自元素自身坐标声明（x/y/width/height、translate、
  子图元包围盒）；纯 path 对象无法定位时不替换（记入 unmatched）。
- 配色按最近调色板色映射，若原图有意使用的语义色不在调色板中，会被
  归入最近色——调色板应由 style 配置完整声明。
- 节点数会因素材嵌入增加（`<use>`/`<symbol>`），文本节点数严格不变。
- 本 Skill 不调用生图模型改写图稿内容；若案例强制要求位图风格渲染，
  应在 SVG 确定后由 Agent 另行调用生图模型生成装饰性背景等可替换素材，
  科学内容仍以 SVG 为准。

## 8. 文件清单

```
SKILL.md                       本文件
README.md                      使用与方法说明
scripts/unify.py               主脚本：配色/字体/线宽归一 + 素材嵌入 + 预览 + 配置回写
scripts/make_fixture.py        合成案例生成器（镜像公开 input_manifest 两种结构）
scripts/self_check.py          自检：2 案例 × 6 组不变量 + 确定性
examples/example_output.json   示例输出（标注 EXAMPLE）
SUBMISSION.md                  提交说明
```
