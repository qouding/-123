# Academic Slide Template & Evidence Skill

面向“论文/研究材料 + 指定模板或起始演示稿 → 可编辑 PPTX + PDF/PNG + 页级证据”的 Agent Skill。作品聚焦模板真实继承、证据保真和整册渲染审计；不会为不可见的正式案例提供预制内容。

## 入口与资源

- `SKILL.md`：Agent 执行流程、调用时机、质量门槛和失败处理。
- `scripts/inventory_inputs.py`：递归清点材料、计算 SHA-256、提取 PDF 分页文本。
- `scripts/pptx_inventory.py`：检查母版、版式、占位符、现有页和主题关系。
- `scripts/build_deck.py`：基于实际模板/起始稿和页级规格构建可编辑 PPTX，并生成证据映射和修改记录。
- `scripts/audit_deck.py`：检查包完整性、页数、继承关系、越界对象、字号、图片比例、备注和证据覆盖。
- `scripts/render_deck.py`：调用 LibreOffice 与 Poppler 生成真实 PDF/逐页 PNG，记录字体、版本及异常。
- `scripts/check_result.py`：校验 `case_id`、原 `output_contract` 字段、结果路径与最终结构；`success` 要求构建/审计/渲染报告及当前 PPTX 哈希一致。
- `references/`：按需读取的详细规范。
- `examples/`：接口示意，均为合成数据，不能作为正式案例内容。
- `tests/smoke_test.py`：现场生成合成材料，回归验证 20 个正向/负向场景。
- `SELF_TEST.md`：本地合成样例测试范围和真实结果；不代表平台正式成绩。

## 依赖与版本

推荐 Python 3.10 以上，Python 包见 `requirements.txt`。渲染需要 LibreOffice (`soffice`) 和 Poppler (`pdfinfo`, `pdftotext`, `pdftoppm`, `pdffonts`)，图片和 contact sheet 使用 Pillow。

```bash
python -m pip install -r requirements.txt
python -c "import pptx, PIL; print(pptx.__version__); print(PIL.__version__)"
soffice --version
pdfinfo -v
pdftotext -v
fc-list
```

若运行环境不能联网，应先检查预装包。缺少 `python-pptx` 时不得声称已创建或审计 PPTX；缺少 LibreOffice 时保留可编辑文件及证据，状态设为 `partial` 并明确 PDF/PNG 未生成。所有工具版本以当次自动记录为准，本仓库不虚构评测环境版本。

## 最小调用

假设 Skill 安装在 `/skills/weekly-skill`，实际输入为 `/input/case.json`、原论文、模板或起始稿。先读 `SKILL.md`，再执行：

```bash
export SKILL_DIR=/skills/weekly-skill
mkdir -p /app/work /app/output
python "$SKILL_DIR/scripts/inventory_inputs.py" --input-dir /input \
  --out /app/work/input_inventory.json --text-dir /app/work/source_text
python "$SKILL_DIR/scripts/pptx_inventory.py" --deck /input/template.pptx \
  --out /app/work/template_inventory.json
```

Agent 阅读实际材料后编写 `/app/work/deck_spec.json`。随后运行：

```bash
python "$SKILL_DIR/scripts/build_deck.py" --spec /app/work/deck_spec.json \
  --template /input/template.pptx --output /app/output/presentation.pptx \
  --report-dir /app/output/build
python "$SKILL_DIR/scripts/audit_deck.py" --pptx /app/output/presentation.pptx \
  --evidence /app/output/build/evidence_map.json --out /app/output/build/audit.json
python "$SKILL_DIR/scripts/render_deck.py" --pptx /app/output/presentation.pptx \
  --outdir /app/output/rendered
python "$SKILL_DIR/scripts/check_result.py" --case /input/case.json \
  --result /app/output/result.json --output-dir /app/output \
  --out /app/output/result_validation.json
```

适配已有稿件时，以 `--starting-deck` 替代 `--template`，在规格中用 `source_slide` 指定被编辑的原始页。被指定页面按规格顺序重排；默认不删除未指定原页，但其证据仍需复核。只有任务允许时才启用 `prune_unspecified=true`。模板模式默认排除模板中的示例页，确有保留要求时才设置 `preserve_template_slides=true`。实际文件名与路径必须由当次输入决定，上述 `/input/template.pptx` 仅示意。

## 输出约定

每次正式运行至少保留：

```text
/app/output/
├── presentation.pptx          # 可编辑、使用实际模板母版/版式
├── build/
│   ├── evidence_map.json      # 页—主张—来源位置
│   ├── evidence_map.md        # 便于人工复核
│   ├── build_report.json      # 占位符、版式替换和修改记录
│   └── audit.json             # 自动检查；不替代视觉复核
├── rendered/
│   ├── presentation.pdf
│   ├── slides/slide-001.png   # 实际导出的逐页图
│   ├── contact_sheet.png
│   ├── render_report.json
│   └── fonts.txt
└── result.json                # 保留原合同全部字段并含 case_id
```

失败或信息不足时允许 `partial`，但须保留实际存在的产物，指出阻塞项和未验证范围。脚本不自动编造源内容，也不把退出码为零等同于视觉检查完成。

## 维护与复用

脚本仅依赖公开输入格式和命令行工具；页面内容完全由当次 `deck_spec.json` 驱动。修改布局策略后，应重新执行合成样例的构建、审计、渲染与合同检查：

```bash
PYTHONDONTWRITEBYTECODE=1 python tests/smoke_test.py --work-dir /tmp/academic-ppt-skill-test
```

测试生成材料全部为合成数据，不访问组织方案例。更新后在 `SELF_TEST.md` 记录实际结果；若变更输出路径或字段，必须同步更新 `SKILL.md`、README 和示例。
