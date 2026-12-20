# 合成 smoke 报告模式与当前 42 项检查

本文对应当前 `tests/smoke_test.py`。测试仅覆盖接口、对象结构、页面渲染和故障门禁；不是组织方案例、真实科研正确性证明、基础 Agent 对照或官方评分。

## 1. `self_test_report.json` 字段

| 路径 | 含义 |
|---|---|
| `schema_version` | 当前为 `1.0`。 |
| `status` | 全套件为 `passed` 或 `failed`，不等同案例 result 的 success。 |
| `synthetic_only` | 必须为 `true`，输入由测试现场生成。 |
| `started_utc`、`finished_utc` | 实际套件时间。 |
| `work_dir` | 隔离临时目录，不属于提交资源。 |
| `python` | 实际 Python 信息。未记录的依赖版本不得补写。 |
| `checks[]` | 每次 CLI 调用一项，Python assert 不另计数。 |
| `check_count`、`passed_checks` | 当前完整通过时分别为 42、42。 |
| `error` | 全部通过时为 `null`，否则为实际异常摘要。 |
| `scope_limit` | 明确限制非组织方案例、科学验证、对照或官方分数。 |

每个 `checks[]` 字段结构如下，路径和输出以新报告为准：

```json
{
  "name": "input inventory",
  "tool": "inventory_inputs",
  "command": ["python", "/actual/skill/scripts/inventory_inputs.py"],
  "returncode": 0,
  "expected_returncode": 0,
  "stdout": "actual bounded stdout tail",
  "stderr": "actual bounded stderr tail",
  "passed": true
}
```

返回 2 的负向测试可以是 smoke 的 PASS，表示系统正确拒绝违规结果，不是一次成功交付。脚本还会断言实际 PPTX 页序、旧内容清理、原生 table/chart 存在、嵌套合同结构与 PDF 失效，这些断言不另计 CLI 检查项。

## 2. 当前 42 项检查（名称与源码一致）

| # | 检查名 | 要点 |
|---|---|---|
| 1 | input inventory | 实际输入清点、哈希和分页文本报告。 |
| 2 | template inventory | 模板母版、版式、占位符清点。 |
| 3 | new deck with takeaway and template-example removal | 从含示例页的模板新建两页并排除示例。 |
| 4 | structural, template and case-constraint audit | 独立模板、页数、时长、备注和证据审计。 |
| 5 | wrong target template is independently rejected | 错误目标模板被拒绝。 |
| 6 | hash-only target requirement cannot bypass independent audit | 无 path 的 hash-only 要求不能伪装独立审核。 |
| 7 | starting-deck reverse order | 起始稿第 2、1 页重排并按任务 prune 第 3 页。 |
| 8 | reordered evidence audit | 最终页序与 evidence map 一致。 |
| 9 | cross-template A to B migration | A→B 规格重建及源图片 shape-id 导出。 |
| 10 | migrated pages bind to target layout and theme | 独立检查 B 的布局和主题签名。 |
| 11 | textbox-title navigation page | Blank 布局的可编辑 `Title-*` 文本框页。 |
| 12 | textbox-title does not require body evidence | 纯标题导航页不被误判缺正文 claim。 |
| 13 | text/figure conflict is not silent | text 模式与 figures 冲突显式失败。 |
| 14 | minimum-size unresolved overflow is partial | 最小字号仍溢出时失败并保持部分结果。 |
| 15 | native table cannot bypass evidence check | 无证据原生表格不能规避审计。 |
| 16 | editable native table and chart build | PPTX 中存在真实原生表格和图表。 |
| 17 | native visuals require and accept explicit source review | 原生对象 ID/kind 对账，并核验 2 个图表点的缓存值和 1 行表格实际单元格的独立来源（此处数值均为合成材料）。 |
| 18 | native table row cannot rely on whole-table source review | 删除实际表格行的来源记录时被拒绝，整表复核不能漏行。 |
| 19 | one review cannot cover an unregistered extra native object | 漏登记的额外实际图表不能被另一对象复核覆盖。 |
| 20 | actual PPTX chart value and direct source value are both enforced | 实际缓存图值与声明不符且不在引文中时被拒绝。 |
| 21 | unreviewed chart datum cannot produce evidence pass | 缺逐点语义复核的报告只能进入 review。 |
| 22 | computed value requires explicit derivation without fake literal requirement | 有来源和具体推导的计算值不会被迫假冒原文直接数字。 |
| 23 | distorted picture and stale hash rejected | 图片拉伸和陈旧 evidence hash 被拒绝。 |
| 24 | non-object evidence produces failure report | 非对象 evidence 形成失败报告而非未处理异常。 |
| 25 | real PDF and PNG rendering | 实际导出两页 PDF 和两张 PNG。 |
| 26 | early render failure invalidates stale success | 渲染失败移除旧 PDF 等陈旧产物。 |
| 27 | restore successful render | 恢复有效输入后重新渲染。 |
| 28 | success without evidence or visual reports rejected | 缺新严格报告时 success 被拒绝。 |
| 29 | real PDF quote and claim verification | 真实 PDF 页引用、claim 和语义记录核验。 |
| 30 | fabricated quote cannot pass source verification | 源页不存在的引文被拒绝。 |
| 31 | initialize actual slide review manifest | 每页从 pending 开始，不自动声称看图。 |
| 32 | pending visual attestations remain non-success | pending review validate 返回 2。 |
| 33 | pending visual review cannot pass final success gate | 最终门禁拒绝 pending 视觉记录。 |
| 34 | prepare honest partial before scientific work | 科学工作前创建真实 partial 和最小 run state。 |
| 35 | early partial remains contract-valid | early partial 通过原合同校验。 |
| 36 | initializer never overwrites successful result | 初始化器拒绝覆盖已有 success。 |
| 37 | nested contract partial preserves object-array messages | 点路径初始化和对象数组 change/uncertainty 类型合法。 |
| 38 | dotted fields and direction prose validate consistently | `artifacts.pptx` 嵌套读取，`direction` 不误判目录，绝对 source path 有效。 |
| 39 | PDF source region crop with provenance | 实际 PDF 区域裁切并记录坐标、DPI、页码、哈希。 |
| 40 | missing reports cannot pass success gate | 缺整套报告时拒绝 success。 |
| 41 | damaged audit cannot pass success gate | 损坏 audit JSON 时拒绝 success。 |
| 42 | restored reports still require real visual review | 恢复机械报告后仍拒绝 pending 视觉复核。 |

最终实际 `self_test_report.json` 为 `status="passed"`、`check_count=42`、`passed_checks=42`、`error=null`；起止时间为 `2026-12-20T07:26:57.644684+00:00` 至 `2026-12-20T07:27:32.846095+00:00`，Python 3.12.4。提交包不包含临时二进制或这份运行报告。

## 3. Pending 拒绝与真实正向成功是两个阶段

smoke 特意证明视觉记录 pending 时必须拒绝 success，没有自动看图捷径。机械逻辑覆盖与真实科研判断也不能相互替代。

当前代码另有 `tests/story_render_recovery_test.py` 的 43 项主线/PDF 保真/恢复检查，以及 8 页 A→B 合成科研式案例。后者每页有备注和时长，共 16 个 speaker beats，包含 3 个图表实际值、3 个表格数据行及各自来源复核；Agent 先查看真实源页再迁移，成品生成实际 PDF 和 8 张 PNG，第二次原样完整命令使用内容指纹复用机械产物。最新首次机械流程为 22.173 s，同指纹复用为 2.497 s。主代理逐页打开当前 PNG；重建后仅在每张 PNG 哈希完全相同时重绑定相同观察到新 PPTX/PDF。最终 8 页和另一个 5 页恢复案例的 `result_validation.json` 均为 `status=valid`、0 errors、0 warnings，复用与正向结果均只对该合成版本成立，详见 `SELF_TEST.md`。

反向路径仍然保留：处于 review 的非完整证据、缺审核模板、pending 图像、残余问题或错误报告都不能转为 success。上述正向结果仅属于合成接口，不能外推真实论文、正式三案例增益或正式成绩。

## 4. 复跑与审查边界

```bash
PYTHONDONTWRITEBYTECODE=1 python -B tests/smoke_test.py \
  --work-dir /tmp/academic-ppt-skill-test
PYTHONDONTWRITEBYTECODE=1 python -B tests/story_render_recovery_test.py \
  --work-dir /tmp/academic-ppt-story-render-test
```

新报告必须重新检查计数、预期返回码和 error，不得沿用旧的“42/42”文字替代执行。真实成功还需 Agent 实际看图并完成原文语义复核。完整门槛见 `result-json.md`。
