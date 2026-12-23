---
name: artwork-export-preflight
description: >-
  Export a scientific figure to a journal's technical specification and
  preflight the actual exported file. Use when a task provides a matplotlib
  figure script (a make_figure() function returning a Figure) plus a
  requirements JSON (file_name/format/width_mm/max_height_mm/dpi/color_mode/
  compression/transparency_allowed/fonts/min_line_width_pt/max_file_size_mb)
  and asks for a compliant TIFF/PDF/EPS artwork plus a measured preflight
  report. Renders at the required size, bumps stroke widths to the minimum,
  flattens alpha onto white, embeds TrueType fonts (or converts text to
  outline paths), upsamples embedded bitmaps to the required dpi, then
  measures the real file (Pillow TIFF tags, PyMuPDF PDF objects, EPS operator
  parsing) to write preflight.json with required/measured/pass per check.
  Do not use for creating figures from scratch, editing figure data, or
  formats other than TIFF/PDF/EPS.
---

# artwork-export-preflight — 规范导出与文件预检

## 1. 用途与适用条件

给一份"画图脚本 + 期刊技术要求"，产出**合规导出的图文件**与**基于实际文件
量测的预检报告**：

- 输入：`要求.json`（12 字段规范）+ 作图脚本（提供 `make_figure()` 返回
  matplotlib Figure；不改作图脚本）；
- 输出：`<file_name>` 图文件（TIFF/PDF/EPS）+ `preflight.json`
  （required/measured/pass + all_pass）+ `result.json`；
- 适用：期刊投稿图导出（单栏 80–90mm / 双栏 170–190mm、dpi 300–1200、
  RGB/CMYK/灰度、LZW、字体嵌入/转曲、最细线宽、透明度拼合、文件大小上限）。

不适用：从零创建图稿、修改图的数据内容、TIFF/PDF/EPS 之外的格式。

## 2. 依赖与安装

Python 3.9+；`matplotlib`、`Pillow`、`pymupdf`（`fitz`）、`numpy`（均为评测
环境预装库）；无外部程序（不依赖 Ghostscript/Inkscape）、无网络、确定性运行。

## 3. 调用方式（与评测契约一致）

```bash
python export_artwork.py <要求.json> <作图脚本.py> <输出目录>
```

输出目录生成：

| 文件 | 内容 |
|---|---|
| `<file_name>` | 按规范导出的 TIFF/PDF/EPS |
| `preflight.json` | 实测预检报告（每项 required/measured/pass，all_pass 汇总） |
| `result.json` | 状态、实测值汇总、notes、case 字段 |

交付前自检（题面公开样例 + 六个扩展案例，须全 PASS）：

```bash
python self_check.py
```

## 4. Agent 工作流程

1. **读要求**：确认 file_name/format/尺寸/dpi/色彩/压缩/透明度/字体/线宽/
   大小上限 12 项；
2. **运行 export_artwork.py 一条命令**，内部自动完成：
   - 尺寸重设（width_mm 精确 ±0.5mm，纵横比保持、受 max_height 约束；
     空间不足时字号适当缩小保证文字完整在图幅内）；
   - PDF/EPS：细于 min_line_width_pt 的描边（全图 findobj 遍历：网格/刻度/
      图例框/柱边/spines/tick 线/marker 边）加粗到下限；
      **先**做透明度拼合**再**转曲，保证字形路径也是不透明的：alpha<1 的
      颜色按 `c_out = alpha*c + (1-alpha)*1.0` 白底拼合（全图遍历
      Line2D/Patch/Collection/Text/RGBA 位图，含图例框 framealpha）；
      fonts=embed 时 `pdf/ps.fonttype=42`（TrueType 嵌入，可提取文字）；
      fonts=outline 时全部 Text 转矢量字形路径（bbox 中心对齐 + 标准旋转，
      实测无字体无文字）；内嵌位图（imshow/颜色条）按 dpi 上采样
      （`savefig(dpi=要求dpi)` 自动完成）；
    - TIFF：按 dpi 真实栅格化 → Pillow 色彩转换（RGB/CMYK/L）→
      LZW/无压缩 → 写 dpi 标签；带 Alpha 通道的渲染结果先白底合成
      再转换，无 Alpha 通道；
3. **核对 preflight.json**（全部为对导出文件的直接量测，不是抄配置）：
   - TIFF：Pillow 读文件头/标签（XResolution、259 压缩、mode）；
   - PDF：PyMuPDF 读页数/MediaBox/字体表/笔画宽度/绘图透明度/
     内嵌位图有效分辨率（像素宽 ÷ 显示英寸）；
   - EPS：逐行解析 PostScript（%%BoundingBox、`setlinewidth` 算子、
     FontType、colorimage 前的 scale 得位图有效 dpi）；
4. **诚实性**：任何一项不达标，preflight 如实写 false、all_pass=false；
   但无论预检结果如何，只要预检报告已写出，进程退出码均为 0（报告内容
   才是评分依据，退出码不传递额外信息）；任何异常都会兜底写出
   preflight.json + result.json（status=failed + error）而不中断；
   没有"验证过外部软件兼容"这类声明（从未在外部软件中运行，就不会声称）；
   位图上采样只在 preflight 里报"有效分辨率达标"，不声称恢复原生细节。

## 5. 关键判定规则

| 检查 | required | pass 条件 |
|---|---|---|
| format | TIFF/PDF/EPS | 文件头真实匹配（II*/MM*、%PDF-、%!PS-Adobe+EPSF）且 PDF 单页 |
| width_mm | 数值 | 实测 \|Δ\| ≤ 0.5mm |
| height_mm | ≤ 上限 | 实测 ≤ max + 0.5mm |
| dpi (TIFF) | 数值 | 标签值误差 ≤0.5 |
| dpi (PDF 内嵌位图) | ≥ 要求数值 | min(位图有效分辨率) ≥ 要求 |
| color_mode | RGB/CMYK/Grayscale | Pillow mode 实测一致 |
| compression | LZW | TIFF 标签 259=5 |
| transparency | none | TIFF 无 Alpha 通道；PDF 绘图 fill/stroke opacity 均=1；EPS 无 /CA /ca 算子 |
| fonts | embed | PDF 无 Type3 且文字可提取；EPS 无 FontType 3 |
| fonts | outline | 无字体且无可提取文字 |
| min_line_width_pt | ≥ 数值 | 实测最小描边宽度 ≥ 值−0.02 |
| file_size_mb | ≤ 数值 | 字节数 / 1048576 实测 |

## 6. 异常处理

| 情况 | 行为 |
|---|---|
| 作图脚本无 make_figure() | 报错退出（不猜图） |
| 高度超限 | 截到 max_height，纵横比变化记入 result.notes |
| 文字溢出图幅 | 字号最多三轮 ×0.92 缩小 + tight_layout 重排 |
| TIFF 文件超大小上限 | 如实 fail（LZW 已是允许的最高压缩） |
| 要求 JSON 缺刻度类字段 | 用字段默认值并在 checks 中按实测量测 |

## 7. 限制

- outline 模式用 TextPath 重绘文字：位置经像素级验证与原文字一致
  （IoU 列位置完全相同），但极端多行/带 offset 的复杂 Text 布局可能有
  亚像素差异；
- EPS 内嵌位图 dpi 由 PostScript 算子解析得出，仅覆盖 matplotlib 生成的
  常见 colorimage 写法；
- 不在外部软件（如投稿系统）中实际运行，故 preflight 从不声称
  "已验证该软件兼容"。

## 8. 文件清单

```
export_artwork.py            入口脚本（评测器直接运行；标定/调整/导出/预检全流程）
self_check.py                 自检（公开样例A/B + 6 个扩展案例 + 确定性）
examples/fig_example.py       题目公开示例作图脚本
examples/要求_示例A.json      TIFF 600dpi LZW 要求示例
examples/要求_示例B.json      PDF embed 要求示例
examples/example_output.json  示例输出（标注 EXAMPLE）
SKILL.md / README.md / SUBMISSION.md
```
