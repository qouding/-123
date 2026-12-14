# 合成回归与多页验证记录

## 1. 基础套件：42/42 通过

2026-12-14 UTC 在隔离临时目录执行当前 `tests/smoke_test.py`。实际 `/tmp/ppt-v4-base-table-verbatim/self_test_report.json` 记录 `status=passed`、`check_count=42`、`passed_checks=42`、`error=null`，起止时间为 `2026-12-14T11:48:03.053449+00:00` 至 `2026-12-14T11:48:18.230757+00:00`，Python 3.12.4。报告和运行生成的二进制产物均未混入提交包。

覆盖模板/起始稿识别、A→B 重建、源对象与目标身份核验、证据和引文、原生图表逐点和表格逐行来源、错误实际值及漏行拒绝、计算值推导说明、真实 PDF/PNG 导出、pending 拒绝、合同类型、恢复和最终成功门禁。负向测试的通过是正确拒绝违规结果；42 项并不包括下节全文机械与真实正向回路，更不是官方科学案例或基础 Agent 对照。逐项名称见 [`references/selftest-schema.md`](references/selftest-schema.md)。

复跑依赖本机实际的 LibreOffice、Poppler 和 Python 包。`reportlab` 仅用于测试现场生成合成源 PDF，不代替读取正式案例。重新运行后必须读取新报告，不得沿用本文计数代替执行。

```bash
python -m pip install -r requirements.txt
PYTHONDONTWRITEBYTECODE=1 python tests/smoke_test.py --work-dir /tmp/academic-ppt-skill-smoke
```

## 2. 8 页跨模板科研式压力案例

`tests/realistic_case_test.py` 生成完全标注为 synthetic 的 8 页源 PPTX A、不同母版/布局名目标模板 B、8 页可抽取文本的源 PDF、两张位图、原生图表和原生表格。页面涵盖问题/方法、图、表、计算、限制和结论，固定 320 秒总时长并要求每页备注。它不是公开或隐藏的组织方案例，不含真实科研结论。

`prepare` 会渲染源 A、检查真实 PDF 分页引文，并在所有源对象 `source_review.status=pending` 时停止。Agent 必须先打开 `source_A_render/contact_sheet.png` 以及必要的详细源图，检查每个实际对象迁移决策，才能将该轮的 source review 标为 reviewed。

随后 `run` 用**同一绝对 900 秒 deadline 和相同命令对象**执行两次完整控制器。最新实际报告为 `/tmp/ppt-v4-realistic-verified.4cYdyg/realistic_case_report.json`：

- 运行时间：`2026-12-14T11:48:53.258313+00:00` 至 `11:49:00.727304+00:00`；
- 首次全量机械运行：`7.061 s`；第二次原样机械复用：`0.383 s`；
- 第二次记录 `mechanical_reuse=true`，跳过 inventory/build/audit/evidence_verification/render；
- 当前 PPTX、PDF、evidence map、review manifest 和机械缓存的 SHA-256 在复跑前后均不变；两种载体与 PNG 均为 8 页；
- 证据报告核验 3 个实际原生图表数值点和 3 个表格数据行。

这些耗时只测本次本机机械命令，**不包含**论文阅读、规格撰写、Agent 视觉复核或模型请求；不能据此声称其它任务的加速比例或控制力。输出和记录明确标记 `baseline_agent_comparison=not_performed`、`official_score=null`。

首次素材中的 y 轴名称被素材生成器裁掉了首字母。Agent 在实际阅图时发现并修正该图，重新准备输入、重新构建和复核；没有把它误判为通过，也没有把旧视觉记录套到修改后的像素上。这是测试中发现真实问题的证据，不在前面计数中伪造一次“自动视觉检查通过”。

## 3. 真实 Agent 复核后的最终成功

两轮机械测试后，Agent 打开当前 8 页成品联系表，逐页检查主体、边界、图注、目标模板外观和限制语。此前已实际打开过的高风险页 PNG 仅有在当前 PNG SHA-256 完全相同时才复用对应观察；修改过的位图页曾在修正后重新打开完整分辨率图。最后一轮 8 个 PNG 均与该已实际查看版本一致，清单明确记录同像素依据并重新绑定本轮 PPTX/PDF。

最终 `output/review/review_validation.json` 为 `pass`、`reviewed_png_count=8`、`expected_png_count=8`、0 errors；`output/result_validation.json` 在 `2026-12-14T11:50:16.110490+00:00` 为 **`status=valid`、0 errors、0 warnings**，result 才保留 success。这些是合成接口的正确执行结果，不报告为官方 outcome。

复跑流程：

```bash
PYTHONDONTWRITEBYTECODE=1 python tests/realistic_case_test.py prepare \
  --work-dir /tmp/academic-ppt-skill-realistic
# 实际打开新源 PNG，逐对象记录 source_review 后才执行：
PYTHONDONTWRITEBYTECODE=1 python tests/realistic_case_test.py run \
  --work-dir /tmp/academic-ppt-skill-realistic
# 查看新 output/rendered/contact_sheet.png 和必要的详细 PNG，
# 填写该版本逐页真实 observations/检查/issues 及原合同字段。
# 保持原完整 run_pipeline 参数及 deadline，追加 --resume-after-review 后终审。
```

不要复制上述临时目录中的复核 attestation、绝对路径或旧时间戳；每次修改输入、规格、模板或脚本后，重新执行机械流程并复核新版本。

## 4. 已知历史官方结果与未覆盖范围

同一账号此前两次正式提交的最终状态均为 `partial`：attempt 160072 为 69，attempt 161065 为 70。更细的分项执行日志没有向该账号开放，因此不能宣称已定位唯一扣分原因，也不能用上述合成结果预测下一次的成绩或保证三次重复运行全部成功。

尚未覆盖组织方三个固定案例的科学正确性和使用增益；真实论文复杂语义、中文与扫描源的完整工作流、任意商业字体/母版、PowerPoint 与 LibreOffice 的动画/SmartArt/OLE/专有公式完全一致性，以及全部科学数据格式也未得到证明。合成超长文本和有限表格不能代表全部真实科研写作质量。

对上述情况没有完成当前案例所需的阅读、构建、导出、语义或视觉核验时，保持 `partial` 并写明具体缺口。完整成功门槛见 [`references/result-json.md`](references/result-json.md)，请求/时间预算与同指纹复用见 [`references/artifact-budget.md`](references/artifact-budget.md)。
