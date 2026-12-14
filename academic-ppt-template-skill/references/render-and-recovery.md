# 渲染、比对与故障恢复

## 1. 环境与版本

每次运行记录 Python、`python-pptx`、Pillow、LibreOffice、Poppler 和可用字体。工具缺失写 `null` 或错误原因，不能填入预期版本。渲染脚本使用独立 LibreOffice profile，避免并发运行共用用户配置导致无输出。

建议先执行：

```bash
python -c "import pptx, PIL; print(pptx.__version__, PIL.__version__)"
soffice --version
fc-list
```

安装 Python 依赖使用 `python -m pip install -r requirements.txt`。如果运行环境离线且无依赖，停止依赖该软件的动作，保存其他结果并标记限制。

## 2. 真实导出

`render_deck.py` 执行 PPTX→PDF→逐页 PNG，生成 contact sheet、`fonts.txt` 和 `render_report.json`。它检查 PDF 页数与 PPTX 页数、PNG 数量和尺寸、标题文本在对应 PDF 页中是否可提取。标题检查对艺术字、转曲或严重字体问题可能失效，应结合图片检查，不能把所有告警都自动判为科学内容错误。

逐页至少检查：

- 页面是否空白、缺失、重复或错序；
- 文本是否截断、重叠、越界、异常换行；
- 字体替换是否导致符号、CJK、希腊字母和数学式损坏；
- 图像是否丢失、变形、模糊、裁掉轴/图例；
- 旧模板元素是否残留；
- 讲稿备注是否仍对应正确页面（通过 PPTX 结构检查，PNG 本身不含备注）。

contact sheet 用于整册一致性，密集页面仍需打开单页 PNG。自动检查与人工/Agent 视觉复核应分别记录。

机械导出后用 `review_slides.py init` 生成与当前 PPTX/PDF/PNG 哈希绑定的 pending 清单。Agent 必须打开每个实际 PNG，填写逐页 observations、六项布尔检查、issues/release recommendation，以及每条当前 audit/render warning 的 disposition；脚本不自动看图。pending、任一未降级问题、残留 limitation 或不完整 disposition 均不能成功。只有 `review_slides.py validate` 产生 `status=pass` 且 `success_gate.accepted=true`，才能继续最终 `check_result.py`。完整字段见 **[`result-json.md`](result-json.md)**。

## 3. 常见故障

- `soffice` 返回零但 PDF 不存在：视为导出失败，读取 stderr 和输出目录，不继续伪造成功记录。
- PDF 页数不符：检查起始稿隐藏页、损坏包及导出日志；不通过复制 PNG 掩盖。
- 字体替换：使用 `fc-match`/`fc-list` 核实已安装字体，检查 `pdffonts`。允许替换时选择实际安装且版式相容的字体，构建、审计、渲染完整重跑。
- 图片丢失：检查源路径、包内 media、文件格式及 LibreOffice 支持性；必要时转换为保真 PNG，但记录转换。
- 特殊对象损坏：保留原对象并记录限制，或根据任务许可用可编辑等效对象替代。不要无记录地光栅化整页。
- 导出超时：一次诊断后使用独立 profile/替代渲染器；同一策略失败两次即停止，不反复消耗预算。

## 4. 部分结果

渲染不可用时，仍可交付可打开的 PPTX、证据映射、构建报告和审计报告，但 `status` 必须为 `partial`，PDF/PNG 字段为 `null` 或省略（依原合同），并明确“未验证导出一致性”。只有实际生成的文件才可列为产物。
