# SUBMISSION — 科研绘图·曲线图片的数据恢复与可编辑重绘（S05）

作品：**curvedigitize-svg** —— 确定性曲线图数据恢复 + 真矢量重绘 Skill（v3.0.0）

## 好任务

历史资料整理中只剩一张 PNG/JPG 曲线图、源数据与作图文件全部丢失的场景
非常常见：想调整坐标、配色或字体无从下手，数据也无法二次分析。
本 Skill 面向其中输入输出最明确的一类：**二维折线图与竖棒图**
（横轴线性；纵轴线性、对数或按坐标框高度比例），配合 meta.json 的坐标
刻度与系列颜色说明，一条命令完成"像素→数值"恢复与"位图→矢量"重绘，
产出 data.csv（表头 series,x,y）与 figure.svg（文字可编辑、数据对象为
真实矢量）。v2 支持常见真实图稿变化：完整或仅有左/下坐标轴、灰色轴线、
透明背景 PNG、JPEG 压缩、抗锯齿细线、meta 字段命名变体、命名颜色/RGB
数组、每系列独立图表类型（线棒混排）。不处理自然照片、概念插画、复杂
工程图纸；恢复的是图片中可辨认的数据，不是找回原始测量记录——这一边界
在 Skill 与输出中明确声明。

## 好作品

入口 `SKILL.md`；主脚本 `digitize.py` 位于**包根目录**，与平台调用约定
`digitize.py <图片> <meta.json> <输出目录>` 完全一致（`scripts/digitize.py`
保留为兼容 shim）；另有自检脚本与 13 案例合成样例生成器。管线五步，
全部确定性、零模型调用：

1. **轴线检测**：找细、长、低饱和度的直线定位坐标轴（兼容灰框、部分轴；
   缺失框边用脊柱端点补全），饱和度过滤避免把水平数据曲线误判为轴线；
2. **刻度拟合标定**：在轴线外侧检测垂直连续且邻域孤立的刻度短线
   （低饱和度墨迹、避开轴线边框，排除文字与彩色对象误判），与 meta 刻度值
   按排序配对做最小二乘拟合（对数轴在 log10 空间拟合）；密集网格铺满框边
   时等差跨步配对；不匹配或残差过大时回退 meta range / 首末刻度贴框边 /
   默认值并记 uncertainty；proportional 轴按框高映射 [0,1]；
3. **系列分离**：框内像素按最近申报颜色归类，抗锯齿像素按"白→颜色"
   混合线段距离匹配（纯背景一律拒绝），背景/网格/文字天然不串色；
4. **数据提取**：折线逐 x 列取最大连续 run 中心 + 左右窗口中位数过滤
   + x 聚类剔除孤立片段；**图例框程序化检测并整体排除**（其内部像素
   不参与提取）；竖棒按 x run 分棒且要求触底（排除悬空图例色样），
   sticks 细竖棒最窄 1px 棍身；
5. **矢量重绘**：曲线 `<path>`、竖棒路径矩形、刻度/轴名/图例全部
   `<text>`、网格 `<line>`；无 `<image>`、无 base64——位图永不冒充矢量。

复用到新案例：准备图片 + meta.json，运行一条命令即可；任何失败路径
（框检测失败、依赖缺失、未捕获异常）都写出合法工件并如实报告 failed，
绝不补造数据。

## 好效果

用 `examples/make_sample.py` 生成 13 个携带真值的合成案例
（线性双系列、对数三系列、竖棒、灰色部分轴、透明背景、命名颜色+线棒
混排、扁平字段变体、2x 降采样抗锯齿细线、JPEG、官方扁平契约×3
[xlabel/ylabel/title 线图、kind=sticks、y_ticks=[] 比例轴]、无轴负例），
`self_check.py` 端到端实测，**全部 PASS**（示例输出节选见
examples/example_output.json，标注 EXAMPLE）：

- **恢复精度**：多数案例 max_abs_err ≤ 0.25% 量程；对数轴相对误差 ≤4%；
- **matplotlib 真实渲染验证**：默认样式（自动刻度、图例、抗锯齿）下
  tick_fit 标定正确；官方契约样例（含图例遮挡曲线、自动刻度密度）下
  y 量程内 max_abs_err 0.013，sticks 误差 0.007，比例轴误差 0.002；
  图例框被程序化检出并排除，其遮挡区如实缺列、不产出幻影点；
- **SVG 文字完整性**：xlabel/ylabel/title/刻度/图例均以原生 `<text>`
  写入（官方契约要求 SVG 文字可读）；**每一个 meta 声明的刻度值都保证
  出现在 `<text>` 里，包括贴框边的 0 刻度**（边界容差 ±2px + 标签位置
  钳制在画布内），自检对每个案例逐刻度断言；
- **示例输出**：`example/data.csv` 与 `example/figure.svg` 为真实运行
  产物（官方扁平契约合成案例），二者与自检使用同一管线；
- **SVG 可编辑性**：程序化验证每个 SVG 含 `<text>` 与真矢量 `<path>`，
  `<image>`/base64 均不存在；
- **CSV 契约**：表头恰为 `series,x,y`，全部行可解析；
- **确定性**：两次运行 data.csv 字节一致；
- **入口兼容**：包根 `digitize.py` 与 `scripts/digitize.py` 均实测可运行；
- **诚实失败**：无轴图按预期 status=failed，工件（空表头 CSV、说明性
  SVG、failed result.json）完整，未编造数据。

已知限制（如实说明）：精度受原图分辨率与线宽限制；meta 刻度与图中实际
刻度不一致时标定退化（result.json 的 calibration.method 与 uncertainty
如实标注）；重叠曲线交叉点附近误差略增；竖棒仅支持矩形；未申报颜色的
元素一律不提取。以上均写入 SKILL.md 第 7 节，未做过的检查不声称。

## 提交材料清单

```
SKILL.md                       Skill 本体（frontmatter/调用/方法/异常/限制）
README.md                      使用与方法说明
digitize.py                    主脚本（包根目录，与平台调用约定一致）
scripts/digitize.py            兼容 shim
self_check.py                  十三案例自检
examples/make_sample.py        合成样例生成器（13 案例 + 真值）
examples/example_output.json   示例输出说明（标注 EXAMPLE）
example/data.csv               示例输出：官方扁平契约合成案例的恢复数据表
example/figure.svg             示例输出：同一案例的重绘矢量图（含全部刻度/轴名/图例 <text>）
SUBMISSION.md                  本文件
```

全部为 UTF-8 文本文件（无二进制/图片，符合提交规则），无凭证、无预制答案；
运行期依赖 Pillow + numpy（评测环境随 matplotlib 预装）。

## 作品链接

GitHub（公开仓库，免登录可看）：
https://github.com/liuchuanpei123/Agentic-Science-Challenge-/tree/main/drawing05-curve-digitize
