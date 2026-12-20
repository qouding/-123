# 页级证据、Agent 语义复核与视觉来源规范

`build_deck.py` 仅把 Agent 提供的证据写进 `build/evidence_map.json`。`verify_evidence.py` 再做来源、PPTX 与图像关联的机械检查，但它不能理解科研含义。主线/讲稿由 `verify_story.py` 检查，当前 PDF 诊断由 `render_fidelity.py` 生成，最终成功还要求 `review_slides.py` 的真实逐页 PNG 复核；这些记录不可互相替代。新增字段和顺序见 **[`story-and-fidelity.md`](story-and-fidelity.md)**。

## 1. 每条 claim 都必须由 Agent 对照原始来源

每条 evidence充分支持一个原子主张，最小结构为：

```json
{
  "claim_id": "C1",
  "claim": "Synthetic measurement is 42.0 units.",
  "source_file": "synthetic_note.pdf",
  "source_sha256": "ea118e338e044d4099038769cf43ce5b558018fef855ded5dac8df361d5f347b",
  "page": 1,
  "section": "Synthetic note",
  "figure": null,
  "quote": "Synthetic measurement: 42.0 units at condition 2.",
  "support_type": "synthetic_direct",
  "semantic_review": {
    "status": "reviewed",
    "reviewer": "agent",
    "claim_supported": true
  }
}
```

上述值来自合成回归材料，只用于说明字段形状，不能用于正式案例。正式记录的约束：

- `claim_id` 非空，且在当前页只出现一次。当前实现不接受同页多个 evidence 共用 claim_id；因此一个复合句应拆成原子 claims，不能复制 ID 掩盖多来源问题。若一个主张必须同时依赖多条无法合并的来源，而现有单项结构无法准确表达，保留具体限制并返回 `partial`。
- `claim` 的 Unicode NFKC/空白归一化文本必须出现在同一输出页的文本或备注中；仅出现在另一页不算。每条 evidence 至少被本页 bullet、含 `claim_ids` 的结构化 takeaway 或 speaker beat 引用，所引用的 ID 又必须在本页 evidence 中存在。
- `source_file` 是输入目录内唯一相对路径或唯一 basename，不接受绝对路径、`..` 或歧义 basename。`page` 是从 1 开始的正整数；PDF 页不能超过 `pdfinfo` 的实际页数。
- `source_sha256` 建议显式记录，必须是来源文件的 **实际 64 位十六进制 SHA-256**。提供 `--inventory` 时，来源还必须在清单中，且清单哈希与实际文件一致。
- `quote` 是该来源页可抽取文本经 NFKC 和空白归一化后包含的短原文，不是概括、拼接或“意思相近”的句子。非 PDF 来源以文本读取方式核验，仍需正整数 `page` 作为稳定记录位置。
- `semantic_review` 的三个值必须精确为 `status="reviewed"`、`reviewer="agent"`、`claim_supported=true`。只有 Agent 实际阅读该 claim、引用上下文和原始来源，确认条件、单位、方向、比较基准与限定语后才可填写。缺字段或 `pending` 使报告进入 `review`，即使该命令退出 0，最终成功门禁也拒绝。

文本匹配只证明字符串位置，不证明蕴含。作者结论、Agent 推断、估计读数必须在 `support_type`、claim 文本和 uncertainty 中区分，不得把估计写成源文中的精确结果。

## 2. 图片 figure：真实文件哈希、来源页和 PPTX 关联缺一不可

构建后 evidence map 中的位图/矢量 figure 记录包含：

| 字段 | 当前要求 |
|---|---|
| `kind` | `figure` 时按图片检查。 |
| `status` | 必须为 `inserted`。 |
| `path` | 实际存在、可读取的图片文件；相对路径先按 evidence map 目录解析，再按输入目录解析。 |
| `sha256` | `path` 当前内容的真实 SHA-256，由构建器生成；不是文件名、空串或来源 PDF 的哈希。 |
| `shape_id` | 当前输出页实际插入图片的整数 shape id，由构建器生成。 |
| `source.source_file` | 原始论文、数据材料或源 deck 的输入相对标识。 |
| `source.page` | 正整数；PDF 中是实际 PDF 页码，源 PPTX 图片默认记录源幻灯片页码。 |
| `source.source_sha256` | 可选但推荐；填写时必须是原始来源文件的实际 SHA-256。 |
| `source.section/figure/table` | 可选精确图号、子图、表号或章节。 |

验证器独立计算图片 SHA-256，并比较输出 PPTX 中同一 shape 的嵌入图片 blob SHA-1；只有 shape 与 blob 都匹配才建立关联。PDF 区域裁切的 `path`/`sha256` 指向派生图片，`source` 和 extraction metadata 指向原 PDF，两者不能混写。

哈希关系不证明裁切科学上合理。Agent 必须看原图及输出 PNG，确认面板、图例、坐标轴、误差棒、单位和限定语没有被误裁或误读。

## 3. 扫描 PDF / 无文本层的例外不是自动 OCR 豁免

当引用页抽取文本为空，或 PDF 文本层乱码导致规范化原文不匹配时，验证器可接受同一 evidence 中的 `human_visual_source_review`。字段名是历史兼容名称，**当前 Skill 没有工具自动完成这项视觉阅读，也不会验证 Agent 是否真的看过图**。它只能登记 Agent 的实际行为，不能由脚本代填。

合理的例外记录形状：

```json
{
  "human_visual_source_review": {
    "reviewed": true,
    "reviewer": "agent",
    "reason": "Agent opened the rendered original PDF page 1 and compared the visible scanned sentence and its surrounding context with this verbatim quote; the PDF page has no usable text layer. The bbox is left, top, width, height in PDF points from the top-left.",
    "bbox": [60, 700, 520, 45],
    "bbox_units": "points_top_left_origin"
  }
}
```

实际要求：

1. Agent 必须先渲染并打开 **原始来源页/源区域的真实图像**，阅读 quote 及上下文，再登记复核；不能因 OCR/抽取失败就自动写 `reviewed=true`。
2. `reviewer` 和 `reason` 必须具体。reason 应说明实际打开了什么页图、为何需要例外以及怎样核对可见原文；不得只写“工具已验证”“扫描件”或复制模板。
3. `bbox` 可选；若提供，四元素数组或非空对象中的值都必须是数值，并应指向实际复核的可见区域。坐标含义须在 reason 或随附 provenance 中说清。
4. quote 仍应是图像中真实可见的逐字文本，而不是 Agent 的归纳。语义复核仍需单独通过，figure 哈希、PDF 页范围、图片关联和最终 PNG 复核仍照常执行。
5. 若页面根本无法看清、文字无法辨读或来源含义仍有疑义，不得使用该例外，相关 claim 删除或保留为 `partial`。

## 4. 原生表格和图表：`native_visual_review`

原生 `table`/`chart` 没有位图 `path` 和 `sha256`，但仍需要 `source.source_file`、正整数 `source.page`、有效来源哈希/清单关系以及最终插入的整数 `shape_id`。每个对象在规格中提供：

```json
{
  "native_visual_review": {
    "reviewed": true,
    "reviewer": "agent",
    "source_supported": true
  }
}
```

Agent 只有在逐项核对后才能登记：表格的所有表头/数据行，图表的 chart type、categories、series 名称、数值顺序、单位及必要限定。缺失该记录会产生 `native_visual_review_pending` warning，使证据报告不是 `pass`，最终不能成功。验证器还逐页读取实际 PPTX 原生对象，以 `shape_id + kind` 要求一对一证据/对象复核登记；未登记额外表格、错误类型/ID、重复声明均失败，不能用页上另一对象的 review 代替。该对象层记录不覆盖下述逐点/逐行数据复核。

### 4.1 原生图表：每个 series point 的真实值与来源

每个图表提供 `data_points` 数组。每个实际缓存点恰有一条登记，`series_index`、`point_index` 均从 0 开始；`value` 是有限数值。验证器从实际 PPTX slide relationship 定位 chart XML，读取 series 的缓存点，检查位置覆盖、无重复以及 `value` 与实际值相符。未缓存/无法读取、缺点、重复点、额外未对账点均失败。

每个点各自保留 `source_file`、正整数 `page`、`quote` 和与 claim 相同三字段的 `semantic_review`。`support_type` 可选：

- `direct`：默认值；归一化引文中必须有对应数值，含逗号的阿拉伯数字及科学计数法按数值比较；字符串或“大约相符”不保证其他数学条件。
- `computed`：必须有具体 `derivation_note`，说明公式、输入值与单位；不能把计算结果冒充原文直接数字。
- `read_off`：必须有具体图读/估计说明。像素可读性、精度及其他必要视觉来源复核仍由 Agent 实际完成，不得借此制造精度。

两者的计算/估计记录仍需要真实来源页引文和 Agent 语义复核；扫描/乱码引文的视觉例外同样只由真实阅图产生。逐点值一致不证明因果关系、统计推断或图表视觉布局正确。

```json
{
  "series_index": 0,
  "point_index": 0,
  "value": 40.0,
  "support_type": "direct",
  "source_file": "synthetic_research_source.pdf",
  "page": 4,
  "quote": "Result C0: the synthetic score is 40.0 units.",
  "semantic_review": {"status": "reviewed", "reviewer": "agent", "claim_supported": true}
}
```

### 4.2 原生表格：每个 data row 的实际单元格与来源

表格的 `data_points` 是逐**数据行**数组，不是表头记录。每行 `row_index` 从 0 开始（实际首个数据行在 PPTX XML 中为第二行），`values` 与该行实际单元格数量、顺序和规范化文本一致。表头 `columns` 与实际表头也必须一致。文本单元格可直接写字符串；数值单元格可写 JSON 有限数值，但输出 PPTX 中实际以文本单元格保存。漏行、重复行、未知行、表头或单元格错配均失败。

每行独立登记来源页、引文、语义复核和 `support_type`。`direct` 的字符串值须在该行引文中出现，数值按其数值比较；编造一行所属条件的引文不能支持另一行。`computed` 与 `read_off` 的要求与图表相同。示例：

```json
{
  "row_index": 0,
  "values": ["C0", "40.0", "8"],
  "support_type": "direct",
  "source_file": "synthetic_research_source.pdf",
  "page": 5,
  "quote": "Table row C0 records 40.0 units with n = 8.",
  "semantic_review": {"status": "reviewed", "reviewer": "agent", "claim_supported": true}
}
```

`mapped_existing_text` 还必须覆盖表头及各行的实际文本；它只检查正文覆盖，不承担上述科学来源核验。

逐点/逐行结果分别记录在 `mechanical_checks.native_chart_data_point_checks` 和 `native_table_data_row_checks`。任一记录未复核时报告只能为 `review`，即便命令退出 0，最终也不会成功。

原生图表/表格在 XML 中属于复杂 graphicFrame；通过 review 只表示已登记 Agent 的来源核对及实际结构/数值比对，不代表工具已理解科研含义，也不代替幻灯片 PNG 的文字、图例和布局检查。未被支持的 SmartArt/OLE 对象不能借 `native_visual_review` 或空泛 `data_points` 冒充原生 table/chart。

## 5. `mapped_existing_text`：登记保留/重建的实际文本

验证器独立读取 PPTX 页内普通文本与表格单元格。除标题、副标题、页脚、页码、日期及指定命名前缀的图注外，每个正文/表格段落必须被以下任一项覆盖：

- 本页 bullet 的 `text`；
- 本页 `takeaway`；
- 本页 `mapped_existing_text` 中的字符串，或含字符串 `text` 的对象。

匹配采用 NFKC/空白归一化后的“实际段落文本是登记文本的子串”规则。它不是科学支持证明，也不应用一条空泛长文覆盖整页。建议逐对象登记实际保留的短文本，例如：

```json
{
  "mapped_existing_text": [
    "Synthetic quantity",
    "Value",
    "Synthetic condition A",
    "42.0 units"
  ]
}
```

`replace_content`、原稿保留、原生表格都可能产生需要登记的文本。忘记登记会造成 `unregistered_existing_body_text`；登记一段并不存在的文字又不能清除其他未登记正文。若保留对象含无法枚举/理解的科学文本，保持 `partial`。

纯导航页可无 claim evidence，但凡有科研正文、图片或原生内容，审计仍需证据或 sourced figure。原生表格不能因“可编辑”绕过证据检查。

## 6. 证据报告与最终 PNG 复核的报告位置

```bash
python "$SKILL_DIR/scripts/verify_evidence.py" \
  --evidence /app/output/build/evidence_map.json \
  --input-dir /input --inventory /app/work/input_inventory.json \
  --pptx /app/output/presentation.pptx \
  --out /app/output/build/evidence_verification.json
```

成功所需证据报告是 `status="pass"` 且 `success_gate.accepted=true`，并绑定当前 PPTX 的 `pptx_actual_sha256`。`status="review"` 可退出 0，但不满足成功。

证据通过后还须取得当前哈希的 `story_validation.status=pass`、真实 PDF/PNG 和可用的 `render_fidelity.text_coverage`，再执行 `review_slides.py init` 生成 pending 清单。Agent 必须实际打开每张输出 PNG，填写每页 `status/reviewer/reviewed_utc`、六项布尔检查、具体 observations、issues 和 release recommendation，并处置每条当前 audit/render warning（包括已合并的保真诊断）。脚本只验证记录和哈希，不会“看图”。只有 `review/review_validation.json` 为 `pass` 且 accepted 才可进入成功；`pending`、失败检查未降级、残留限制或未完成 warning disposition 均保持 `partial`。完整字段见 `result-json.md`。
