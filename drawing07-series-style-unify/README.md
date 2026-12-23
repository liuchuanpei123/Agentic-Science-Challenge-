# series-style-unifier — 使用与方法说明

把一组科研 SVG 插图统一到同一套配色/字体/线宽与素材画法：**确定性变换、
内容零改写、配置可复用**（v1.0.0）。

## 1. 解决什么问题

论文或汇报里的系列插图中，同类对象画法不同、配色不统一、字体不一致；
新增或替换一张图时视觉细节要重调。本 Skill 用一条命令把整组图统一到
style 配置声明的规则，并把声明的素材对象替换为规范素材 SVG——
所有文字标签、布局位置、信息节点原样保留。

## 2. 快速开始

```bash
python scripts/unify.py <case_dir> <out_dir>
# -> out_dir/<figure>_unified.svg、previews/<figure>.png、
#    style_unified.json、assets_map_unified.json、applied_log.json、result.json

python self_check.py    # 交付前自检，须全 PASS
```

## 3. 输入输出

输入（目录内自动发现，字段名多变体兼容）：

- `*.svg`：系列图稿；素材 SVG（按文件名提示与 assets_map 引用识别）；
- `style.json`：`palette`/`colors`、`font_family`、`font_sizes`、
  `stroke_width`、`preview_dpi`、`background`；
- `assets_map.json`：对象→素材映射（`objects/entries` 列表或
  `asset -> keys` 字典均可）；
- `case.json`：`case_id` 与 `output_contract`（result.json 按其填骨架）。

输出：

| 文件 | 内容 |
|---|---|
| `<figure>_unified.svg` | 统一后的可编辑 SVG（矢量图元 + `<text>`） |
| `previews/<figure>.png` | PyMuPDF 栅格预览（150dpi 默认） |
| `style_unified.json` | 已确认并应用的样式配置（复用存档） |
| `assets_map_unified.json` | 素材→各图应用状态（复用存档） |
| `applied_log.json` | 全部变换计数、标签保真、节点数、未匹配项 |
| `result.json` | 按 output_contract 的骨架 + 状态 |

## 4. 方法与关键规则

1. **配色归一**：遍历全部 fill/stroke/stop-color，映射到调色板最近色；
2. **字体归一**：所有 text 节点与 SVG 根统一 font-family，字号吸附阶梯；
3. **线宽归一**：有描边元素统一 stroke-width；
4. **素材嵌入**：assets_map 键匹配对象（id/class/文字，最内层优先），
   素材 SVG 规范化为 `<symbol viewBox>`，以 `<use>` 嵌入原位置并自适应
   尺寸；对象内文字标签逐字保留；
5. **诚实日志**：未命中/缺失素材、渲染失败全部如实记录，绝不伪造；
6. **复用**：`style_unified.json` / `assets_map_unified.json` 即"已确认
   规则"，新图加入系列时作为输入重跑即可自动沿用。

## 5. 自检（self_check.py，交付标准）

镜像题目公开 input_manifest 的两种案例结构（01-01 仅样式、01-03
样式+素材映射+素材 SVG），各跑一次完整管线并验证：

- 工件齐全：2 张 unified SVG + 2 张真 PNG（魔数校验）+ 3 类配置/日志文件；
- 内容保真：文字标签逐字一致（labels_preserved 全 true）、节点数记录；
- 风格统一：输出 SVG 中所有颜色 ∈ 调色板、所有字体 = 声明字体；
- 素材保真：`<use>` 引用三个素材 symbol，missing/unmatched 为空；
- 结果契约：result.json 的 case_id 与 output_contract 全部字段非空；
- 确定性：两次运行 SVG 字节一致。

## 6. 实测效果

- 合成案例（3 阶段流程图 × 2，含 30 处杂色、3 种杂字体、3 类仪器对象）：
  30 个颜色全部映射入调色板、字体全量统一、3 类素材全部命中嵌入、
  标签零改动；PNG 预览 1584×667 真实渲染；
- 视觉核验：图标正常绘制、配色协调、字号层级清晰、中文标签无乱码；
- 两次运行字节一致。

## 7. 适用与限制

适用：SVG 系列图的风格统一与素材复用；不要求创造科学内容。

限制：素材定位依赖元素坐标声明，纯 path 对象不替换（如实报告）；
调色板需完整声明语义色；节点数会因素材嵌入增加（`<use>`/`<symbol>`），
文本节点数不变。详见 SKILL.md 第 7 节。

## 8. 版本

v1.0.0；Python ≥3.9；SVG 解析标准库，PNG 预览 PyMuPDF（预装）。
