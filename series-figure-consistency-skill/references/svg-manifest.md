# 可验证 SVG 科学层清单

`scripts/compose_svg.py` 用于流程图、机制图和对象型示意图的确定性科学层合成。它把**已经核实的**文本、节点、连线、坐标和指定素材写入 SVG，并生成可直接并入 `production_plan.json` 的图稿片段。它不从图像推断科学内容，也不替代案例要求的实际生图调用。

## 调用

```bash
python /skills/weekly-skill/scripts/compose_svg.py \
  --manifest /app/work/FIGURE_ID.manifest.json \
  --output /app/output/figures/FIGURE_ID.svg \
  --plan-fragment /app/work/FIGURE_ID.plan-fragment.json \
  --svg-path figures/FIGURE_ID.svg \
  --png-path figures/FIGURE_ID.png

python /skills/weekly-skill/scripts/render_svg.py \
  --svg /app/output/figures/FIGURE_ID.svg \
  --png /app/output/figures/FIGURE_ID.png \
  --width CONTRACT_WIDTH --height CONTRACT_HEIGHT
```

将 plan fragment 加入总计划 `figures[]`，再补齐案例级 `result`、配置路径和其他必需文件。素材来源及 SHA-256 仍须写入 `asset_map.json`；合成器不代替资产映射。

## Manifest 示例

```json
{
  "figure_id": "signaling-a",
  "width": 1200,
  "height": 800,
  "background": "#F7FAFC",
  "style": {
    "font_family": "DejaVu Sans",
    "font_size_px": 24,
    "text_color": "#17202A",
    "stroke_color": "#34495E",
    "stroke_width_px": 3,
    "node_fill": "#FFFFFF",
    "arrow_color": "#34495E"
  },
  "nodes": [
    {
      "id": "ligand",
      "label": "Ligand",
      "x": 80,
      "y": 250,
      "width": 180,
      "height": 90,
      "shape": "roundrect",
      "rx": 18,
      "fill": "#E8F4F2"
    },
    {
      "id": "receptor",
      "label": "Receptor",
      "x": 480,
      "y": 190,
      "width": 160,
      "height": 160,
      "asset_id": "receptor-v1",
      "asset_path": "/input/assets/receptor.svg",
      "label_position": "below"
    },
    {
      "id": "response",
      "label": ["Cellular", "response"],
      "x": 900,
      "y": 250,
      "width": 200,
      "height": 100,
      "shape": "ellipse"
    }
  ],
  "edges": [
    {
      "id": "ligand-receptor",
      "from": "ligand",
      "to": "receptor",
      "points": [[260, 295], [480, 270]],
      "end_style": "arrow",
      "label": "binds",
      "label_at": [370, 245]
    },
    {
      "id": "receptor-response",
      "from": "receptor",
      "to": "response",
      "points": [[640, 270], [900, 295]],
      "end_style": "arrow"
    }
  ],
  "texts": [
    {
      "text": "Signaling mechanism",
      "x": 600,
      "y": 70,
      "font_size_px": 32,
      "anchor": "middle"
    }
  ]
}
```

## 字段规则

- `width`、`height` 是最终画布像素尺寸；节点 `x`、`y` 是左上角坐标，`width`、`height` 是对象边界框。所有布局来自源图或案例清单，不由合成器猜测。
- 节点 `shape` 支持 `roundrect`、`rect`、`ellipse`、`circle`、`none`。标签默认居中，`label_position` 可取 `center`、`above`、`below`；数组或 `\n` 表示多行原始文本。
- SVG 素材以矢量方式内联并隔离内部 ID；PNG/JPEG 等素材按原字节嵌入，不重绘、不改色。每个实例带 `data-asset-id`，每个节点带 `data-node-id`。
- `asset_path` 绝对路径或相对 manifest 所在目录解析。节点仍需 `asset_id`，其值与 `asset_map.json` 一致。
- 连线 `points` 是折线坐标，至少两个点；`from`、`to` 必须是清单中的科学节点 ID。`end_style` 支持 `arrow`、`bar`、`none`，分别表示箭头、抑制平端和无端点。抑制平端不能误写成普通无箭头线。
- 连线标签需要显式 `label_at`；`texts[]` 用于标题、分区、公式、数值和注释。科学文本按 manifest 原样写入，不自动改写或翻译。
- 单节点/单连线可用 `text` 对象覆盖 `font_family`、`font_size_px`、`fill` 等样式。共享值来自已确认 `style_config.json`，科学语义色和资产内部色允许登记为覆盖项。
- Plan fragment 自动汇总节点/连线 ID、起终点、文本次数、素材实例数及实际允许的样式值。若合同不需要某种格式，在合并计划时删除对应 `svg` 或 `png` 字段。

## 适用限制

- 适用于有明确对象边界和文本清单的示意图，不用于重算数据图、统计图或改变数值坐标。
- 复杂自由曲线、渐变、滤色和高度耦合的源 SVG 应优先直接编辑原矢量文件；不要为使用合成器而简化科学结构。
- 含复杂外部字体、滤镜或跨文件引用的素材应先检查渲染结果。合成器保证清单到 SVG 的确定性映射，不证明清单本身的科学转录正确。
- 生图模型产生的视觉层若与科学清单冲突，不得保留在底层形成重复文字、额外节点或错误连线。
