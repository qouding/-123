# 契约、生产计划与审计

本文件定义 Skill 的**中间验收计划**及无合同字段时的默认输出结构。案例 `/input/case.json` 的 `output_contract` 始终优先。

## 输入发现顺序

1. 读取案例 JSON 与任务书全文，记录实际键名和值，不假设所有案例采用同一套字段名。
2. 找到图稿列表、素材列表、对象—素材关系、保留项、样式规则、输出合同。
3. 将发现结果规范化为下述生产计划。规范化仅用于执行和审计，不回写或替换输入。
4. 若案例合同显式规定了 `result.json` 的字段、路径、状态值或附加元数据，逐项转化为 `result.required_fields`，并在实际结果中保留原字段名和类型。

## `/app/work/production_plan.json`

最小结构：

```json
{
  "case_id": "case-example",
  "required_files": [
    "result.json",
    "asset_map.json",
    "style_config.json",
    "figures/panel-a.svg",
    "figures/panel-a.png"
  ],
  "result": {
    "path": "result.json",
    "required_fields": [
      {"path": "case_id", "type": "string"},
      {"path": "status", "type": "string", "enum": ["completed", "failed"]},
      {
        "path": "figures",
        "type": "array",
        "item_type": "object",
        "item_required_fields": [
          {"path": "figure_id", "type": "string"},
          {"path": "svg", "type": "string"},
          {"path": "png", "type": "string"}
        ]
      },
      {"path": "asset_map", "type": "string"},
      {"path": "style_config", "type": "string"}
    ],
    "figures_path": "figures",
    "figure_id_field": "figure_id",
    "figure_svg_field": "svg",
    "figure_png_field": "png"
  },
  "asset_map": "asset_map.json",
  "style_config": "style_config.json",
  "figures": [
    {
      "figure_id": "panel-a",
      "svg": "figures/panel-a.svg",
      "png": "figures/panel-a.png",
      "width": 1200,
      "height": 900,
      "orientation": "landscape",
      "expected_node_count": 4,
      "required_node_ids": ["input", "encoder", "decoder", "output"],
      "expected_edge_count": 3,
      "required_edges": [
        {"edge_id": "input-encoder", "from": "input", "to": "encoder"},
        {"edge_id": "encoder-decoder", "from": "encoder", "to": "decoder"},
        {"edge_id": "decoder-output", "from": "decoder", "to": "output"}
      ],
      "required_text": ["Input", "Encoder", "Decoder", "Output"],
      "required_text_occurrences": [{"text": "Encoder", "count": 1}],
      "required_assets": [
        {"asset_id": "module-blue", "count": 2}
      ],
      "check_svg_asset_ids": true,
      "style_rules": {
        "allowed_colors": ["#FFFFFF", "#17202A", "#34495E", "#2E86C1"],
        "allowed_font_families": ["Arial"],
        "allowed_font_sizes_px": [20],
        "allowed_stroke_widths_px": [2]
      },
      "require_editable_svg": true,
      "require_png_svg_hash": true
    }
  ]
}
```

字段规则：

- 所有交付路径相对 `/app/output`，使用正斜杠，不得指向输出目录之外。
- `required_files` 汇总合同要求的全部文件；图稿和配置路径还需填入对应字段，以便类型检查。
- `result.required_fields` 的字符串形式只检查存在性；正式执行优先使用 typed field specs：`path`、`type`、`enum`、`item_type` 和 `item_required_fields`。支持 `object`、`array`、`string`、`boolean`、`integer`、`number`、`null`。
- `figures_path` 指向结果中的图稿数组，三个 `figure_*_field` 指定 ID 和文件字段。审计要求结果图稿 ID 集合与计划完全相同、无重复，每图路径等于计划并指向实际文件；合同使用嵌套路径时按实际结构填写。
- `width`、`height` 是要求的 PNG 像素尺寸；合同只约束宽高比时可省略尺寸但保留 `orientation`。
- `orientation` 取 `landscape`、`portrait` 或 `square`。每幅图独立记录，禁止为了系列一致把横图改成竖图。
- `expected_node_count`、`expected_edge_count` 来自案例或人工内容清单，不从待验收 SVG 反推。
- `required_node_ids` 列举需保留的科学节点。`required_edges` 同时记录连线 ID 和起终点，对应 SVG 的 `data-edge-id`、`data-from`、`data-to`。旧字段 `required_edge_ids` 仍可只检查连线 ID，但不能验证方向。
- `required_text` 来自输入，逐字记录；`required_text_occurrences` 额外约束重复标签的次数。审计不判断视觉位置、清晰度和科学关系，仍需人工看图。
- `required_assets` 的 `count` 是该资产在当前图中的指定使用次数。审计核对映射声明；`check_svg_asset_ids` 为 `true` 时还核对可见 SVG 实例的 `data-asset-id` 数。位图中的实际视觉次数必须目视检查。
- `style_rules` 从共享 token 与单图科学语义覆盖汇总允许值，核对 SVG 实际使用的颜色、字体、字号和描边；它不是额外创造一套风格。未约束的键可省略。
- `require_png_svg_hash` 默认在同时交付 SVG/PNG 时为 `true`。PNG 的 `Source-SVG-SHA256` 必须等于最终 SVG 文件哈希，任何 SVG 修改后都要重新渲染。
- 合同只要求 PNG 时省略 `svg`；只要求 SVG 时省略 `png`。`require_editable_svg` 和 `check_svg_asset_ids` 默认是 `true`。可编辑元素和节点审计排除 `defs`、隐藏及全透明元素。
- 可增加 `source_path`、`source_sha256`、`preserve`、`notes` 等工作字段，审计器忽略这些附加字段。

## 默认 result.json

仅当案例没有规定其他结构时使用：

```json
{
  "case_id": "case-example",
  "status": "completed",
  "figures": [
    {
      "figure_id": "panel-a",
      "svg": "figures/panel-a.svg",
      "png": "figures/panel-a.png"
    }
  ],
  "asset_map": "asset_map.json",
  "style_config": "style_config.json",
  "warnings": []
}
```

`case_id` 必须逐字等于输入。`figures` 覆盖合同要求的全部图稿，不列未实际生成的文件。若案例定义 `success` 等其他状态词，使用案例定义。失败或部分完成时按合同写状态和错误详情，不得把未完成标成完成。

## 审计能力与边界

运行：

```bash
python scripts/audit_run.py --plan /app/work/production_plan.json --output /app/output
```

审计器检查：文件存在且位于输出目录；JSON 可解析；必填字段类型、枚举和数组项；`result.json ↔ 计划 ↔ 实际文件` 的图稿 ID 与路径；可见 SVG 节点/连线、起终点、素材实例、文本及重复次数、实际样式属性和可编辑元素；PNG 签名、全 chunk CRC、尺寸、SVG 来源哈希；SVG/PNG 方向及宽高比；素材映射声明和可用资产哈希；以及跨图字体一致性（见下）。

跨图一致性检查（`cross_figure_check`，默认开启）：当 `style_config.json` 声明 `typography.font_family` 与 `fallbacks` 时，若某图 SVG 实际字体与系列字体集合完全无交集、且 `figure_overrides` 未登记该图覆盖，则报跨图漂移。该项只针对「系列字体统一」这一明确信号，刻意不比较语义色、逐图字号或线宽，以免误报；确需整图换字体时登记 `figure_overrides[figure_id].font_family`，或在计划中设 `cross_figure_check: false`。

审计器**不能**判断生成图片中的素材视觉身份、科学语义、连线位置、文字是否重叠或整体美观。因此审计通过后仍须逐张看图，并将源图与结果对照。