# 素材映射与样式配置

以下结构用于案例未规定格式时。配置必须描述本次实际使用的资产和样式，不得写成尚未执行的意图。

## asset_map.json

```json
{
  "version": "1.0",
  "case_id": "case-example",
  "assets": [
    {
      "asset_id": "module-blue",
      "object_id": "processing-module",
      "kind": "provided",
      "source_path": "/input/assets/module-blue.png",
      "output_path": null,
      "sha256": "<64 lowercase hex characters>"
    }
  ],
  "figures": [
    {
      "figure_id": "panel-a",
      "objects": [
        {
          "object_id": "processing-module",
          "asset_id": "module-blue",
          "count": 2
        }
      ]
    }
  ]
}
```

规则：

- `asset_id` 在配置中唯一且跨图稳定；同一科学对象使用同一资产，除非案例明确指定不同状态或变体。
- `kind` 建议取 `provided`、`reference-derived` 或 `generated`，区分组织方素材、从参考图取得的素材和新生成素材。
- `source_path` 记录可追溯来源；`output_path` 仅在实际交付该资产时填写，并相对 `/app/output`。两者至少一个可用。
- SHA-256 对应当前复用的资产文件。源文件仍可读取时，审计器会核对；不能只记录预期哈希。
- `figures[].objects[]` 是对象到资产的明确映射，`count` 是该图中的指定次数。无资产的新节点也要保留 `object_id`，并用 `asset_id: null` 明确表示，不得随意借用其他对象素材。
- 最终 SVG 的每个素材实例标注 `data-asset-id`，出现次数必须与当前图的映射一致；连线同时标注 `data-edge-id`、`data-from`、`data-to`。这些属性不改变外观，用于跨图复用和结构审计。
- 新增图向 `figures` 追加条目；替换图只修改合同指定的对象。已有无关映射、资产 ID 和哈希保持不变。

## style_config.json

```json
{
  "version": "1.0",
  "case_id": "case-example",
  "reference": {
    "figure_id": "style-reference",
    "path": "/input/reference/style.png"
  },
  "canvas": {
    "background": "#FFFFFF",
    "preserve_individual_orientation": true
  },
  "palette": {
    "text": "#17202A",
    "stroke": "#34495E",
    "accent": "#2E86C1",
    "secondary": "#E67E22"
  },
  "typography": {
    "font_family": "Arial",
    "fallbacks": ["Helvetica", "sans-serif"],
    "sizes_px": {
      "title": 28,
      "label": 20,
      "annotation": 16
    }
  },
  "stroke": {
    "width_px": 2,
    "linecap": "round",
    "linejoin": "round"
  },
  "icon": {
    "rendering": "flat-vector",
    "corner_radius_px": 8,
    "shadow": "none"
  },
  "figure_overrides": {
    "panel-a": {}
  }
}
```

规则：

- 示例色值、字体和尺寸不是强制默认值；必须从案例规则或参考图提取。未规定时才采用 Skill 的简洁矢量默认风格。
- 色值统一为大写六位或八位十六进制；有透明度时明确记录，不在不同图里混入近似色。
- 字体必须是运行环境实际可用或有可靠回退的字体，且**覆盖图中全部字符的字形**——用 `scripts/probe_glyphs.py` 校验，缺字（会渲染成方框）时换环境支持的 CJK 字体。所有图共享字号层级；因画布尺寸不同等比缩放时，在覆盖项中记录比例，而非随意改变层级。
- `figure_overrides` 只保存科学表达必需的差异，例如既有语义色、原图方向或特殊线型。普通装饰差异应消除。
- 热图、相图、流程状态等具有科学含义的颜色，记录其语义映射并保持不变；不得把色板统一理解为所有图使用相同类别颜色。
- 后续新增/替换图先读取此配置和资产映射，再生成。配置是复用来源，已验收图只是辅助风格参考。

## 目视复核清单

每幅图逐项回答“是/否”，任何“否”都需修正或如实报告：

1. 指定对象是否使用了映射中的资产，且次数正确？
2. 是否误带入参考样式图的节点、标签或其他科学内容？
3. 标签、公式、数值、单位、上下标是否与源图逐字一致且清晰？
4. 节点、连线、箭头方向、分组和布局方向是否完整？
5. 同一对象跨图的形状、图标、线宽、颜色和字体是否一致？
6. SVG 与 PNG 是否来自同一最终版本，是否无外部临时资源依赖？
