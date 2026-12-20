# Academic Slide Template & Evidence Skill

面向“论文/研究材料 + 指定模板或起始演示稿 → 可编辑 PPTX + PDF/PNG + 页级证据”的 Agent Skill。重点不是复制颜色，而是可核验的模板继承、来源保真、原生业务对象、真实渲染和逐页 Agent 复核。示例均为合成接口，不是正式案例答案。

## 入口与当前资源

- `SKILL.md`：Agent 执行顺序、质量门槛与异常处理。
- `scripts/prepare_run.py`：首先写合同形状的 `partial result.json`、真实输入哈希和可恢复 run state。
- `scripts/inventory_inputs.py`、`pptx_inventory.py`：清点科研材料，读取真实母版/布局/占位符和源页对象。
- `scripts/build_deck.py`：模板新建/起始稿适配，`replace_content`，独立图片、原生 table/chart、结构化讲稿和 evidence map。
- `scripts/migrate_deck.py`：双输入 A→B 规格重建，逐对象 `source_review`，按源 shape id 无损导出图片。
- `scripts/story_model.py`、`verify_story.py`：研究角色、结论依赖、页内 claim/visual 引用、beat 时长和实际 PPTX 备注核验。
- `scripts/audit_deck.py`：结构、越界、正文字号、原生 table/chart 字号、有效 DPI、图像比例、证据、目标模板与 requirements 审核。
- `scripts/extract_pdf_figure.py`：按真实 PDF 页和坐标裁切，保留 crop/hash provenance。
- `scripts/verify_evidence.py`：真实来源页、quote/hash、PPTX 图片关联、原生 visual 和逐 claim Agent 语义复核门禁。
- `scripts/render_deck.py`：LibreOffice → PDF → PNG，记录版本、字体、哈希和异常。
- `scripts/render_fidelity.py`：当前 PDF 正文/组合文本/表格覆盖、边界、实际字号、fontconfig 解析和 PDF 实际字体诊断。
- `scripts/review_slides.py`：初始化/验证逐页 Agent 视觉记录；脚本本身不会看图。
- `scripts/run_pipeline.py`：带 deadline 的机械首轮和 `--resume-after-review` 最终回路。
- `scripts/check_result.py`：原 `output_contract`、真实路径和全部严格成功门禁。

`verify_evidence.py` 逐点核对图表实际缓存值，逐行核对表格实际单元格；其 `data_points` 来源页、引文和 Agent 语义记录缺一不可。`run_pipeline.py` 提供完整机械复用和仅限 editable build 的恢复复用；后者仍重跑全部独立审计、主线、渲染和保真检查。两种复用都不会自动批准视觉或科学复核。`build/run_metrics.json` 只记录实测机械事实，没有 Harness 遥测时 `request_count=null`。
- `references/`：按需读取的当前规范。
- `examples/`：合成 `example_only` 结构；构建器拒绝直接把规格示例当案例。
- `tests/smoke_test.py`：当前 42 项隔离合成回归，包括直接值拒绝、未复核数据拒绝和计算值说明。
- `tests/story_render_recovery_test.py`：43 项主线、PDF 保真、原生字号/DPI、文字对比度、故障恢复和操作性消息回归；故障在运行副本中注入，不改包内脚本，也不自动看图。
- `tests/realistic_case_test.py`：8 页、16 个 speaker beats、跨模板 A→B、原生图表逐点/表格逐行、真实渲染和机械复用的压力案例。prepare 后必须先由 Agent 查看真实源图，不会自动通过。
- `SELF_TEST.md`：实际测试结果、耗时与适用边界，不宣称官方成绩或基础 Agent 对照结论。

详细规范索引：

| 文件 | 用途 |
|---|---|
| `references/build-spec.md` | 规格字段、replace_content、图片、原生表格/图表和布局现状。 |
| `references/cross-template-migration.md` | 双输入 JSON、逐对象决策、主题/画布边界、SmartArt/OLE 限制。 |
| `references/evidence-spec.md` | 每 claim Agent 语义复核、图片 hash/PDF 页、扫描件例外及 native visuals。 |
| `references/story-and-fidelity.md` | 研究角色、结论依赖、speaker beats、PDF 文本/字号/字体诊断。 |
| `references/render-and-recovery.md` | 两级缓存、陈旧渲染处理、故障恢复和操作性消息清理。 |
| `references/result-json.md` | 原合同、partial-first、全部路径的严格成功条件。 |
| `references/run-requirements.example.json` | 页数、时长、备注和目标模板 path+SHA-256 的合成字段形状。 |
| `references/artifact-budget.md` | 900 秒全局/阶段时间盒、pipeline 与 resume。 |
| `references/selftest-schema.md` | smoke 报告字段、当前 42 项及 pending/真实成功的区别。 |
| `references/check-result-fields.json` | 当前常见合同字段和产物路径的紧凑 partial 示例。 |

## 依赖与版本

推荐 Python 3.10 以上，Python 包见 `requirements.txt`。渲染需要 LibreOffice (`soffice`)、Poppler (`pdfinfo`, `pdftotext`, `pdftoppm`, `pdftohtml`, `pdffonts`) 和 fontconfig (`fc-match`)，图片和 contact sheet 使用 Pillow。

```bash
python -m pip install -r requirements.txt
python -c "import pptx, PIL; print(pptx.__version__); print(PIL.__version__)"
soffice --version
pdfinfo -v
pdftotext -v
fc-list
```

离线时先检查预装包。缺少 `python-pptx` 时不得声称已创建或审计 PPTX；缺少 LibreOffice 时保留实际 PPTX/证据，`status=partial` 并明确 PDF/PNG 未生成。工具版本只记录当次实际返回值。

## 推荐调用：先 partial，再 full pipeline，再真实看图 resume

以下 `/input/actual-*.pptx` 都必须替换为当前输入。先读 `SKILL.md`、`references/artifact-budget.md`，从任务开始固定同一个 `RUN_DEADLINE_EPOCH`。按当前 case 生成 `run_requirements.json`，不要复制示例全零 hash。

```bash
export SKILL_DIR=/skills/weekly-skill
mkdir -p /app/work /app/output
export RUN_DEADLINE_EPOCH="$(python -c 'import time; print(time.time() + 780)')"
python "$SKILL_DIR/scripts/prepare_run.py" \
  --case /input/case.json --input-dir /input \
  --output-dir /app/output --work-dir /app/work \
  --requirements /app/work/run_requirements.json \
  --deadline-epoch "$RUN_DEADLINE_EPOCH"
python "$SKILL_DIR/scripts/inventory_inputs.py" --input-dir /input \
  --out /app/work/input_inventory.json --text-dir /app/work/source_text
python "$SKILL_DIR/scripts/pptx_inventory.py" --deck /input/actual-template.pptx \
  --out /app/work/template_inventory.json
```

Agent 阅读实际来源和模板，按 `build-spec.md` 编写当前案例 spec；双输入迁移还须先翻阅 A/B PPTX 和 PNG。随后：

```bash
python "$SKILL_DIR/scripts/run_pipeline.py" \
  --case /input/case.json --input-dir /input \
  --output-dir /app/output --work-dir /app/work \
  --spec /app/work/deck_spec.json \
  --template /input/actual-template.pptx \
  --requirements /app/work/run_requirements.json \
  --deadline-epoch "$RUN_DEADLINE_EPOCH"
```

原稿模式使用 `--starting-deck`；跨模板 A→B 同时传 `--starting-deck A --template B`。起始稿的所提供目标母版身份由 builder 以真实 path/hash 写入 `target_template`，但仍须通过 independent audit。首轮只完成机械流程并初始化 pending review，**正常返回时 result 仍为 partial**。

Agent 先打开 `contact_sheet.png` 做整册筛查，再打开密集、图表/表格、出现 warning 或缩略图不足以判断的逐页 PNG；每页保留独立真实观察，不能用一次浏览统一批准。完成 `/app/output/review/slide_reviews.json`、warning dispositions，检查 claim 和图表逐点/表格逐行复核及原合同字段。保持首轮其它参数和同一 deadline，加：

```bash
python "$SKILL_DIR/scripts/run_pipeline.py" \
  --case /input/case.json --input-dir /input \
  --output-dir /app/output --work-dir /app/work \
  --spec /app/work/deck_spec.json \
  --template /input/actual-template.pptx \
  --requirements /app/work/run_requirements.json \
  --deadline-epoch "$RUN_DEADLINE_EPOCH" \
  --resume-after-review
```

最终错误会恢复 partial。也可手工逐脚本执行；直接构建、迁移、审计和证据命令见对应 refs。所有路径的最终 check 为：

```bash
python "$SKILL_DIR/scripts/check_result.py" --case /input/case.json \
  --result /app/output/result.json --output-dir /app/output \
  --out /app/output/result_validation.json
```

## 输出布局与状态

```text
/app/output/
├── presentation.pptx
├── build/
│   ├── evidence_map.json
│   ├── evidence_map.md
│   ├── build_report.json
│   ├── audit.json
│   ├── evidence_verification.json
│   ├── story_validation.json
│   ├── run_metrics.json
│   └── migration_report.json       # 仅双输入迁移
├── rendered/
│   ├── presentation.pdf
│   ├── slides/slide-001.png        # 每页实际 PNG
│   ├── contact_sheet.png
│   ├── render_report.json
│   ├── render_fidelity.json
│   └── fonts.txt
├── review/
│   ├── slide_reviews.json          # 初始 pending，Agent 看图后填写
│   └── review_validation.json
├── result.json
└── result_validation.json
```

`build_report=success` 或 render 返回 0 都不代表完成。成功要求 build success、audit pass/review、独立 requirements/target audit、evidence pass、story pass、可用的 render fidelity、真实 PDF/PNG、visual pass、全部当前 PPTX/PDF/报告哈希一致和原合同通过。任一缺失、pending、未解决 warning/限制均为 partial。详见 `result-json.md`。

## 维护与复用

页面内容完全由当次 spec 驱动，不访问组织方案例。修改布局或接口后需要重新执行合成回归并更新对应 docs：

```bash
PYTHONDONTWRITEBYTECODE=1 python -B tests/smoke_test.py \
  --work-dir /tmp/academic-ppt-skill-test
PYTHONDONTWRITEBYTECODE=1 python -B tests/story_render_recovery_test.py \
  --work-dir /tmp/academic-ppt-story-render-test
PYTHONDONTWRITEBYTECODE=1 python -B tests/realistic_case_test.py prepare \
  --work-dir /tmp/academic-ppt-skill-realistic
# Agent 实际查看新源 PNG 并完成每页 source_review 后才执行 run：
PYTHONDONTWRITEBYTECODE=1 python -B tests/realistic_case_test.py run \
  --work-dir /tmp/academic-ppt-skill-realistic
```

当前基础回归实际为 42/42，主线/保真/恢复回归为 43/43。8 页跨模板合成压力案例的最新首次机械流程为 22.173 s，同指纹复跑为 2.497 s；16 个 speaker beats、3 个原生图表点、3 个表格数据行、真实 PDF/PNG 和最终合同均通过。耗时只是本次本机机械命令，不包含科研理解、模型请求或 Agent 看图。报告状态在自动测试结束时仍明确等待视觉复核；随后 Agent 逐页看图，并只在 PNG SHA-256 完全一致时重绑定同像素观察到新 PPTX/PDF。详见 `SELF_TEST.md`。

本目录已随仓库公开，链接见 `GITHUB_URL.txt`；当前版本未提交平台参赛，公开链接本身不代表任何评分结果。提交包只含 UTF-8 文本，无二进制演示文件、临时报告、符号链接或凭据。
