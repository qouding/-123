# 合成 smoke 报告模式与当前 38 项检查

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
| `check_count`、`passed_checks` | 当前完整通过时分别为 38、38。 |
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

## 2. 当前 38 项检查（名称与源码一致）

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
| 17 | native visuals require and accept explicit source review | 逐项 native visual review 支持证据核验。 |
| 18 | one review cannot cover an unregistered extra native object | 漏登记的额外实际图表不能被另一对象复核覆盖。 |
| 19 | distorted picture and stale hash rejected | 图片拉伸和陈旧 evidence hash 被拒绝。 |
| 20 | non-object evidence produces failure report | 非对象 evidence 形成失败报告而非未处理异常。 |
| 21 | real PDF and PNG rendering | 实际导出两页 PDF 和两张 PNG。 |
| 22 | early render failure invalidates stale success | 渲染失败移除旧 PDF 等陈旧产物。 |
| 23 | restore successful render | 恢复有效输入后重新渲染。 |
| 24 | success without evidence or visual reports rejected | 缺新严格报告时 success 被拒绝。 |
| 25 | real PDF quote and claim verification | 真实 PDF 页引用、claim 和语义记录核验。 |
| 26 | fabricated quote cannot pass source verification | 源页不存在的引文被拒绝。 |
| 27 | initialize actual slide review manifest | 每页从 pending 开始，不自动声称看图。 |
| 28 | pending visual attestations remain non-success | pending review validate 返回 2。 |
| 29 | pending visual review cannot pass final success gate | 最终门禁拒绝 pending 视觉记录。 |
| 30 | prepare honest partial before scientific work | 科学工作前创建真实 partial 和最小 run state。 |
| 31 | early partial remains contract-valid | early partial 通过原合同校验。 |
| 32 | initializer never overwrites successful result | 初始化器拒绝覆盖已有 success。 |
| 33 | nested contract partial preserves object-array messages | 点路径初始化和对象数组 change/uncertainty 类型合法。 |
| 34 | dotted fields and direction prose validate consistently | `artifacts.pptx` 嵌套读取，`direction` 不误判目录，绝对 source path 有效。 |
| 35 | PDF source region crop with provenance | 实际 PDF 区域裁切并记录坐标、DPI、页码、哈希。 |
| 36 | missing reports cannot pass success gate | 缺整套报告时拒绝 success。 |
| 37 | damaged audit cannot pass success gate | 损坏 audit JSON 时拒绝 success。 |
| 38 | restored reports still require real visual review | 恢复机械报告后仍拒绝 pending 视觉复核。 |

当前实际报告位于隔离运行目录 `/tmp/ppt-skill-final-v3/self_test_report.json`，为 `status="passed"`、`check_count=38`、`passed_checks=38`、`error=null`；起止时间为 `2026-12-14T03:14:40.469826+00:00` 至 `2026-12-14T03:14:55.623502+00:00`，Python 3.12.4。提交包不包含临时二进制或这份运行报告。

## 3. Pending 拒绝与真实正向成功是两个阶段

smoke 特意证明视觉记录 pending 时必须拒绝 success，没有自动看图捷径。机械逻辑覆盖与真实科研判断也不能相互替代。

当前代码的正向回路另行在原位适配中验证：先执行独立 prepare，模拟 early result 存在而 run state 缺失，再由 `run_pipeline.py` 受控恢复；构建、独立目标和 requirements 审计、真实 PDF 引文验证、渲染均完成。主代理实际打开联系表及两张全分辨率 PNG 后才填写逐页记录，干净页使用 `release_recommendation="release"`。最终以同一绝对 deadline 执行 `--resume-after-review`，返回 success；实际 `/tmp/ppt-v3-inplace/output/result_validation.json` 为 valid、0 errors、0 warnings。原生图表和跨模板迁移也分别查看过实际渲染页。

反向路径仍然保留：处于 review 的非完整证据、缺审核模板、pending 图像、残余问题或错误报告都不能转为 success。上述正向结果仅属于合成接口，不能外推真实论文、正式三案例增益或正式成绩。

## 4. 复跑与审查边界

```bash
PYTHONDONTWRITEBYTECODE=1 python tests/smoke_test.py --work-dir /tmp/academic-ppt-skill-test
```

新报告必须重新检查计数、预期返回码和 error，不得沿用旧的“38/38”文字替代执行。真实成功还需 Agent 实际看图并完成原文语义复核。完整门槛见 `result-json.md`。
