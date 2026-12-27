---
name: curvedigitize-svg
description: >-
  Recover plottable data from a curve/bar chart image and redraw it as an
  editable true-vector SVG. Use when a task provides a PNG/JPG chart plus a
  meta.json with axis calibration (linear/log/proportional) and series
  definitions (name, color, chart type), and asks to extract data points into
  data.csv (header series,x,y) and rebuild figure.svg with editable text and
  real vector objects. Handles multi-series line charts and bar charts,
  full or partial axis spines, transparent PNGs, JPEG artifacts, named or
  hex or RGB-array colors, and per-series chart types; separates series by
  declared colors with anti-aliasing-aware matching, calibrates
  pixel->value via detected tick marks (least-squares fit) with
  range/edge fallbacks, and degrades honestly (writes valid artifacts,
  reports failure, never fabricates data) when the frame or series colors
  cannot be detected. Do not use for natural photos, concept illustrations,
  engineering drawings, or charts whose series colors are undeclared.
---

# curvedigitize-svg — 曲线图片数据恢复与可编辑矢量重绘（v3）

## 1. 用途与适用条件

从一张 PNG/JPG 曲线图（配合 meta.json 坐标说明）恢复可辨认的数据，并重绘为
**真矢量、可编辑** 的 SVG：

- 输入：曲线图片 + meta.json（轴类型/刻度/轴名、各系列名称/颜色/图表类型）；
- 输出：`data.csv`（表头固定 `series,x,y`）、`figure.svg`（文字为 `<text>`
  节点、曲线/竖棒为真实 `<path>`/矢量图元）、`result.json`（状态/标定/不确定项）。

适用：二维折线图与竖棒图；横轴线性，纵轴线性、对数或"按坐标框高度比例"
（proportional）。坐标框完整或仅有左/下轴（matplotlib 部分轴线风格）、
灰色轴线、透明背景 PNG、JPEG 压缩图均可处理。

平台官方 meta 契约（扁平键名）完全兼容：`x_ticks`/`y_ticks`/`y_scale`
（linear/log）/`xlabel`/`ylabel`/`title`（可选）/`series[].kind`
（line/**sticks**）；**`y_ticks: []` 表示按坐标框高度比例（底 0、顶 1）**。
嵌套变体（axes.x/x_axis、range、rgb 数组、命名色）同样支持。

不适用（明确边界）：自然照片、概念插画、复杂工程图纸的矢量化重建；
系列颜色未申报的图；把原位图整体嵌入 SVG 冒充矢量（本 Skill 从不这样做，
输出中无 `<image>`、无 base64）。

## 2. 依赖与安装

- Python 3.9+；依赖 `Pillow` 与 `numpy`（评测环境随 matplotlib 预装）。
- 全程确定性、无模型调用、离线运行；同输入两次运行 data.csv 字节一致。

## 3. 调用方式（与平台约定一致）

**主入口在包根目录**（评测器按 `digitize.py <图片> <meta.json> <输出目录>`
直接调用）：

```bash
python digitize.py <图片.png|jpg> <meta.json> <输出目录>
# 兼容旧路径：python scripts/digitize.py <图片> <meta.json> <输出目录>
```

输出目录得到：

| 文件 | 内容 |
|---|---|
| `data.csv` | 每个恢复点一行：`series,x,y` |
| `figure.svg` | 重绘矢量图：白底坐标框、网格、矢量曲线/竖棒、`<text>` 刻度与轴名、图例 |
| `result.json` | status、frame 检测结果、两轴标定（像素↔数值+拟合方法）、每系列点数、SVG 统计、uncertainty |

交付前自检（13 个案例 + 确定性 + 入口兼容，须全部 PASS）：

```bash
python self_check.py
```

## 4. Agent 工作流程（加载本 Skill 后处理一张图）

1. **读 meta.json**，确认：轴类型（x 线性；y 线性/对数/proportional）、
   刻度值、轴名、系列清单（名称+颜色+图表类型 line/bar）。
   meta 字段名有变体也能解析（`x_axis`/`xaxis`/`x`、`ticks`/`tickvals`、
   `range`/`limits`、`color`/`rgb`/`hex`、命名颜色如 steelblue、RGB 数组等）；
   解析结果记入 result.json，字段缺失时脚本自动降级并记 uncertainty。
2. **运行 digitize.py**（一条命令完成标定→分色→提取→重绘）。
3. **核对 result.json**：
   - `calibration.method`：优先 `tick_fit`（图中实测刻度线与 meta 刻度值
     最小二乘拟合，最可靠）；退化路径为 `range_at_edges` / `ticks_at_edges`
     / `default`，见到后两者应人工复核；
   - `series`：每系列恢复点数（0 点的系列 → status=partial）；
   - `svg_info`：`<text>` 节点数与矢量路径数（可编辑性证据）；
   - `uncertainty`：全部假设与降级说明。
4. **诚实性**：恢复是对图片的估读，不等于原始测量记录——result.json 的
   uncertainty 保留全部估读说明；读不出的系列如实报告 0 点，绝不补造。

## 5. 方法要点（怎么标定、怎么分系列、怎么重绘）

- **轴线检测**：找"细、长、低饱和度"的直线为坐标轴（灰框、粗细不一、
  仅左下轴都兼容）；饱和度过滤避免把水平数据曲线误当轴线。
- **刻度拟合标定**：在轴线外侧找刻度短线（要求跨行垂直连续且邻域孤立，
  排除文字与彩色对象；检测带避开轴线自身边框像素），与 meta 刻度值按排序
  配对做最小二乘拟合（线性轴直接拟合、对数轴在 log10 空间拟合）；刻度数
  不匹配但密集网格铺满框边时按等差跨步配对，否则回退 meta range /
  首末刻度贴框边 / 默认值，并记 uncertainty。
- **系列分离**：框内像素按最近申报颜色归类；同时支持"白→颜色"混合线段
  距离（抗锯齿边缘可恢复，纯背景色 t<0.35 一律拒绝）；背景、网格、文字
  不属于任何申报颜色，天然不串色。
- **折线提取**：逐 x 列取该颜色最大连续 run 的中心；左右窗口中位数过滤
  孤立列 + x 聚类剔除孤立片段；**图例框程序化检测并整体排除**（其内部
  像素不参与提取）；>500 点均匀下采样。
- **竖棒提取**：按颜色像素的 x 连续 run 分棒，且要求棒柱触底（图例色样
  悬空被排除）；棒值为顶部像素的标定值；`kind: sticks`（细竖棒/火柴杆图）
  支持最窄 1px 棍身，重绘为触底竖线。
- **SVG 重绘**：数据用 `<path>`（折线）或路径矩形（竖棒，基线为框底）；
  刻度/轴名/图例全部 `<text>`（可编辑）；网格与轴线为 `<line>`。
  meta 有刻度时照抄，否则按标定范围生成 nice ticks；log 轴生成十进位刻度。

## 6. 异常处理

| 情况 | 行为 |
|---|---|
| 脚本任何未捕获异常 | 仍写出合法 data.csv（仅表头）/figure.svg/result.json（status=failed + 原因），退出码 0 |
| Pillow/numpy 缺失 | failed：如实报告（不猜数据） |
| 找不到左/底轴线 | failed：`plot frame not detected`，工件仍写出 |
| 刻度数与 meta 不匹配 | 回退 range / 首末刻度贴框边，记 uncertainty |
| 申报颜色解析失败或图中无匹配像素 | 该系列 0 点，status=partial，`series_without_points` |
| log 轴刻度含 0/负数 | 降级 linear 并记 uncertainty |
| 图片分辨率过低、线宽 <1px | 提取点数显著下降，uncertainty 里的点数是直接证据 |
| 过滤规则可能归零某系列 | **三重兜底**：中位数过滤后保留不足一半列 → 保留全部列；图例/聚类过滤后为 0 点 → 自动改用无过滤掩码重提；竖棒/细棒未触底（y 轴不从 0 起）→ 退化为顶端包络折线；仍空则如实报 0 点 |

## 7. 限制

- 恢复精度受原图分辨率与线宽限制（matplotlib 默认渲染的合成样例上
  y 量程内 max_abs_err ≈0.04，见自检；低分辨率图误差增大）。
- 标定依赖 meta 刻度与图中实际刻度一致；不一致时退化为贴框边假设并在
  uncertainty 中声明，精度相应下降。
- 系列分色依赖 meta 申报的颜色；未申报颜色的元素一律不提取。
- 重叠/交叉曲线在同列有多个颜色 run 时取最大 run 中心，交叉点附近误差略增。
- 柱状图仅支持矩形竖棒；堆叠/分组横棒不在范围。
- SVG 字体使用系统 sans-serif 族名，不含字体子集嵌入。

## 8. 文件清单

```
SKILL.md                       本文件
README.md                      使用与方法说明
digitize.py                    主脚本（包根目录，评测直接调用）
scripts/digitize.py            兼容 shim（转发到根目录实现）
self_check.py                  十三案例自检（恢复精度/SVG 可编辑/CSV/确定性/诚实失败/入口兼容）
examples/make_sample.py        合成样例生成器（13 案例 + 真值：线性/对数/竖棒/部分轴/透明背景/命名色混排/字段变体/细抗锯齿线/JPEG/官方扁平契约×3/无轴负例）
examples/example_output.json   示例输出说明（标注 EXAMPLE）
example/data.csv               示例输出：示例案例的恢复数据表（平台要求的 example/ 示例输出）
example/figure.svg             示例输出：示例案例的重绘矢量图（平台要求的 example/ 示例输出）
SUBMISSION.md                  提交说明
```
