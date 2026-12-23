# SUBMISSION — 科研绘图·规范导出与文件检查（S06）

作品：**artwork-export-preflight** —— 按期刊规范导出 + 真实文件量测预检（v1.1.0）

## 好任务

科研图导出被投稿系统"技术预检"退回是高频事故：实际分辨率不够、色彩模式
不符、TIFF 带透明通道、PDF 字体是 Type 3 没嵌入、网格线细于 0.5pt、
置信带 alpha 不被接受、宽度不是栏宽——每家期刊要求都不同，人工逐项核对
费时且容易漏。本 Skill 面向其中输入输出最明确的一类：给定期刊技术要求
（12 字段 JSON）与组里的 matplotlib 作图脚本（make_figure() 返回 Figure），
一条命令导出合规的 TIFF/PDF/EPS，并对**实际导出的文件**逐项量测出
preflight.json（required/measured/pass + all_pass）。不处理从零创建图稿、
修改图的数据内容、或三种格式之外的导出。

## 好作品

入口 `export_artwork.py` 位于提交包根目录（评测器按
`python export_artwork.py <要求.json> <作图脚本.py> <输出目录>` 直接运行，
无需 AI 运行时现写脚本）。设计核心是**导出与量测分离**——导出侧只做
题目允许的调整，量测侧只认文件：

- **导出侧**：① 尺寸重设（width_mm 精确，PDF/EPS 由英寸×72pt 的
  MediaBox/BoundingBox 保证；TIFF 由像素数÷dpi 标签反算），高度受
  max_height 截断、纵横比尽量保持，文字溢出时字号三轮×0.92 缩小重排，
  保证图幅完整不裁边；② PDF/EPS 的全部描边（网格/刻度/spines/柱边/
  图例框）加粗到 min_line_width_pt，lw=0 集合置 edgecolor=none 避免
  0 宽描边；③ alpha<1 颜色按 `c_out=a*c+(1-a)*1.0` 白底拼合（含
  图例框默认 framealpha=0.8 这个隐形坑），TIFF 无 Alpha 通道；
  ④ fonts=embed 用 fonttype=42 嵌 TrueType；fonts=outline 把全部
  Text 经 TextPath 转矢量字形路径（bbox 中心对齐+标准旋转）；
  ⑤ 内嵌位图按要求 dpi 上采样（savefig(dpi)）。
- **预检侧**（无一项抄配置或信 matplotlib 设置）：TIFF 用 Pillow 读
  文件头/标签（282/283 dpi、259 压缩、mode、Alpha 探测）；PDF 用
  PyMuPDF 读页数/MediaBox/字体表（Type3 检测）/文字可提取性/
  get_drawings 的最小描边宽与透明度/get_images+get_image_rects 的位图
  有效分辨率；EPS 逐行解析 PostScript（BoundingBox、setlinewidth 算子、
  FontType、colorimage 前 scale 算子）。未达标项如实写 false、
  all_pass=false；预检报告写出后进程退出码恒为 0，异常时兜底写出
  failed 报告而不中断。

复用到新案例：换一份要求 JSON 与作图脚本，同一条命令。

## 好效果

用题目公开样例（fig_example.py + 要求_示例A/B.json）与六个自造扩展案例
实测（命令与结果节选见 examples/example_output.json，标注 EXAMPLE；
self_check.py 可完整复跑）：

- **样例 A**（TIFF 600dpi LZW RGB 85mm）：7 项全过——实测宽 84.963mm、
  dpi 标签 600.0、压缩 LZW、无透明通道；
- **样例 B**（PDF embed 89mm 0.5pt）：7 项全过——TrueType 嵌入且文字
  可提取、最细描边实测 0.5pt、无透明（图例框 0.8 alpha 被拼合后实测
  opacity=1）；
- **扩展**：PDF outline（无字体、无可提取文字）、EPS embed（FontType 42）、
  TIFF CMYK/Grayscale、PDF 低分辨率热图（内嵌位图实测有效分辨率 ≥600dpi）、
  imshow alpha=0.9 的 TIFF（无 Alpha 通道）——全部 all_pass；
- **确定性**：同输入两次导出 TIFF 字节一致；
- **outline 文字定位**：用像素级客观对比（参考渲染 vs 转曲渲染的暗像素
  列位置）验证 X 轴标签与旋转 90° 的 Y 轴标签位置一致、字母无镜像。

已知限制（如实说明）：EPS 内嵌位图 dpi 解析仅覆盖 matplotlib 常见
colorimage 写法；outline 的复杂多行 Text 可能有亚像素差异；从未在
外部投稿系统中实际运行，preflight 从不声称"已验证该软件兼容"；
位图上采样只报"有效分辨率达标"，不声称恢复原生高分辨率细节。

## 提交材料清单

```
export_artwork.py            入口脚本（评测器直接运行）
self_check.py                 自检脚本
examples/fig_example.py       题目公开示例作图脚本
examples/要求_示例A.json      公开示例要求（TIFF）
examples/要求_示例B.json      公开示例要求（PDF）
examples/example_output.json  示例输出（标注 EXAMPLE）
SKILL.md / README.md / SUBMISSION.md
```

全部为 UTF-8 文本文件（符合"只收文本类"规则），无凭证、无预制答案；
运行期仅依赖评测环境预装的 matplotlib/numpy/Pillow/pymupdf。
