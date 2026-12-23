# curvedigitize-svg — 使用与方法说明

从曲线图片恢复数据并重绘为可编辑矢量 SVG：**确定性管线、真矢量输出、
诚实降级**（v2.0.0）。

## 1. 解决什么问题

整理历史研究资料时常遇到：只剩一张 PNG/JPG 曲线图，源数据表和作图文件
早已丢失，想改坐标轴、配色或字体都无从下手。本 Skill 用一条命令完成
"像素 → 数值"的恢复与"位图 → 矢量"的重绘：data.csv 可进表格软件继续
分析，figure.svg 里的文字和曲线对象可直接在编辑器里改。

## 2. 快速开始

```bash
pip install pillow numpy    # 评测环境通常已随 matplotlib 预装

python digitize.py chart.png meta.json out/          # 包根目录主入口
# -> out/data.csv (series,x,y)、out/figure.svg、out/result.json

python self_check.py    # 交付前自检（10 案例 + 确定性 + 入口兼容），须全 PASS
```

兼容旧调用路径：`python scripts/digitize.py chart.png meta.json out/`。

## 3. 输入输出

输入：

- 图片：PNG/JPG；完整坐标框或仅左/下轴、灰轴线、透明背景均可；
- meta.json：轴类型/刻度/轴名与系列定义，字段名有多种可解析变体
  （`axes.x` / `x_axis` / `xaxis`；`ticks`/`tickvals`；`range`/`limits`；
  颜色支持 `#hex`、`rgb(...)`、命名颜色（matplotlib 全表）、`[r,g,b]` 数组）；
  图表类型支持全局 `chart_type` 与每系列 `type`（line/bar 混排）。
  **官方扁平契约完全兼容**：`x_ticks`/`y_ticks`/`y_scale`/`xlabel`/`ylabel`/
  `title`/`series[].kind`（line/**sticks**）；`y_ticks: []` = 按框高比例
  （底 0、顶 1）。

输出：data.csv、figure.svg、result.json（字段见 SKILL.md 第 3 节）。
`calibration.method` 说明标定来源：`tick_fit`（实测刻度拟合，最可靠）、
`range_at_edges`、`ticks_at_edges`、`default`（退化，需人工复核）；
`uncertainty` 记录全部估读与假设。

## 4. 方法与关键规则

1. **轴线检测**：找细、长、低饱和度的直线（灰框/粗细不一/部分轴兼容）；
   饱和度过滤避免把水平数据线误判为轴线。
2. **刻度拟合标定**：轴线外侧找垂直连续且邻域孤立的刻度短线（低饱和度
   墨迹，避开轴线边框），与 meta 刻度值排序配对最小二乘拟合（线性轴直接、
   对数轴 log10 空间）；密集网格铺满框边时等差跨步配对；不匹配/残差过大时
   回退 range、首末刻度贴框边或默认值，并记 uncertainty。
3. **分色**：框内像素按最近申报颜色归类；抗锯齿像素按"白→颜色"混合线段
   距离匹配（背景白 t<0.35 拒绝）；背景/网格/文字天然不串色。
4. **提取**：折线逐列取最大连续 run 中心 + 左右窗口中位数过滤 + x 聚类
   剔除孤立片段 + 图例框整体排除；竖棒按 x run 分棒且要求触底（排除悬空
   图例色样）；sticks 细竖棒最窄 1px 棍身；>500 点下采样。
5. **重绘**：曲线 `<path stroke>`、竖棒路径矩形；刻度/轴名/图例 `<text>`
   可编辑；网格/轴线 `<line>`；无 `<image>`、无 base64。
6. **诚实性**：任何失败路径都写出合法工件（仅表头的 CSV、说明性 SVG、
   failed result.json），退出码 0，绝不补造数据。

## 5. 自检（self_check.py，交付标准）

13 个合成案例 + 3 项全局检查，全部 PASS 才交付：

| 案例 | 覆盖能力 |
|---|---|
| 双系列线性折线 | 基线精度 |
| 三系列对数纵轴 | log 轴标定 |
| 六根竖棒 | 竖棒提取 |
| 灰色部分轴（仅左/下） | 部分轴线 + range 标定 |
| 透明背景 PNG | alpha 合成 |
| 命名颜色 + 线/棒混排 | 颜色表 + 每系列图表类型 |
| 扁平字段变体 meta | schema 兼容 |
| 2x 降采样细抗锯齿线 | 混合色匹配 |
| JPEG 输入 | 压缩伪影鲁棒 |
| 官方扁平契约（xlabel/ylabel/title + 线） | 官方键名 + 刻度拟合 |
| 官方扁平契约（kind=sticks） | sticks 提取 |
| 官方扁平契约（y_ticks=[] 比例轴） | 框高比例映射 |
| 无轴负例 | 诚实失败 + 工件完整 |
| 全局 | 确定性（data.csv 字节一致）、根入口与 shim 入口兼容 |

## 6. 实测效果（self_check.py 输出）

- 线性/对数/竖棒/部分轴/透明/混排/变体/细线/JPEG 案例恢复误差均远小于
  容差（多数 max_err ≤ 0.25% 量程，log 轴相对误差 ≤4%）；
- matplotlib 默认渲染（含图例、自动刻度）实测：y 量程内 max_abs_err 0.04，
  tick_fit 标定与真实轴限一致；
- 每个 SVG 含 `<text>` 刻度/轴名/图例与真矢量 `<path>`，无 `<image>`/base64；
- 两次运行 data.csv 字节一致。

## 7. 适用与限制

适用：二维折线图/竖棒图，系列颜色已在 meta 申报（hex/命名/RGB 数组均可）。

限制：精度受分辨率与线宽制约；meta 刻度与图中实际刻度不一致时标定退化；
重叠曲线交叉点附近误差略增；堆叠/横棒不支持；自然照片/工程图纸不在范围。
详见 SKILL.md 第 7 节。

## 8. 版本

v3.0.0；schema `drawing05.digitize/v3`；Python ≥3.9 + Pillow + numpy。

v3 变更：完全兼容平台官方扁平 meta 契约（xlabel/ylabel/title 无下划线键、
series[].kind=line|sticks、y_ticks=[] 框高比例轴）；刻度检测改用低饱和度
墨迹并避开轴线边框、加孤立性过滤（排除轴标签字形误判）；图例框程序化
检测并整体排除；刻度数不匹配且密集网格铺满框边时等差跨步拟合；部分轴
用脊柱端点补全缺失框边；折线提取增加 x 聚类剔除孤立片段；比例轴方向修正。
