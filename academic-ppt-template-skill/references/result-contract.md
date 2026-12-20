# 最终结果合同（兼容索引）

当前规范已集中到 **[`result-json.md`](result-json.md)**；字段形状见 **[`check-result-fields.json`](check-result-fields.json)**。旧链接保留在此以避免入口失效，状态判断以当前 `scripts/check_result.py` 和新规范为准。

不可省略的原则：

1. `/input/case.json` 的原 `output_contract` 是字段权威，必须保留其字段名、路径、类型和 `case_id`。
2. 在分析和构建前用 `prepare_run.py` 写出诚实、合同形状的 `partial`；类型化占位不是科学结果。
3. `success` 不只要求 PPTX/PDF/PNG 和 build/audit/render 报告，还要求独立 requirements/target template audit、`evidence_verification.status=pass`、当前主线 `story_validation.status=pass`、可用的 PDF 保真诊断、真实逐页 `review_validation.status=pass`、全部当前哈希一致，以及跨模板时的成功 migration report。
4. evidence/review 的 `review` 状态、视觉记录 pending、残留限制或任何不完整均不能声明成功，即使某个中间命令返回 0。
5. 最终运行 `check_result.py`，产物路径只指向真实存在文件；结构合法不证明科研正确或视觉质量。

时间盒与 resume 规则见 [`artifact-budget.md`](artifact-budget.md)。
