---
name: curvedigitize-svg
description: >-
  Recover plottable data from a curve/bar chart image and redraw it as an
  editable true-vector SVG. Use when a task provides a PNG/JPG chart plus a
  meta.json with axis calibration (linear/log/proportional) and series
  definitions (name, color, chart type), and asks to extract data points into
  data.csv (header series,x,y) and rebuild figure.svg with editable text and
  real vector objects. Handles multi-series line charts and bar charts;
  separates series by declared colors, calibrates pixel->value through the
  plot frame, and degrades honestly (reports failure, never fabricates data)
  when the frame or series colors cannot be detected. Do not use for natural
  photos, concept illustrations, engineering drawings, or charts whose series
  colors are undeclared.
---

# curvedigitize-svg — 曲线图片数据恢复与可编辑矢量重绘

## 1. 用途与适用条件

从一张 PNG/JPG 曲线图（配合 meta.json 坐标说明）恢复可辨认的数据，并重绘为
**真矢量、可编辑** 的 SVG：

- 输入：曲线图片 + meta.json（轴类型/刻度/轴名、各系列名称/颜色/图表类型）；
- 输出：`data.csv`（表头固定 `series,x,y`）、`figure.svg`（文字为 `<text>`
  节点、曲线/竖棒为真实 `<path>`/矢量图元）、`result.json`（状态/标定/不确定项）。

适用：二维折线图与竖棒图；横轴线性，纵轴线性、对数或"按坐标框高度比例"
（proportional）。

不适用（明确边界）：自然照片、概念插画、复杂工程图纸的矢量化重建；
系列颜色未申报的图；把原位图整体嵌入 SVG 冒充矢量（本 Skill 从不这样做，
输出中无 `<image>`、无 base64）。

## 2. 依赖与安装

- Python 3.9+，唯一第三方依赖 `Pillow`（`pip install pillow`）。
- 全程确定性、无模型调用、离线运行；同输入两次运行 data.csv 字节一致。

## 3. 调用方式（与平台约定一致）

```bash
python scripts/digitize.py <图片.png|jpg> <meta.json> <输出目录>
```

输出目录得到：

| 文件 | 内容 |
|---|---|
| `data.csv` | 每个恢复点一行：`series,x,y` |
| `figure.svg` | 重绘矢量图：白底坐标框、网格、矢量曲线/竖棒、`<text>` 刻度与轴名、图例 |
| `result.json` | status、frame 检测结果、两个轴的标定（像素↔数值）、每系列点数、SVG 统计、uncertainty |

交付前自检（六个检查、须无 FAIL）：

```bash
python scripts/self_check.py
```

## 4. Agent 工作流程（加载本 Skill 后处理一张图）

1. **读 meta.json**，确认：轴类型（x 线性；y 线性/对数/proportional）、
   刻度值、轴名、系列清单（名称+颜色+图表类型 line/bar）。
   - meta 缺刻度时：脚本自动回退到 axes.range；再缺则用框比例默认 [0,10]，
     并写入 uncertainty `calibration_assumed`。
   - proportional 纵轴：按坐标框高度比例映射到 [0,1]。
2. **运行 digitize.py**（一条命令完成标定→分色→提取→重绘）。
3. **核对 result.json**：
   - `frame`：坐标框四边像素位置（检测失败 → status=failed，转人工，
     不猜数据）；
   - `calibration`：两轴像素↔数值映射（可人工复核）；
   - `series`：每系列恢复点数（0 点的系列 → status=partial，uncertainty
     `series_without_points`）；
   - `svg_info`：`<text>` 节点数与矢量路径数（可编辑性证据）。
4. **诚实性**：恢复是对图片的估读，不等于原始测量记录——result.json 的
   uncertainty 保留全部估读说明；读不出的系列如实报告 0 点，绝不补造。

## 5. 方法要点（怎么标定、怎么分系列、怎么重绘）

- **坐标框检测**：逐列/逐行统计深色像素，找贯穿大部分图幅的长直线得
  left/right/top/bottom（即坐标框）。
- **标定**：框边像素 ↔ meta 刻度值；线性轴直接仿射；对数轴在 log10 空间
  仿射；proportional 轴按框高映射 [0,1]。
- **系列分离**：框内像素按"最近申报颜色"归类（欧氏 RGB 距离，容差 60），
  未匹配任何申报颜色的像素（背景、网格、文字黑）不进入任何系列——这是
  分色不会串的保证。
- **折线提取**：逐 x 列取该颜色像素行的中位中心（±2px 的连续 run），对
  抗锯齿边缘鲁棒；超过 400 点均匀下采样。
- **竖棒提取**：按颜色像素的 x 连续 run 分棒（≥3px 宽才算一根），棒值为
  顶部像素的标定值。
- **SVG 重绘**：数据用 `<path>`（折线）或路径矩形（竖棒，基线为框底）；
  刻度/轴名/图例全部 `<text>`（可编辑）；网格与轴线为 `<line>`。
  meta 有刻度时照抄，否则按标定范围生成 nice ticks；log 轴生成十进位刻度。

## 6. 异常处理

| 情况 | 行为 |
|---|---|
| Pillow 缺失 | failed：`Pillow not installed`（不猜数据） |
| 找不到坐标框 | failed：`plot frame not detected`（uncertainty 记录） |
| 申报颜色在图中无匹配像素 | 该系列 0 点，status=partial，`series_without_points` |
| meta 缺刻度/范围 | 回退默认并记 `calibration_assumed` |
| log 轴刻度含 0/负数 | 降级 linear 并记 uncertainty |
| 图片分辨率过低、线宽 <1px | 提取点数显著下降，uncertainty 里的点数是直接证据 |

## 7. 限制

- 恢复精度受原图分辨率与线宽限制（合成样例上 max_abs_err ≤0.08/30 量程，
  ≈0.25%；真实低分辨率图误差会增大，点数与 uncertainty 如实反映）。
- 系列分色依赖 meta 申报的颜色；未申报颜色的元素一律不提取。
- 重叠/交叉曲线在同列有多个颜色 run 时取中位中心，交叉点附近误差略增。
- 柱状图仅支持矩形竖棒；堆叠/分组横棒不在范围。
- SVG 字体使用系统 sans-serif 族名，不含字体子集嵌入。

## 8. 文件清单

```
SKILL.md                       本文件
README.md                      使用与方法说明
scripts/digitize.py            主脚本：标定/分色/提取/重绘（一条命令全流程）
scripts/self_check.py          六项自检（运行/恢复精度/SVG文本/SVG矢量/CSV格式/确定性）
examples/make_sample.py        合成样例生成器（线性2系列/对数3系列/竖棒6根 + 真值）
examples/example_output.json   示例输出（标注 EXAMPLE）
SUBMISSION.md                  提交说明
```
