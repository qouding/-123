# 900 秒产物预算、阶段 deadline 与可恢复 `partial`

平台的总执行预算是 **900 秒、64 次 model requests、每次 response 含 reasoning 共 16384 tokens**；这里只规范交付物与时间，不把合成 smoke 的运行时长外推到正式案例。目标不是耗满预算，而是尽早留下真实、可校验的产物，并为 Agent 的语义和逐页视觉复核保留不可挤占的时间。

## 1. 一个从任务开始计算的全局 deadline

不要在多次调用中分别重启 780 秒计时。任务开始时确定一个绝对 epoch，并在 prepare、完整管线、review resume 中都传同一个值：

```bash
RUN_DEADLINE_EPOCH="$(python -c 'import time; print(time.time() + 780)')"
export RUN_DEADLINE_EPOCH
```

780 秒是控制器默认预算，给平台 900 秒硬上限名义上留下约 120 秒；实际可用时间须扣除任务启动和 Agent 推理耗时。若已知平台 epoch，直接使用真实 epoch，不要重新加 780。`--budget-seconds` 只相对当前进程设置 deadline，跨两次 pipeline 调用会重新起算，因此恢复时优先用 `--deadline-epoch`。

先立刻写早期 partial，再开始长阅读：

```bash
python "$SKILL_DIR/scripts/prepare_run.py" \
  --case /input/case.json --input-dir /input \
  --output-dir /app/output --work-dir /app/work \
  --requirements /app/work/run_requirements.json \
  --deadline-epoch "$RUN_DEADLINE_EPOCH"
```

初始化器在 PDF 清点前已经写出合同形状的 `result.json`。若 requirements 尚未生成，可先创建真实 requirements，再初始化；显式传入不存在路径会记录错误，不能假装约束已冻结。

## 2. 阶段时间盒：900 秒参考分配

下列是 **Agent 的时间管理线，不是脚本为每阶段独立强制的硬 deadline**。按任务开始后的累计时间控制；材料复杂时提前收敛范围，不能挤掉最后的真实复核。

| 累计时间 | 必须形成的产物/决策 | 到线未完成的动作 |
|---|---|---|
| 0–40 s | 原 `output_contract`、真实 `case_id`、全局 deadline；早期 `partial result.json`；输入与模板/起始稿哈希；requirements 初稿；工具可用性记录。 | 保留清点错误及缺失项，停止无依据构建，按缺口收敛为 partial。 |
| 40–280 s | 阅读原始材料；翻阅源/目标 PPTX 结构及必要 PNG；冻结页数、时长、notes、目标路径/SHA-256；候选 claims 和逐页来源。 | 不继续无止境搜集；删除无证据内容或把具体未解决 claim 标为 partial。 |
| 280–410 s | 读完问题、方法及结果位置后尽早形成完整的当前案例 `deck_spec.json` 和待改进草稿，而非只见局部页就反复重建对象。每页 ID/时长/普通备注与 `notes_beats`、story 角色和结论依赖、每条 claim 的 quote 与 `semantic_review`、每点/行数据证据、跨模板每对象 `source_review` 分批集中完成。 | 不把 pending attestation 改成 reviewed；不得为填满页面编造研究。来源不足的具体 claim/object 保持 partial，其余真实可编辑产物继续保留。 |
| 410–620 s | `presentation.pptx`、build/evidence map、audit、evidence verification、story validation；必要的少量修复重跑。 | 同一方法最多两次失败后换方案/停止；保留最后可读 PPTX 与报告，preliminary 内容仍为 partial。 |
| 620–700 s | 当前 PPTX 的真实 PDF、每页 PNG、render report、render fidelity，并初始化 `review/slide_reviews.json`。 | 导出或必要诊断失败时保存日志，不假造预览；交付可编辑 partial。 |
| 700–840 s | Agent 实际查看整册联系表，逐页形成具体判断，并打开密集、图表/表格、有 warning 或缩略图不足以确定可读性的页；逐页 observations/六检查、warning dispositions；补齐原合同字段；review validation。 | 任何 pending、false check、issues 或 residual limitation 都保持 partial，禁止最后几秒批量填 true。联系表不能替代必要的高清图精读。 |
| 840–880 s | 最终 `check_result.py`、`result_validation.json`、实际产物路径和复跑命令/变化记录。 | 最终校验失败立即恢复/保持 partial；不新增装饰性改动。 |
| 880–900 s | 平台/调用余量，只读核对已保存结果。 | 停止运行新构建或渲染。 |

至少把最后 120–180 秒留给图像复核和最终门禁；没有完整看图，即使 PPTX/PDF/PNG 都已生成也不能成功。页数多或图密集时应把渲染时间线继续前移。

## 3. 控制器自身的 reserve 机制

`run_pipeline.py` 的默认 `--budget-seconds=780` 只在本次调用生成绝对 deadline。每次脚本子阶段的默认 reserve 是 75 秒，build 是 100 秒：若剩余时间不大于 reserve，阶段被跳过以保存 partial；否则子进程 timeout 为 `min(剩余-reserve, 900)`。render 还把渲染命令本身限制到最多 180 秒，`migrate_deck.py` 的 builder 默认 timeout 是 240 秒。

这些 reserve 是脚本剩余时间保护，不等于自动完成 Agent 的视觉复核。`final_validation`/`partial_validation` 使用 reserve 0，但平台硬终止仍可能阻止任何最后写入，因此早期 partial 和阶段性原子 checkpoint 是必要措施。

## 4. 首轮 `run_pipeline`：机械流程完成仍为 partial

源分析和当前案例 spec 完成后：

```bash
python "$SKILL_DIR/scripts/run_pipeline.py" \
  --case /input/case.json --input-dir /input \
  --output-dir /app/output --work-dir /app/work \
  --spec /app/work/deck_spec.json \
  --template /input/actual-target-template-or-starting-deck.pptx \
  --requirements /app/work/run_requirements.json \
  --deadline-epoch "$RUN_DEADLINE_EPOCH"
```

原稿适配把 `--template` 改为 `--starting-deck /input/actual-starting-deck.pptx`；跨模板则同时传 `--starting-deck A --template B`。控制器依次执行：prepare/resume checkpoint → inventory（完整缓存未命中时刷新）→ build/migrate → audit（含 requirements/target template）→ evidence verification → story validation → render → render fidelity → review init。注意 `result.json` 在此刻 **按设计仍是 partial**。

若中途阶段失败，控制器保留实际结果、追加变更和不确定性，尝试执行 partial validation，并返回非零。不要删除这份 partial 重新开始，也不要仅复制旧成功报告。

原位 `--starting-deck` 由 builder 以当前 starting deck 的真实 path/hash 写入 `evidence_map.target_template`，role 为 `starting_deck_provides_target_template`。这只是身份声明；独立 audit 仍重新打开 requirements 指定目标并检查每页 layout/placeholder/master/theme，输入变化后必须重建和重审，不能沿用旧哈希。

## 5. Resume 有两种含义，不能混淆

### 继续/重跑完整机械流程

再次不带 `--resume-after-review` 调用相同命令时，先计算 case、spec、requirements、目标/起始稿、每个输入文件和全部运行脚本的 SHA-256 指纹。若 `/app/work/mechanical_cache.json` 仍与当前指纹及现有 PPTX、PDF、证据、主线/保真报告和其他独立报告完全一致，控制器跳过 inventory/build/audit/evidence/story/render/render fidelity，保留已有 visual manifest 的内容，仅等待真实复核和终审。这样避免修复合同字段或恢复检查时浪费一次整册重建，但不会把 semantic/visual review 当成已完成。

输入、科学内容、模板、要求或任一运行脚本变化，机械缓存就失效，必须重新 build/audit/evidence/render 并以新的 PPTX/PDF/PNG 复核。指定 `--no-reuse` 可强制此机械重跑，不跳过看图。已完成的成功结果不会被另一次 full 调用覆盖；新版本改用独立 output/work 目录。

后续渲染或诊断失败时，`build_stage_cache.json` 只允许复用构建输入和构建脚本完全未变且当前 PPTX/build/evidence/migration 哈希一致的 editable build；inventory、独立 audit、evidence、story、render 和 render fidelity 仍须执行。完整缓存以外的路径每次刷新输入清单和分页文本，不能因旧 inventory 已存在就漏掉输入变化。

`build/run_metrics.json` 只记录实测阶段时长、缓存事件和当前哈希，`request_count=null` 表示控制器没有 Harness 遥测，不得编造请求数、加速百分比或 baseline-Agent 对照。

缓存复用只节省机械重跑。已有 review manifest 不是自动正确，逐页记录仍需与当前哈希和 Agent 的真实阅图相符。相同 PNG SHA-256 可以支持此前实际阅图的重复观察，但须在记录中明确同像素关系并绑定本轮 PPTX/PDF，像素改变则重新打开高清页检查。

### 只恢复视觉复核后的最终门禁

首轮输出不变，Agent 已实际看图并填好 manifest 后：

```bash
python "$SKILL_DIR/scripts/run_pipeline.py" \
  --case /input/case.json --input-dir /input \
  --output-dir /app/output --work-dir /app/work \
  --spec /app/work/deck_spec.json \
  --template /input/actual-target-template-or-starting-deck.pptx \
  --requirements /app/work/run_requirements.json \
  --deadline-epoch "$RUN_DEADLINE_EPOCH" \
  --resume-after-review
```

双输入/起始稿模式必须保持与首轮一致。此模式不更新科学内容，仅执行 review validation 和 final validation；校验失败会恢复 `partial`。不能用 resume 将未重建或未重渲染的旧 review 套到新 PPTX，review 的 PPTX/PDF/PNG 哈希会拒绝这种错配。

## 6. 预算终止规则

- 任何缺失材料、未完成页、未覆盖源对象、未解决 SmartArt/OLE/公式等价物、机械错误、pending claim、主线/讲稿引用或时时不闭合、必要 PDF 诊断不可用、pending/失败视觉复核、未处置 warning、缺失 PDF/PNG、路径/合同不完整，均为 **不完整，保存 `partial`**。
- partial 也写齐当前原 `output_contract` 必需字段，路径只指向真实存在的产物。不要用假路径或复制示例补齐。
- 若原合同区分 `failed`，只在无法形成主要产物且合同允许时使用；管线正常的不完整/中断交付语义是 partial。
- 检查 `run_state.json.deadline`、`remaining_seconds_at_checkpoint`、实际阶段报告与 `result_validation.json`，而不是只看最后一次 stdout。旧状态字段、旧哈希或 `review/render` 退出 0 都不能独立证明成功。
- 时间不足时停止新增范围，优先保留主张正确、证据可追、可编辑且可复核的文件，并明确尚缺哪些审查。最终成功门槛见 `result-json.md`。
