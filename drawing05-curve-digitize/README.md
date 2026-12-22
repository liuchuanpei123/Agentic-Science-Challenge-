# curvedigitize-svg — 使用与方法说明

从曲线图片恢复数据并重绘为可编辑矢量 SVG：**确定性管线、真矢量输出、
诚实降级**。

## 1. 解决什么问题

整理历史研究资料时常遇到：只剩一张 PNG/JPG 曲线图，源数据表和作图文件
早已丢失，想改坐标轴、配色或字体都无从下手。本 Skill 用一条命令完成
"像素 → 数值"的恢复与"位图 → 矢量"的重绘：data.csv 可进表格软件继续
分析，figure.svg 里的文字和曲线对象可直接在编辑器里改。

## 2. 快速开始

```bash
pip install pillow        # 唯一依赖

python scripts/digitize.py chart.png meta.json out/
# -> out/data.csv (series,x,y)、out/figure.svg、out/result.json

python scripts/self_check.py     # 交付前六项自检，须无 FAIL
```

最小示例见 `examples/make_sample.py`：生成三种合成样例
（双系列线性折线、三系列对数纵轴折线、六根竖棒图）及真值，
`example_output.json` 是对线性样例的真实运行输出节选
（**标注 EXAMPLE，示意用途**）。

## 3. 输入输出

输入：

- 图片：PNG/JPG，白底、有坐标框的二维折线图或竖棒图；
- meta.json：`chart_type`（line/bar）、`axes`（x/y 的 type/label/ticks）、
  `series`（name + 十六进制 color）。

输出（见 SKILL.md 第 3 节表格）：data.csv、figure.svg、result.json。
result.json 中的 `calibration` 给出两轴像素↔数值映射，供人工复核标定是否
与 meta 一致；`uncertainty` 记录全部估读与假设。

## 4. 方法与关键规则

1. **框检测**：逐行/逐列深色像素计数找贯穿性长线 → 坐标框四边。
2. **标定**：框边 ↔ meta 刻度；线性仿射、对数在 log10 空间仿射、
   proportional 按框高映射 [0,1]；meta 缺刻度时回退 range 并记录假设。
3. **分色**：框内像素按最近申报颜色归类（RGB 欧氏距离，容差 60）；
   背景白、网格灰、文字黑不属于任何申报颜色，天然被排除。
4. **提取**：折线逐 x 列取颜色行中心（±2px run 的中位，抗锯齿鲁棒）；
   竖棒按 x 连续 run 分棒取顶；>400 点均匀下采样。
5. **重绘**：曲线为 `<path stroke>`、竖棒为路径矩形；刻度/轴名/图例为
   `<text>`（可编辑文本）；网格/轴线为 `<line>`；无 `<image>`、无 base64
   ——位图永不冒充矢量。
6. **诚实性**：框检测失败→failed；系列无匹配像素→0 点+partial；
   假设与估读全部进 uncertainty。

## 5. 六项自检（self_check.py，交付标准）

| 检查 | 内容 |
|---|---|
| run | 三个合成案例端到端运行成功 |
| csv_schema | 表头恰为 `series,x,y`，行可解析为浮点 |
| recovery | 提取值与真值比对，max_abs_err ≤ 阈值（默认 0.35） |
| svg_text | 含可编辑 `<text>` 且轴名文字正确 |
| svg_vector | 数据对象为真矢量 `<path>`，无 `<image>`/base64 |
| determinism | 两次运行 data.csv 字节一致 |

## 6. 实测效果（合成样例，见 example_output.json）

| 案例 | 恢复精度 |
|---|---|
| 双系列线性折线 | max_abs_err 0.076（量程 30，≈0.25%） |
| 三系列对数纵轴 | max_abs_err 0.051（相对误差 <0.5%） |
| 六根竖棒 | max_abs_err 0.028（量程 10，≈0.3%） |
| SVG | 10-11 个 `<text>` 节点（刻度+轴名+图例），每系列 1 条矢量 `<path>` |

## 7. 适用与限制

适用：白底、带坐标框的二维折线图/竖棒图，系列颜色已在 meta 申报。

限制：精度受分辨率与线宽制约；重叠曲线交叉点附近误差略增；堆叠/横棒
不支持；自然照片/工程图纸不在范围。详见 SKILL.md 第 7 节。

## 8. 版本

v1.0.0；schema `drawing05.digitize/v1`；Python ≥3.9 + Pillow ≥9。
