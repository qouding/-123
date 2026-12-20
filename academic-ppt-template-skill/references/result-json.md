# `result.json`、`result_validation.json` 与严格成功门槛

当前权威校验器是 `scripts/check_result.py`。本文同时覆盖手工逐脚本路径和 `run_pipeline.py` 路径：两条路径使用同一个最终校验器，任一必要报告缺失、过期或未通过都不能声明 `success`。

## 1. 先写可校验的 `partial`

在科研分析与构建前运行 `prepare_run.py`，先创建 `/app/output/result.json` 和 `/app/work/run_state.json`。初始化器读取真实 `output_contract`，保留其必需字段和值类型，写入 `status="partial"`、真实输入清单/哈希、运行环境与明确的未完成项；类型化空串、数组、0 或 false 只是合同占位，**不是科研结果或完成证明**。

```bash
python "$SKILL_DIR/scripts/prepare_run.py" \
  --case /input/case.json --input-dir /input \
  --output-dir /app/output --work-dir /app/work \
  --requirements /app/work/run_requirements.json \
  --deadline-epoch "$RUN_DEADLINE_EPOCH"
```

已有非成功结果只有显式 `--overwrite-partial` 才能替换；已有 `success` 不会被初始化器覆盖。管线中途失败、超时、材料不足、语义/视觉复核 pending 或最终校验失败时，保留实际已经生成的产物并维持/恢复 `partial`。只要工作仍不完整，就不能为了字段好看改成成功。

初始化占位和控制器错误会逐字登记为操作性不确定性。只有所有其他终审门禁通过后，`run_pipeline.py` 才从当前 `uncertainties` 移除这些已登记消息，避免成功结果仍声称“尚未初始化”或保留已经恢复的故障；Agent 的科学限制原样保留，故障历史留在 `changes`。终审失败会重新写入实际错误并恢复 partial。

## 2. 原 `output_contract` 永远优先

`/input/case.json` 的原合同决定字段名、嵌套路径、类型、枚举和额外约束。`case_id` 必须存在，并与 `case_id` 或 `id` 一致。`primary_output`、`evidence`、`sources`、`uncertainties`、`changes` 等是常见合同字段，但不能用它们替代当前案例中的其他原名。

校验器识别：

- 字段名字符串数组；
- 含 `name`、`field` 或 `key` 的字段描述数组；
- `fields` 数组/对象；
- 标准 object 形式的 `properties`、`required`；
- 常见的命名字段对象和 `field_names`。

嵌套必需字段按点路径查找；当前实现提供基础类型、enum、required、properties 和 items 校验。`allOf/anyOf/$ref` 等自定义方言的特殊约束不能只依赖该校验器，Agent 必须另做真实合同检查。`success` 时，合同存在但完全无法识别会直接拒绝；所有必需的字符串字段还不得为空白。原合同禁用的额外字段不要添加，原合同允许的补充产物字段才使用下文推荐结构。

紧凑字段/路径形状见 `check-result-fields.json`，该文件是合成 `partial` 示例，不是可直接提交的成功模板。

## 3. 产物路径与实际存在性

推荐在原合同允许时记录：

```json
{
  "case_id": "synthetic-current-case-id",
  "status": "partial",
  "primary_output": "/app/output/presentation.pptx",
  "evidence": "/app/output/build/evidence_map.json",
  "artifacts": {
    "pptx": "/app/output/presentation.pptx",
    "pdf": "/app/output/rendered/presentation.pdf",
    "png_dir": "/app/output/rendered/slides",
    "evidence_map": "/app/output/build/evidence_map.json",
    "audit": "/app/output/build/audit.json",
    "evidence_verification": "/app/output/build/evidence_verification.json",
    "story_validation": "/app/output/build/story_validation.json",
    "render_report": "/app/output/rendered/render_report.json",
    "render_fidelity": "/app/output/rendered/render_fidelity.json",
    "run_metrics": "/app/output/build/run_metrics.json",
    "visual_review_manifest": "/app/output/review/slide_reviews.json",
    "visual_review_validation": "/app/output/review/review_validation.json"
  },
  "sources": [],
  "uncertainties": ["Synthetic partial: final gates are not complete."],
  "changes": ["Only actually executed stages may be recorded."]
}
```

路径检查的实际范围和规则：

- 对字符串字段中可识别的 `.pptx/.pdf/.png/.json/.md/.txt/.csv` 文件路径及 `dir/directory/folder` 目录路径进行检查；它不是任意自定义路径语义的通用解析器。
- 普通产物路径相对于 `/app/output` 解析，必须位于声明的 output root 内、实际存在且不能是符号链接。来源引用位于 `.sources[]`、`.inputs[]`、`.source_deck` 时，相对路径按 `case.json` 所在目录解析，允许是外部只读输入；来源符号链接不跟随。
- 只列实际生成的产物。尚未生成 PDF/PNG 时按原合同使用 `null`、空值或明确缺失状态，不得保留未来计划路径冒充文件。
- `sources`、`uncertainties`、`changes` 推荐但实际是否必需仍由原合同决定；缺少时校验器会 warning。科学不确定性不能因合同未强制而省略。
- 校验器扫描 result 中的常见凭证模式；不得复制 token、API key、密码或账号秘密。

## 4. 声明 `success` 的完整硬性条件

以下条件必须 **同时成立**。

### 4.1 合同和主产物

1. result 是 JSON object，`case_id` 匹配当前 case；原合同全部 required 字段存在且类型/已支持约束通过；必需字符串非空；合同可识别。
2. `artifacts.pptx`（也识别 `artifacts.presentation`、`artifacts.deck`）或 `primary_output` 指向当前真实 `.pptx` 文件。主 PPTX 计算出的 SHA-256 是所有后续报告的共同版本锚点。
3. 所有被校验器识别的输出路径存在并在 output root 内；无输出 symlink；无潜在凭证字符串。

### 4.2 固定报告路径、状态和版本

| 报告 | 必要状态 | 额外条件 |
|---|---|---|
| `build/build_report.json` | `success` | `output_sha256` 等于当前 PPTX。 |
| `build/audit.json` | `pass` 或 `review` | `sha256` 等于当前 PPTX；`case_requirement_checks.performed=true`；`target_template_check.performed=true`、`accepted=true`，且 `slide_checks` 与 `summary.slides` 数一致，每页均实际匹配目标模板。 |
| `rendered/render_report.json` | `rendered` 或 `rendered_with_warnings` | `source.sha256` 等于当前 PPTX；存在真实 PDF 和 PNG 目录，`png_count>=1` 且目录中 `slide-*.png` 数量一致。 |
| `build/evidence_verification.json` | `pass` | `success_gate.accepted=true`，`pptx_actual_sha256` 等于当前 PPTX。 |
| `build/story_validation.json` | `pass` | `success_gate.accepted=true`，spec/case/evidence/PPTX 哈希均为当前版本；真实学术案例还须 `research_story_checked=true`。 |
| `rendered/render_fidelity.json` | `pass` 或 `review` | PPTX/PDF 哈希与当前产物一致；`text_coverage.status="available"`，并由 render report 绑定该报告 SHA-256。warning 仍须看图处置。 |
| `review/review_validation.json` | `pass` | `success_gate.accepted=true`，`pptx_sha256` 等于当前 PPTX。 |

以上 JSON 必须存在且可解析。仅命令退出 0 不足：evidence 为 `review` 时可能退出 0，最终仍拒绝。审计 `review` 或渲染带 warning 只有在实际视觉复核与 warning disposition 全部接受后才可能成功。

若 `build_report.migration_mode` 非空，还必须有 `build/migration_report.json`，其 `status="success"` 且 `builder.returncode=0`。未审查源对象、未解决 SmartArt/OLE 等价物或其他迁移缺口的迁移报告不能作为完成证明。

### 4.3 独立要求和目标模板

`run_requirements.json` 必须真实提供并参与 audit，以检查当前 `case_id`、正整数 `expected_slide_count`、可选总时长/容差和每页 notes。`target_template.path + sha256` 应固定独立目标身份：新建/跨模板迁移填目标模板；原稿原位适配填任务指定的 starting deck。最终每页布局、占位符和主题签名必须与该文件实际匹配，详见 `run-requirements.example.json` 的字段说明和 `build-spec.md`。

**原位适配的身份声明**：builder 按真实 starting deck path/SHA-256 填写 `target_template`，role 为 `starting_deck_provides_target_template`。independent audit 仍须核对 requirements 中的目标文件并检查每页 layout/placeholder/master/theme 签名；缺失或不一致身份绑定不能通过成功门禁。每次输入变更都要重建、重审，不能手工沿用旧 hash。

### 4.4 科学来源与 Agent 语义复核

证据报告 `pass` 表示机械检查无 error/warning，且每条 claim 都有精确的 Agent 语义复核记录。所有 claim 引文、来源哈希/页码、图片文件哈希与嵌入 blob、原生 visual 来源复核和 `mapped_existing_text` 必须满足 `evidence-spec.md`。pending 或仅“quote match”均不够。

### 4.5 研究角色、结论依赖与实际讲稿

真实学术案例必须覆盖 question、method、result、limitation、conclusion，结论显式引用 result 角色中的关键结果，limitation 有具体页和来源主张。角色可共享页面，但不得引用其他页面的 claim 充当本地证据。完整字段见 `story-and-fidelity.md`。

`story_validation.json` 必须与当前 spec 和 evidence map 的 story 一致，speaker beat 的 claim/visual 引用均在本页解析，beat 时长合计等于页面时长，编译后的讲稿文本和哈希能从重新打开的 PPTX 中核实。`research_story_checked=true` 只表示这些结构和绑定检查已执行，不证明科学蕴含。仅在实际 case 同时含 `synthetic_only=true` 和非空 `synthetic_label` 时才允许合成例外，不能由 Agent 在规格中自行豁免真实案例。

### 4.6 实际逐页视觉复核

`review/slide_reviews.json` 必须绑定当前 PPTX、PDF 和每张实际 PNG。每张页记录均须：

- `status="reviewed"`、`reviewer="agent"`、非空 `reviewed_utc`；PNG 路径及 SHA-256 与本轮导出一致；
- `no_clipping`、`no_unintended_overlap`、`text_legible`、`figures_legible`、`fonts_verified`、`target_appearance_verified` 全部为布尔值；
- 非空、页特定的 `observations`；`release_recommendation` 只能为 `release` 或 `partial`。无失败 check/issues 且已明确审阅通过的页面必须为 `release`；任一 check 为 false 或 `issues` 非空时必须为 `partial`，存在此页即不能最终成功；
- 每条当前 audit/render warning 都有匹配 `origin/code/slide` 的 disposition，`reviewer="agent"`、具体 reason、`visual_confirmation=true`，action 为 `accepted_after_inspection` 或 `residual_limitation`。任何 residual limitation 都使最终状态保持 `partial`；陈旧 warning disposition 也会被拒绝。

只有 Agent 实际打开并检查这些图片后才可填写 reviewed。`review_slides.py` 仅核验证书记录与哈希，不自动判断图片。`status="review"` 的 review validation 即使退出 0 也不满足成功。

### 4.7 最终校验退出与警告语义

```bash
python "$SKILL_DIR/scripts/check_result.py" \
  --case /input/case.json --result /app/output/result.json \
  --output-dir /app/output --out /app/output/result_validation.json
```

`result_validation.json.errors` 必须为空且命令返回 0。报告通常应为 `valid`；通用 `valid_with_warnings` 不会被脚本单独当作失败，但 Agent 必须逐项判断警告。缺失 sources/changes、无法识别的自定义约束或任何影响任务完整性的 warning 都不能被忽略；不能证明已完成时仍为 `partial`。

结构校验即使通过也不认证科研正确性或视觉质量，只有上述真实语义/视觉记录与机械门禁共同支撑最终状态。不要把示例、其他 PPTX 版本或上一份 result validation 复制到当前运行。

## 5. `run_pipeline.py` 的成功回路

首轮管线执行 prepare/inventory → build/migrate → audit → evidence verification → story validation → render → render fidelity → 初始化 pending review，然后明确返回 `partial`。Agent 必须打开实际 PNG、完成 review manifest、填齐原合同字段，再以 **相同全局 deadline** 和相同 case/input/output/work/spec/template/requirements 参数 resume：

```bash
python "$SKILL_DIR/scripts/run_pipeline.py" \
  --case /input/case.json --input-dir /input \
  --output-dir /app/output --work-dir /app/work \
  --spec /app/work/deck_spec.json \
  --template /input/actual-template-or-required-starting-deck.pptx \
  --requirements /app/work/run_requirements.json \
  --deadline-epoch "$RUN_DEADLINE_EPOCH" \
  --resume-after-review
```

原稿模式另传 `--starting-deck`；跨模板模式同时传 `--starting-deck` 与 `--template`。resume 先验证 review，再内部尝试最终成功并调用 check_result；任何最终错误都会把 result 恢复为 `partial`。不得把内部临时置 success、review 返回 0 或旧 run_state 当作完成证明。

中途失败路径会写实际产物、运行变更和 `result_validation.json` 并返回非零。时间预算、阶段预留及完整首轮命令见 `artifact-budget.md`。
