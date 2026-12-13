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
    "required_fields": ["case_id", "status", "figures"]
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
      "require_editable_svg": true
    }
  ]
}
```

字段规则：

- 所有交付路径相对 `/app/output`，使用正斜杠，不得指向输出目录之外。
- `required_files` 汇总合同要求的全部文件；图稿和配置路径还需填入对应字段，以便类型检查。
- `width`、`height` 是要求的 PNG 像素尺寸；合同只约束宽高比时可省略尺寸但保留 `orientation`。
- `orientation` 取 `landscape`、`portrait` 或 `square`。每幅图独立记录，禁止为了系列一致把横图改成竖图。
- `expected_node_count`、`expected_edge_count` 来自案例或人工内容清单，不从待验收 SVG 反推。
- `required_node_ids` 列举需保留的科学节点。`required_edges` 同时记录连线 ID 和起终点，对应 SVG 的 `data-edge-id`、`data-from`、`data-to`。旧字段 `required_edge_ids` 仍可只检查连线 ID，但不能验证方向。
- `required_text` 来自输入，逐字记录；`required_text_occurrences` 额外约束重复标签的次数。审计不判断视觉位置、清晰度和科学关系，仍需人工看图。
- `required_assets` 的 `count` 是该资产在当前图中的指定使用次数。审计核对映射声明；`check_svg_asset_ids` 为 `true` 时还核对 SVG 中 `data-asset-id` 实例数。位图中的实际视觉次数必须目视检查。
- 合同只要求 PNG 时省略 `svg`；只要求 SVG 时省略 `png`。`require_editable_svg` 和 `check_svg_asset_ids` 默认是 `true`。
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

审计器检查：文件存在且位于输出目录；JSON 可解析；`case_id` 和必需字段存在；SVG XML、节点/连线 ID、连线起终点、素材实例标记、文本及重复次数、可编辑元素；PNG 签名和尺寸；SVG/PNG 方向及宽高比；素材映射声明和可用资产哈希。

审计器**不能**判断生成图片中的素材视觉身份、科学语义、连线位置、文字是否重叠或整体美观。因此审计通过后仍须逐张看图，并将源图与结果对照。