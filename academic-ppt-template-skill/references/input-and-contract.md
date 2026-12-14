# 输入发现与要求冻结

> 当前独立检查还需 `/app/work/run_requirements.json`：`expected_slide_count`、`case_id`、可选 `expected_duration_sec`/`duration_tolerance_sec`、`require_notes` 和 `target_template.path+sha256`。字段形状见 **[`run-requirements.example.json`](run-requirements.example.json)**；示例全零哈希不可用于执行。新建/跨模板填目标 B，原稿原位适配填指定 starting deck。早期 partial 和 900 秒安排见 **[`artifact-budget.md`](artifact-budget.md)**。

## 1. 先读合同，再读材料

任务的原始说明、`case.json` 和实际附件共同定义本次工作。不得根据“医学”“材料”等标签猜测论文内容，也不得把示例文件名当作真实输入。

在 `case_requirements.json` 中至少冻结：

```json
{
  "case_id": "从实际 case.json 复制",
  "mode": "create_or_adapt",
  "audience": "实际受众",
  "language": "实际语言",
  "duration_sec": 600,
  "slide_count": {"exact": 10, "min": null, "max": null},
  "required_files": [],
  "starting_deck": null,
  "template": null,
  "output_contract": "原样保留实际对象",
  "forbidden_changes": [],
  "open_interpretations": []
}
```

此结构是工作记录，不替代原 `output_contract`。如果原合同规定不同字段或类型，最终 `result.json` 以原合同为准。

## 2. 输入清点

`inventory_inputs.py` 对输入目录递归清点并计算哈希，PDF 使用 `pdftotext -layout` 提取分页文本。检查：

- 是否同时存在内容起始稿与视觉模板；二者作用不得混淆。
- 是否有多个论文版本、补充材料、数据表或原始图；选择任务明确指定版本。
- 页数、幻灯片数和材料命名是否与任务描述一致。
- PDF 是否仅有扫描图。提取文本很少不等于论文内容很少，应渲染并 OCR。
- 图像文件是否损坏、是否具有异常 DPI、透明背景或极小尺寸。

不要把源文件移动到输出目录后以新版本覆盖原件。所有派生文件写入 `/app/work` 或 `/app/output`，引用源文件时保留原名和哈希。

## 3. 路径和来源

规格中的相对图片路径以规格文件目录为基准。优先使用绝对输入路径或复制到 `/app/work/assets` 的派生资源。最终 `result.json` 中的产物路径应位于 `/app/output` 且真实存在。

来源标识必须稳定：使用输入相对路径加 SHA-256；页级证据使用原 PDF 页码，并可选记录论文印刷页码。二者不一致时，写成 `pdf_page=12, printed_page=4`，不得混用。

## 4. 优先级

发生要求冲突时，先保留不可变的科学材料和原始合同，再处理审美偏好。页数固定时优先精简重复内容，不擅自增页；必须保持原稿页序时，不为了套常用论文结构而重排；指定的字体与可读性默认冲突时，记录实际冲突、渲染结果和所采用的处置。
