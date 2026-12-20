# 双输入跨模板迁移：starting deck A → target template B

当前 `migrate_deck.py` 采用 **在 B 上按规格重建新页**，不是把 A 的 slide XML、layout 或 master 复制进 B。它强制审查每个被映射源页的页内对象，并按 `source_shape_id` 无损导出源图片；不会自动理解或迁移旧文本、SmartArt、OLE、公式语义。

## 1. 先翻阅真实 PPTX 和真实 PNG，再写映射

不要只凭文件名、`shape_type` 或文本预览作迁移决定。至少：

1. 分别对 A 和 B 运行 `pptx_inventory.py`，保存页码、shape id/name/type、占位符、母版、布局、主题、备注和图片信息。
2. 用 `render_deck.py` 导出 A 的真实 PDF/逐页 PNG；必要时也渲染 B 的示例页。Agent 打开 A 和 B 的实际 PPTX 结构记录及 PNG，逐页检查组合、SmartArt、OLE、公式、图片裁切、层叠、隐藏内容和源备注。
3. 只有实际打开 PNG 才能看清的对象，额外截图/导出该区域作对照。不能用“脚本返回 success”替代翻阅。
4. 冻结 B 的真实路径与 SHA-256 到 `run_requirements.json.target_template`，并冻结 A 的输入哈希；两者都不可被输出覆盖。

```bash
python "$SKILL_DIR/scripts/pptx_inventory.py" \
  --deck /input/actual-starting-deck.pptx --out /app/work/source_inventory.json
python "$SKILL_DIR/scripts/pptx_inventory.py" \
  --deck /input/actual-target-template.pptx --out /app/work/target_inventory.json
python "$SKILL_DIR/scripts/render_deck.py" \
  --pptx /input/actual-starting-deck.pptx --outdir /app/work/source_rendered
```

`source_deck` 是内容来源，`template` 是视觉与包继承目标，二者职责不可交换。

## 2. 双输入 JSON 规格（合成形状，不可直接运行）

下例展示一个源页上的全部对象如何逐一登记。`example_only=true` 会被拒绝；实际 shape id、布局和文本必须通过上一步读取，且 `source_review.objects` 必须覆盖该源页的 **每一个** `slide.shapes` 对象刚好一次。

```json
{
  "example_only": true,
  "case_id": "synthetic-cross-template-shape",
  "slide_count": 1,
  "preserve_template_slides": false,
  "slides": [
    {
      "source_slide": 1,
      "layout": "Target Evidence Layout",
      "layout_mode": "two_figures",
      "title": "Synthetic result rebuilt on target B",
      "bullets": [
        {
          "text": "Synthetic measurement is 42.0 units.",
          "claim_ids": ["MIG-EX-C1"],
          "level": 0
        }
      ],
      "figures": [
        {
          "source_shape_id": 4,
          "caption": "Source-deck image exported without resampling",
          "alt_text": "Synthetic source figure",
          "fit": "contain",
          "source": {
            "source_file": "actual-starting-deck.pptx",
            "page": 1,
            "source_kind": "pptx_slide_image"
          }
        }
      ],
      "tables": [
        {
          "columns": ["Synthetic quantity", "Value"],
          "rows": [["Synthetic measurement", "42.0 units"]],
          "source": {
            "source_file": "actual-starting-deck.pptx",
            "page": 1
          },
          "native_visual_review": {
            "reviewed": true,
            "reviewer": "agent",
            "source_supported": true
          }
        }
      ],
      "mapped_existing_text": [
        "Synthetic quantity",
        "Value",
        "Synthetic measurement",
        "42.0 units"
      ],
      "notes": "",
      "preserve_source_notes": true,
      "duration_sec": 40,
      "evidence": [
        {
          "claim_id": "MIG-EX-C1",
          "claim": "Synthetic measurement is 42.0 units.",
          "source_file": "synthetic-note.pdf",
          "page": 1,
          "quote": "Synthetic measurement: 42.0 units at condition 2.",
          "support_type": "synthetic_direct",
          "semantic_review": {
            "status": "reviewed",
            "reviewer": "agent",
            "claim_supported": true
          }
        }
      ],
      "uncertainties": [],
      "source_review": {
        "status": "reviewed",
        "reviewer": "agent",
        "summary": "Synthetic schema example: all five objects on source slide 1 have explicit decisions after PPTX/PNG inspection.",
        "objects": [
          {
            "shape_id": 2,
            "action": "rebuild",
            "target": "title",
            "reason": "Editable target-layout title replaces the source title object."
          },
          {
            "shape_id": 3,
            "action": "retain_text",
            "target": "claim:MIG-EX-C1",
            "reason": "Only the reviewed business text is represented by the explicitly supplied bullet."
          },
          {
            "shape_id": 4,
            "action": "rebuild",
            "target": "figures[0].source_shape_id",
            "reason": "Raw source image bytes are exported and inserted as an independent picture."
          },
          {
            "shape_id": 5,
            "action": "rebuild",
            "target": "tables[0]",
            "reason": "Agent read the synthetic SmartArt and manually reconstructed its reviewed labels as a native table; no SmartArt XML is copied."
          },
          {
            "shape_id": 6,
            "action": "omit",
            "target": null,
            "reason": "This synthetic decoration contains no business content and is superseded by target-B master decoration."
          }
        ]
      }
    }
  ]
}
```

### `source_review.objects[]` 的判定规则

| 字段 | 规则 |
|---|---|
| `shape_id` | 当前 A 源页实际整数 ID；不得重复、不得遗漏、不得指向另一页/另一版本。 |
| `action` | 只能是 `rebuild`、`retain_text`、`preserve_notes`、`omit`。 |
| `target` | `rebuild` 和 `retain_text` 必须非空，指向本规格中实际提供的 title、claim、figure、table、chart 等业务对象；`omit` 用 `null`。 |
| `reason` | 每个决定宜写明；`omit` 强制要求具体非空理由。省略科学内容、ID/图号、注释或无法处理的对象不能简单写“无需”。 |
| 顶层 `status/reviewer/summary` | `status` 必须为 `reviewed`；实际执行 Agent 应在看完 A/B 的对象与渲染图后登记，summary 说明覆盖范围。 |

这些 action 是 **决策记录**，不是自动转换指令全集：

- `retain_text` 不会自动读取源 shape 文本；必须另外在 title/bullets/takeaway/native objects 中提供经复核的目标内容。
- `rebuild` 不会自动把源表格、SmartArt 或 OLE 变为 table/chart；Agent 必须人工弄清内容，并在规格中显式构建支持的原生对象。
- `preserve_notes` 只是对象处置标签。页级源备注的实际规则见下文。
- `omit` 只表示记录了一个删除决定，不证明 omit 合理。任务必需内容被省略、等价物未解决或科学含义不能确认时，最终仍为 `partial`。

未出现在 `slides[]` 的整个 A 源页不会自动保留。若要求整册迁移，应映射每一页；如省略整页，须在当前运行变化/不确定性中另列源页及原因。脚本强制的是“每个已映射源页的对象覆盖”，整页取舍仍需 Agent 按任务审查。

## 3. 画布、布局与主题的继承边界

迁移后每个新页由 B 的 `Presentation` 和真实 layout 创建，因此：

- **继承 B**：slide width/height 画布、slide master、layout、布局占位符集合、主题字体/颜色和 B 的母版装饰。
- **不继承 A**：A 的母版、layout XML、主题、源页坐标系、动画、切换、SmartArt XML、OLE 容器、嵌入应用状态不被交叉复制。
- B 的示例页默认删除，`preserve_template_slides` 仅在任务明确要求时为 true。A 的未映射原页不会混入 B。
- 显式填写 B 中真实存在的 `layout`。若省略，脚本会尝试沿用 A 的源布局名称；B 无此布局时 `build_deck.py` 会选择兼容布局并记录 substitution，这不是精确迁移。无合适布局或模板冲突应保持 `partial`。
- 目标占位符缺失时使用可编辑文本框并记录替代，但这不承诺与 A 的原位置或B的最佳版式完全相同。检查全部 PNG，不能只检查封面。

审计通过 `--template B --requirements run_requirements.json` 独立比较每页的 layout/master/placeholder/theme 签名与 B，并核对 B 的 SHA-256。仅配色相似不算继承。

## 4. 源图片按 `source_shape_id` 无损导出

对映射源页中的图片，在 `figures[]` 使用实际 `source_shape_id`。脚本只接受该页 `shape_type=PICTURE` 的匹配对象，并：

1. 读取 `picture.image.blob` 原始字节，不重新采样、不改数据；
2. 保留图片原始扩展名，写入 `build/migrated_assets/source-sNNN-shapeID.ext`；
3. 记录 blob SHA-256、源页，并让 builder 作为独立图片插入 B；
4. 默认来源为 starting deck 文件名、源幻灯片页码和 `source_kind="pptx_slide_image"`，也可显式提供经复核的更具体来源。

`source_shape_id` 与输出图片 `shape_id` 不同：前者在 A，后者由 B 构建器生成。evidence verification 继续比较派生图片 SHA-256 与输出 PPTX 内嵌 blob SHA-1。

无损指导出 image blob，不表示源图在 A 中的 **裁剪窗口、旋转、效果、遮罩和组合关系**自动复制。Agent 必须看 A 的源图和 B 的输出 PNG，必要时另做有 provenance 的区域裁切或调整 `fit`。若源 deck 只是二次引用，deck 页码只证明图片位置；科研主张仍应追溯实际论文/数据来源。

## 5. “可编辑”与 SmartArt/OLE/公式的严格边界

可编辑指重建后的业务文本、原生表格、原生图表、明确支持的公式表示和独立图片可以继续编辑；**不意味着原 XML、SmartArt 节点、OLE server、母版或动画被复制**。

- SmartArt/组合图：Agent 读懂每个节点和连接含义后，可用原生形状/表格等有据等价物重建。当前 builder 没有通用 SmartArt 生成器；仅“能看到截图”不等于有可编辑等价物。
- OLE/嵌入工作簿：当前流程不保证迁移 OLE 容器或其可编辑应用状态。若重建成原生 chart/table，必须逐项核对所有业务数据、层级、注释及来源。
- 公式：脚本不会自动转换 OMML/专有公式。若用可编辑文本或另行支持的原生公式替代，必须核对符号、上下标、分式和语义；截图可保留视觉证据，但不能声称公式本身可编辑。
- 任一必需 SmartArt/OLE/公式等价物尚未解决、被静默删掉或只能无记录地栅格化时，结果必须保持 `partial`，并在 uncertainties 指明源页 shape id、缺失能力和受影响内容。

## 6. 备注的实际行为

跨模板迁移中，`preserve_source_notes=true` 且页面 `notes` 缺省或空字符串时，脚本把 A 的源页备注填入新页 `notes`。若同时提供新 notes，脚本不会在这一步自动拼接 A 的备注；需要两者时，Agent 先把真实旧备注与新讲解合并到规格中。最终仍须检查备注是否落在正确页。

这与 `build_deck.py --starting-deck` 的原位 replace 行为不同，后者可把 previous notes 附加为 “Original source-deck notes”。不要把两种模式混写。

## 7. 命令、报告与末态

### 直接双输入迁移

```bash
python "$SKILL_DIR/scripts/migrate_deck.py" \
  --spec /app/work/migration_spec.json \
  --starting-deck /input/actual-starting-deck.pptx \
  --template /input/actual-target-template.pptx \
  --output /app/output/presentation.pptx \
  --report-dir /app/output/build
```

生成 `migration_spec.resolved.json`、`migration_report.json`、无损图片资产、PPTX、build report 和 evidence map。对象覆写/遗漏、图片导出失败或 builder error 都不允许被视为成功迁移。迁移 report 为 success 也只完成机械重建，后续来源语义、研究主线/实际讲稿、PDF 保真和视觉门禁仍必需；新增字段见 **[`story-and-fidelity.md`](story-and-fidelity.md)**。

```bash
python "$SKILL_DIR/scripts/audit_deck.py" \
  --pptx /app/output/presentation.pptx \
  --evidence /app/output/build/evidence_map.json \
  --template /input/actual-target-template.pptx \
  --requirements /app/work/run_requirements.json \
  --out /app/output/build/audit.json
python "$SKILL_DIR/scripts/verify_evidence.py" \
  --evidence /app/output/build/evidence_map.json --input-dir /input \
  --inventory /app/work/input_inventory.json \
  --pptx /app/output/presentation.pptx \
  --out /app/output/build/evidence_verification.json
python "$SKILL_DIR/scripts/verify_story.py" \
  --spec /app/work/migration_spec.json --evidence /app/output/build/evidence_map.json \
  --pptx /app/output/presentation.pptx --case /input/case.json \
  --out /app/output/build/story_validation.json
python "$SKILL_DIR/scripts/render_deck.py" \
  --pptx /app/output/presentation.pptx --outdir /app/output/rendered
python "$SKILL_DIR/scripts/render_fidelity.py" \
  --pptx /app/output/presentation.pptx \
  --render-report /app/output/rendered/render_report.json \
  --out /app/output/rendered/render_fidelity.json
```

### `run_pipeline.py` 双输入首轮

同时提供两个参数时自动选择 `migrate_deck.py`：

```bash
python "$SKILL_DIR/scripts/run_pipeline.py" \
  --case /input/case.json --input-dir /input \
  --output-dir /app/output --work-dir /app/work \
  --spec /app/work/migration_spec.json \
  --starting-deck /input/actual-starting-deck.pptx \
  --template /input/actual-target-template.pptx \
  --requirements /app/work/run_requirements.json \
  --deadline-epoch "$RUN_DEADLINE_EPOCH"
```

首轮结束时 result 必须是 `partial`。Agent 重新打开当前 B 输出的每张 PNG，完成语义/视觉记录后，使用相同双输入和相同 `--deadline-epoch` 加 `--resume-after-review`。最终除一般门禁外，`check_result.py` 还要求 migration report `status="success"` 且 `builder.returncode=0`；详见 `result-json.md`。任何未解决源对象或等价物均不得被成功状态掩盖。
