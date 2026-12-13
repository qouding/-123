# 最小调用示例（非正式案例、非科学结果）

此例仅展示接口和文件流，不包含任何真实论文结论，也不能作为平台固定案例的答案。

## 示意输入

```text
/input/case.json       # 含 case_id、output_contract、受众、时长和页数
/input/task.md         # 具体生成或局部编辑指令
/input/paper.pdf       # 实际论文
/input/template.pptx   # 实际模板；编辑任务另含 starting_deck.pptx
```

用户调用：

```text
使用 evidence-first-academic-slides，按 case.json 和 task.md 将 paper.pdf 组织为指定页数的中文组会汇报。沿用 template.pptx 的母版与页脚，保留逐页证据，并导出真实渲染预览。
```

## 示意命令

```bash
export SKILL_DIR=/skills/weekly-skill
mkdir -p /app/work /app/output
python "$SKILL_DIR/scripts/pdf_index.py" \
  --pdf /input/paper.pdf --out /app/work/paper.index.json
python "$SKILL_DIR/scripts/deck_tool.py" inspect \
  --deck /input/template.pptx --out /app/work/template.inspect.json
```

Agent 阅读实际材料后生成 `storyboard.json` 与证据记录，再执行：

```bash
python "$SKILL_DIR/scripts/deck_tool.py" build \
  --plan /app/work/storyboard.json --out /app/output/presentation.pptx
python "$SKILL_DIR/scripts/evidence_audit.py" \
  --evidence /app/output/evidence_map.json \
  --index /app/work/paper.index.json \
  --plan /app/output/slide_plan.json \
  --deck /app/output/presentation.pptx \
  --out /app/output/evidence_audit.json
python "$SKILL_DIR/scripts/render_deck.py" \
  --deck /app/output/presentation.pptx \
  --out-dir /app/output --work-dir /app/work/render
python "$SKILL_DIR/scripts/deck_tool.py" audit \
  --deck /app/output/presentation.pptx --out /app/output/deck_audit.json
```

## 示意输出

```json
{
  "case_id": "example-only",
  "status": "partial",
  "editable_presentation": "/app/output/presentation.pptx",
  "evidence_map": "/app/output/evidence_map.json",
  "uncertainties": ["示例尚未读取真实论文，也未执行渲染与视觉检查。"]
}
```

这里刻意使用 `partial`：只有实际案例文件齐全、科学内容核验、PDF/PNG 导出和逐页视觉检查完成后，才可改为 `success`。
