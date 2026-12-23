# artwork-export-preflight — 使用与方法说明

科研图稿按期刊规范导出 + 对真实文件做技术预检：**导出一条命令，
预检全部量测自实际文件**。

## 1. 解决什么问题

图在作图软件里预览正常、导出后被投稿系统退回：说是 600dpi 实际不够、
RGB/CMYK 不符、TIFF 带透明通道、字体是 Type 3 没嵌入、最细的网格线
低于 0.5pt、置信带的 alpha 不被接受、宽度不是栏宽。每家要求都不同，
人工逐项核对费时且容易漏。本 Skill 给"要求 + 作图脚本"，一条命令产出
合规文件与逐项实测的 preflight.json。

## 2. 快速开始

```bash
# 依赖：matplotlib / numpy / Pillow / pymupdf（评测环境均已预装）
python export_artwork.py 要求.json 作图脚本.py out/
# -> out/<file_name>、out/preflight.json、out/result.json

python self_check.py    # 交付前自检（公开样例A/B + 6 扩展案例），须全 PASS
```

`examples/` 内含题目公开的示例作图脚本与两份要求（TIFF/PDF 各一），
`example_output.json` 是对它们真实运行的 preflight 节选
（**标注 EXAMPLE，示意用途**）。

## 3. 方法（导出与量测分离，量测只认文件）

### 导出侧（只做题目允许的调整）

1. **尺寸**：figsize 改为 width_mm/25.4（误差 ≤0.5mm 的根源：PDF/EPS 的
   MediaBox/BoundingBox = 英寸×72pt 精确；TIFF 像素 = 英寸×dpi 后由
   dpi 标签反算）；高度按纵横比、受 max_height 截断；文字溢出时字号
   ×0.92 最多三轮缩小 + tight_layout 重排（文字完整不裁边）。
2. **线宽**（PDF/EPS）：遍历 lines/gridlines/ticklines/spines/patches/
   collections/legend 框，lw < min_line_width_pt 的加粗到下限；
   lw=0 的集合直接 edgecolor=none（避免 0 宽描边写入文件）。
3. **透明度**：alpha<1 的线/填充/位图按 `c_out = a*c + (1-a)*1.0` 拼合
   成白底等效不透明色（含图例框 framealpha=0.8 这个隐形坑）；
   TIFF 白底无 Alpha 通道。
4. **字体**：embed → `pdf/ps.fonttype=42`（TrueType 嵌入、文字可提取）；
   outline → 全部 Text 经 TextPath 转矢量字形路径（bbox 中心对齐 +
   标准旋转；已用像素级 IoU 对比验证与原文字位置一致）。
5. **位图**：`savefig(dpi=要求dpi)` 使 imshow/颜色条内嵌位图按该 dpi
   上采样（只是插值上采样，preflight 只报"有效分辨率达标"，从不声称
   恢复原生细节）。

### 预检侧（全部读实际文件，与 matplotlib 设置无关）

- **TIFF**（Pillow）：文件头 II*/MM*、tag 282/283（XRes/YRes 有理数）、
  tag 259（压缩：5=LZW）、mode（RGB/CMYK/L）、Alpha 通道探测；
- **PDF**（PyMuPDF）：页数、MediaBox→mm、`get_fonts()`（Type3 检测）、
  `get_text()`（可提取性）、`get_drawings()` 的 width（最小描边 pt）与
  fill/stroke opacity（透明度）、`get_images()+get_image_rects()`
  （位图有效分辨率）；
- **EPS**（PostScript 解析）：%!PS-Adobe+EPSF 文件头、
  %%BoundingBox/HiResBoundingBox（尺寸 pt）、`setlinewidth` 算子集合
  （最小线宽）、`/FontType 3/42`（字体）、colorimage 前 `scale` 算子
  （位图有效 dpi）。

## 4. 实测记录（全部可复现，命令见 self_check.py）

| 案例 | 结果 |
|---|---|
| 公开样例 A（TIFF 600dpi LZW RGB 85mm） | 7/7 PASS：宽 84.963mm、dpi 600.0、LZW、无透明 |
| 公开样例 B（PDF embed 89mm 0.5pt） | 7/7 PASS：TrueType 嵌入、min_line_width 0.5、无透明 |
| PDF outline（文字全转曲） | PASS：无字体、无可提取文字、线宽 ≥0.3pt |
| EPS embed | PASS：FontType 42、线宽 ≥0.5pt |
| TIFF CMYK / Grayscale LZW | PASS：mode 实测一致 |
| PDF 低分辨率热图 | PASS：内嵌位图实测 ≥600dpi |
| imshow alpha=0.9 的 TIFF | PASS：无 Alpha 通道（拼合） |
| 确定性 | 同输入两次导出 TIFF 字节一致 |
| outline 文字定位 | 像素级对比：参考 vs 转曲文字暗像素列完全一致（含旋转 90° Y 标签） |

已知限制：EPS 位图 dpi 解析仅覆盖 matplotlib 常见 colorimage 写法；
outline 复杂多行 Text 可能有亚像素差异；从未在外部投稿系统中运行，
因此 preflight 从不声称"已验证该软件兼容"。详见 SKILL.md 第 7 节。

## 5. 版本

v1.1.0；schema `drawing06.export/v1`；Python ≥3.9 +
matplotlib/numpy/Pillow/pymupdf（均为预装库）。

v1.1.0 变更：透明度拼合提前到文字转曲之前（转曲字形路径也保证不透明）；
线宽加粗与拼合改为全图 findobj 遍历（覆盖 fig 级图例、annotation、
marker 边、RGBA 位图）；TIFF 渲染结果带 Alpha 时先白底合成再转换；
预检报告写出后退出码恒为 0，异常兜底写 failed 报告。
