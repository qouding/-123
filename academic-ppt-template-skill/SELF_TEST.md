# 合成回归自测记录

## 范围与结论

2026-12-13 UTC 在本地隔离目录运行 `tests/smoke_test.py`，**20/20 项检查通过**。所有论文式文本、数值、图和模板均由测试脚本现场生成，名称含 `synthetic`，不来自组织方固定案例。通过表示接口和故障门禁按预期工作，不表示科研内容正确、相对基础 Agent 有定量提升或获得特定正式分数。

## 真实执行环境与命令

- Python 3.12.4
- `python-pptx 1.0.2`
- Pillow 12.2.0
- LibreOffice 24.2.7.2
- Poppler 24.02.0（`pdfinfo`、`pdftotext`、`pdftoppm`、`pdffonts`）
- Linux 沙箱，测试总耗时约 10.7 秒；该时间不构成正式案例效率对照

复跑命令：

```bash
python -m pip install -r requirements.txt
PYTHONDONTWRITEBYTECODE=1 python tests/smoke_test.py --work-dir /tmp/academic-ppt-skill-test
```

测试会保留合成输入、PPTX、PDF、逐页 PNG 和 `self_test_report.json`。LibreOffice 与 Poppler 必须可用；不可用时本自测的完整闭环项目会失败，实际 Skill 运行则应按文档交付 `partial`，二者语义不同。

## 通过的检查

| 类别 | 检查项 | 实际期望与结果 |
|---|---|---|
| 输入 | 文件清点、SHA-256、PDF 分页文本、母版/版式清单 | 正常生成 JSON 报告 |
| 模板新建 | 含 3 个示例页的基础 PPTX + 2 页规格 | 示例页被移除，保留 2 个新页，指定母版/版式可重开 |
| 图文模式 | `takeaway` 同时含 bullets、takeaway 与图 | 正文实际存在于 PPTX，未被静默丢弃 |
| 结构审计 | 新建 PPTX 的页数、证据、图比例、哈希与版式 | `pass`，0 错误、0 警告 |
| 起始稿适配 | 原第 2、1 页反向排列，删除未指定第 3 页 | 实际页序与规格一致，证据映射随最终页号更新，审计通过 |
| 无占位符标题 | Blank 版式仅有可编辑 `Title-*` 标题 | 不把标题误当正文，纯导航页可合理无科学证据 |
| 内容冲突 | `layout_mode=text` 但图数组非空 | 构建返回 2，状态 `partial`，报告“cannot be placed”，不静默丢图 |
| 文本容量 | 达到最小字号仍明显无法容纳 | 构建返回 2，状态 `partial`，记录未解决溢出 |
| 原生对象 | 无证据的原生表格结果页 | 审计返回 2，识别 `missing_slide_evidence`，不当作空白页 |
| 图片与版本 | 人为把图拉伸为正方形，并沿用旧证据哈希 | 审计返回 2，检出 `picture_aspect_ratio` 和 `stale_evidence_map` |
| 异常证据 | 顶层是 JSON 数组而不是对象 | 审计返回 2，仍生成失败报告，无未处理 traceback |
| 实际渲染 | 2 页 PPTX 经 LibreOffice→PDF→PNG | 生成 2 页 PDF、2 张 PNG 和联系表，状态 `rendered` |
| 失败恢复 | 在同一输出目录以不存在的 PPTX 重跑渲染 | 返回 2，本轮报告为 `failed`，旧 PDF/PNG 不保留为本轮成功产物 |
| 结果合同 | 含 `case_id`、全部必需字段、实际 PPTX/PDF/PNG 与报告 | `valid`，产物存在，三份报告状态及 PPTX 哈希一致 |
| 严格成功门禁 | 缺失三份报告或把审计报告改坏 | 均返回 2，不能以 `success` 通过；恢复报告后再次通过 |

## 渲染检查

除自动页数、标题文本和尺寸检查外，另查看了本次成功渲染的 `contact_sheet.png` 与结果页 `slide-002.png`。两页顺序正确；结果页标题、takeaway、正文、合成图、坐标刻度及图注可见，未见文本截断、对象重叠或图片拉伸。该观察只针对本次合成图，不能外推到其他字体、复杂 SmartArt 或正式论文模板。

## 未覆盖或不能由本测试证明的事项

- 组织方三个固定案例的科学正确性、实际使用增益和最终评分；
- PowerPoint 原生应用与 LibreOffice 在所有动画、SmartArt、OLE 和专有字体上的完全一致；
- 所有自定义 JSON Schema 方言、多母版极复杂占位符组合和超大文稿的资源边界；
- 真实论文阅读、图表裁切决策和逐页科学证据判断。这些仍由 Agent 在实际案例上完成并接受验证。

测试脚本本身保留完整命令、返回码和输出摘要，便于修改后复核。提交包不包含测试生成的二进制 PPTX/PDF/PNG，以遵守“提交只收文本类文件”的要求。
