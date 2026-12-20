# `deck_spec.json` 与可编辑构建规范

本文对应当前 `scripts/build_deck.py`。它规定数据接口，不替 Agent 生成科研内容。正式规格必须来自当前案例；`example_only: true` 会被构建器拒绝，不能直接改名复制示例。研究角色、页/视觉 ID、结构化讲稿与 PDF 保真诊断另见 **[`story-and-fidelity.md`](story-and-fidelity.md)**。

## 1. 顶层字段与基本流程

常用顶层字段：

| 字段 | 含义 |
|---|---|
| `case_id` | 与当前 `case.json` 完全一致。 |
| `slide_count` | 最终页数约束；与实际页数不同时构建报错。 |
| `story` | 真实学术案例必需的研究角色、关键结果与结论依赖；完整规则见主线规范。 |
| `default_layout` | 页面未指定 `layout` 时的真实模板布局名或全局零基索引。 |
| `default_body_font_pt`、`min_body_font_pt` | 正文字号初值与下限；页面字段可覆盖。 |
| `preserve_template_slides` | 仅模板模式；默认 `false`，即排除模板自带示例页。 |
| `prune_unspecified` | 仅起始稿模式；默认 `false`。只有任务允许删除页时才设为 `true`。 |
| `uncertainties` | 全局、具体且可复核的限制。 |
| `slides` | 按预期输出顺序排列的页对象数组。 |

路径规则：`figures[].path` 若是相对路径，以规格文件所在目录解析，不使用调用命令的当前目录。模板/起始稿和输出必须是不同文件，输入不可被覆盖。图片、表格、图表的失败写入 `build_report.json.errors`，不能靠退出码之外的猜测认定成功。

## 2. 页面字段

每页可使用：

- `id`：稳定且整册唯一的页面标识，供研究角色、讲稿引用和过渡使用。
- `layout`：新页的模板布局。优先精确名称；也接受 `{"name": "..."}` 或 `{"index": 0}`。全局索引跨所有母版从零计数。重名布局不会被静默任选。
- `source_slide`：起始稿的 **1 基页码**，只允许与 `--starting-deck` 同用。一个源页在一次构建中不可重复映射。
- `action`：有 `source_slide` 时默认 `edit`；支持 `edit`、`keep`、`replace`、`delete`。无源页的新页默认 `append`。
- `title`、`subtitle`、`bullets`、`takeaway`、`notes`、`notes_beats`、`duration_sec`、`evidence`、`uncertainties`。
- `bullets[]`：`text`、0–4 级 `level`、`claim_ids`、`bullet`。结构化 takeaway 使用 `{"text": "...", "claim_ids": [...]}`；讲稿 beat 的字段与时间约束见主线规范。
- 所有 `claim_ids` 必须能在本页 `evidence` 中找到。每条 evidence 至少被一个 bullet、结构化 takeaway 或 speaker beat 引用；不能只把 ID 放在证据账本里而不进入当前页内容或备注。
- 被讲稿指向的 `figures[]`、`tables[]`、`charts[]` 使用页内唯一 `id`，beats 通过 `visual_ids` 引用当前页实际对象。
- `body_placeholder_index`：选择同类正文占位符的零基序号。
- `clear_body`：无新 bullets 时清除正文占位符内容。
- `layout_mode`：`text`、`figure`、`text_figure`、`two_figures` 或 `takeaway`。模式与实际 bullets/visuals 冲突会报错，不静默丢内容。
- `text_width_ratio`：图文并排时文本占比，构建器限制在 0.25–0.65。
- `body_font_pt`、`min_body_font_pt`、`title_font_pt` 等页面级排版参数。
- `title_color`、`subtitle_color`：可选的 6 位十六进制 RGB（如 `"FFFFFF"`），写入标题/副标题占位符的每个文本 run。模板母版的标题样式可能覆盖布局颜色，深色封面应显式指定并查看渲染结果。
- `mapped_existing_text`：登记保留或重建后已存在于 PPTX 的正文/表格文本，详见 `evidence-spec.md`。

构建器不自动把标题、普通字符串 takeaway 或备注提升为科学证据，也不判断一项主张是否被原文蕴含。结构化 takeaway/beat 只建立本地引用关系，科学支持仍须逐条阅读原文。

## 3. 模板新建与起始稿改写的边界

### `--template`

从 `Presentation(template_path)` 创建页面，新增页继承目标模板的母版、布局、占位符、主题与画布。模板原有页面默认视作示例页并排除；`preserve_template_slides=true` 只在任务明确要求时使用。`source_slide` 在模板模式无效。

### `--starting-deck`

在原包上编辑，源页的现有布局默认保留。指定页按规格排序，未指定原页默认留在后面并标为待证据复核；它们不是“已审查保留”。删除通过 `action: "delete"` 或经任务授权的 `prune_unspecified` 发生，修改记录必须能追到原页。

可用于定点清理的字段：

- `remove_shape_ids`：按当前源页 shape id 删除；
- `remove_shape_names`：删除同名对象，找不到会记 warning；
- `retain_shape_ids`：配合 `replace_content` 显式保留业务对象。

shape id 是当前 PPTX 页内的运行时整数标识，不是跨页、跨文件稳定的语义 ID。先用 `pptx_inventory.py` 读取实际值。

**原位适配的目标身份**：builder 以实际 `--starting-deck` 路径和 SHA-256 同时填写 `source_deck` 与 `target_template`，其 role 为 `starting_deck_provides_target_template`。这是可核查的输入身份声明，不是版式正确性的证明。独立审计必须读取任务要求中的模板 hash，重新打开被要求保持的目标稿，并逐页比较 layout、placeholder、master/theme 签名；不一致即失败。输入变更后重新构建和审计，勿手工沿用旧哈希或绕过该门禁。

`run_pipeline.py` 会在原位 build 后依次执行独立 audit、evidence verification、story validation、真实 render、render fidelity 和 pending review 初始化。若模板身份、版式、来源、主线或必要诊断不合格，则保持 partial；正确构建仍需 Agent 真实看图，不能因 hash 匹配而直接成功。

## 4. `replace_content` 是对象清理，不是语义迁移

源页设置 `action: "replace"` 或 `replace_content: true` 时，构建器在重建前删除未保留对象：

1. 标题、一个副标题占位符和选定的一个正文占位符会自动作为可编辑锚点保留；
2. `retain_shape_ids` 中列出的对象额外保留；
3. 其他旧图片、文本框、表格、组合等页内对象删除并记录；
4. 母版装饰不受影响；
5. 原备注按 `preserve_source_notes` 处理，默认作为 “Original source-deck notes” 附加到新备注中。

该功能**不会**推断旧文本对应哪个新主张，也不会把 SmartArt、OLE、公式或旧表格自动转换为等价原生对象。旧文本若被保留或人工重建，须用 bullets、takeaway 或 `mapped_existing_text` 登记并重新做来源/语义复核。若必须保留的对象无法被正确解释，结果保持 `partial`。

## 5. 位图/矢量图片对象

`figures[]` 的 `kind` 缺省为 `figure`，主要字段：

```json
{
  "path": "/app/work/assets/synthetic-source-region.png",
  "caption": "Synthetic Figure 1; complete axes retained",
  "alt_text": "Synthetic example only",
  "fit": "contain",
  "source": {
    "source_file": "synthetic-note.pdf",
    "page": 1,
    "figure": "Figure 1"
  }
}
```

这只是合成字段形状，正式值必须来自当前案例。图片文件本身由构建器计算真实 SHA-256 并写入 evidence map；不要在规格里伪造哈希。`fit: "contain"` 等比缩放并居中，`fit: "crop"` 居中裁切；裁切是否切掉坐标轴、图例或限定条件仍需 Agent 看源图和渲染图。

PDF 区域可用 `extract_pdf_figure.py` 提取。其 `--bbox X0 Y0 WIDTH HEIGHT` 以页面左上为原点，`--units points|fraction`，输出 metadata 记录真实 PDF 页、页尺寸、点坐标、像素框、DPI 和输出哈希。该工具只截取源区域，不产生数据。

`source_shape_id` 不是普通 `build_deck.py` 图片输入；它是跨模板迁移时源页图片的导出键，见 `cross-template-migration.md`。最终插入对象的 `shape_id` 由构建器写入 evidence map，源/目标两套 ID 不得混用。

## 6. 原生可编辑表格

在页面 `tables[]` 中声明：

```json
{
  "columns": ["Synthetic quantity", "Value"],
  "rows": [["Synthetic condition A", "42.0 units"]],
  "column_width_ratios": [2, 1],
  "font_pt": 13,
  "caption": "Synthetic source-supported table",
  "source": {"source_file": "synthetic-note.pdf", "page": 1},
  "data_points": [
    {
      "row_index": 0,
      "values": ["Synthetic condition A", "42.0 units"],
      "support_type": "direct",
      "source_file": "synthetic-note.pdf",
      "page": 1,
      "quote": "Synthetic condition A: 42.0 units.",
      "semantic_review": {"status": "reviewed", "reviewer": "agent", "claim_supported": true}
    }
  ],
  "native_visual_review": {
    "reviewed": true,
    "reviewer": "agent",
    "source_supported": true
  }
}
```

至少一列、一行数据，每行长度必须等于列数。生成的是 PowerPoint 表格对象，不是表格截图。`caption` 可选，仍是独立可编辑文本框。构建器将插入后的最终 `shape_id`、表头、数据行和来源复制到 evidence map。

可选 `height_in`（正数，单位英寸）限制表格/图表/图片的显示高度，超出可用区域时取可用高度；`vertical_align` 为 `top` 或 `center`（默认），图注紧随对象下方。单行流程表不设置时会撑满整个单元格。

每个数据行（不含表头）必须有一条 `data_points` 记录。`row_index` 从 0 开始，`values` 与实际单元格一致；每行负责自己的来源页/引文/`semantic_review`。验证器读取 PPTX 实际表头和单元格，不能用整表复核漏掉某一行。合成 `quote` 仅示意形状，正式案例必须来自读取到的真实来源。对象级 `native_visual_review` 另用于核对标签、单位和结构，不能代替逐行或渲染可读性检查。直接、计算和图读值的区别见 `evidence-spec.md`。

## 7. 原生可编辑图表

在页面 `charts[]` 中声明：

```json
{
  "chart_type": "line",
  "categories": ["A", "B"],
  "series": [
    {"name": "Synthetic units", "values": [40.0, 42.0]}
  ],
  "show_legend": true,
  "font_pt": 12,
  "caption": "Synthetic source-supported chart",
  "source": {"source_file": "synthetic-note.pdf", "page": 1},
  "native_visual_review": {
    "reviewed": true,
    "reviewer": "agent",
    "source_supported": true
  }
}
```

支持 `line`、`column`、`bar`、`pie`。每个 series 的 `values` 数量必须等于 categories 数量，值必须是有来源的有限 JSON 数值，布尔值不算数值。生成的是带嵌入工作簿数据的原生图表。当前接口不是通用 PowerPoint 图表样式迁移器：坐标轴、误差棒、数据标签和复杂组合图需要额外人工检查，无法保真时保持 `partial`。

每个原生图表都需要独立的 `native_visual_review`，确认类别、系列名、每个值、排序和单位，而非仅确认“来源文件存在”。同一对象的 `data_points` 还需逐点登记以下信息；不允许漏点、重复位置或把同一 series 的多个点笼统标注为一个数据：

```json
{
  "series_index": 0,
  "point_index": 0,
  "value": 40.0,
  "support_type": "direct",
  "source_file": "synthetic-note.pdf",
  "page": 1,
  "quote": "Synthetic endpoint A: 40.0 units.",
  "semantic_review": {"status": "reviewed", "reviewer": "agent", "claim_supported": true}
}
```

序列与点索引均从 0 开始；验证器把它与实际 PPTX chart XML 的缓存值对账。`direct` 必须在引文中找到对应数值；`computed`/`read_off` 必须填写与具体算法或图读过程相符的 `derivation_note`，并另附真实来源引文和 Agent 语义复核，规则和报告见 `evidence-spec.md`。

## 8. 布局与可编辑性的实际范围

- 页面 visuals 按 `figures`、`tables`、`charts` 的顺序合并布局；一个 visual 用一列，多个 visual 用两列并按需增加行。复杂自由布局不是该接口的能力。
- bullets 与 visuals 同时存在时，文本和 visual 区域并排；子项截图式扁平化不会发生，但表格/图表密集时仍可能不可读。
- 缺正文占位符会增加可编辑文本框并记录 substitution；缺标题亦然。文本框并不破坏母版继承，但也不等于找到了语义完全相同的原占位符。
- “可编辑”指业务文本、表格、图表及明确支持的公式表示可继续编辑，且源图保持独立对象；不保证复制原始 XML、动画、SmartArt、OLE、母版或专有嵌入应用状态。

## 9. 当前命令与门禁

新建：

```bash
python "$SKILL_DIR/scripts/build_deck.py" \
  --spec /app/work/deck_spec.json --template /input/actual-template.pptx \
  --output /app/output/presentation.pptx --report-dir /app/output/build
```

原稿改写：把 `--template` 换为 `--starting-deck /input/actual-starting-deck.pptx`。跨模板 A→B 改用 `migrate_deck.py`，不要仅用 `--starting-deck` 声称已换成另一模板。

构建后必须继续独立审计、证据核验、渲染及逐页视觉复核：

```bash
python "$SKILL_DIR/scripts/audit_deck.py" \
  --pptx /app/output/presentation.pptx \
  --evidence /app/output/build/evidence_map.json \
  --template /input/actual-template-or-required-starting-deck.pptx \
  --requirements /app/work/run_requirements.json \
  --out /app/output/build/audit.json
python "$SKILL_DIR/scripts/verify_evidence.py" \
  --evidence /app/output/build/evidence_map.json --input-dir /input \
  --inventory /app/work/input_inventory.json \
  --pptx /app/output/presentation.pptx \
  --out /app/output/build/evidence_verification.json
python "$SKILL_DIR/scripts/verify_story.py" \
  --spec /app/work/deck_spec.json --evidence /app/output/build/evidence_map.json \
  --pptx /app/output/presentation.pptx --case /input/case.json \
  --out /app/output/build/story_validation.json
python "$SKILL_DIR/scripts/render_deck.py" \
  --pptx /app/output/presentation.pptx --outdir /app/output/rendered
python "$SKILL_DIR/scripts/render_fidelity.py" \
  --pptx /app/output/presentation.pptx \
  --render-report /app/output/rendered/render_report.json \
  --out /app/output/rendered/render_fidelity.json
```

`build_report.status=success` 仅表示构建阶段未记录错误，报告自身的 `visual_review.status` 仍为 `required`。最终 `result.json` 的 `success` 必须满足 `result-json.md` 的全部严格门槛。
