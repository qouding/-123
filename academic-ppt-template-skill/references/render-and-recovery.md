# 渲染、保真诊断与故障恢复

主线/讲稿字段、PDF 文本/字号/字体诊断的完整定义见 **[`story-and-fidelity.md`](story-and-fidelity.md)**；最终状态门槛见 **[`result-json.md`](result-json.md)**。

## 1. 环境与版本

每次运行记录 Python、`python-pptx`、Pillow、LibreOffice、Poppler、fontconfig 和实际字体。缺失工具写 `null` 或错误原因，不能填入预期版本。渲染使用独立 LibreOffice profile，避免并发运行共用用户配置导致无输出。

除 `soffice`、`pdfinfo`、`pdftoppm` 外，完整保真诊断还需要 `pdftotext`、`pdftohtml`、`pdffonts` 和 `fc-match`。缺少 `pdftohtml` 等必要工具时不得声称文本字号或 PDF 字体已核实；缺少文本覆盖诊断会使最终成功门禁失败。

```bash
python -c "import pptx, PIL; print(pptx.__version__, PIL.__version__)"
soffice --version
fc-match Calibri
pdffonts /app/output/rendered/presentation.pdf
```

安装 Python 依赖使用 `python -m pip install -r requirements.txt`。如果运行环境离线且无依赖，停止依赖该软件的动作，保存其他真实产物并标记限制。

## 2. 真实导出和诊断顺序

`render_deck.py` 执行 PPTX→PDF→逐页 PNG，生成 contact sheet、`fonts.txt` 和 `render_report.json`，检查 PDF 页数、PNG 数量和尺寸及标题文本。随后 `render_fidelity.py` 对当前 PDF 检查正文/组合文本/表格单元格覆盖、单词边界、实际字号、请求/解析字体和 PDF base fonts，并把 warning 合并回 render report。

文本未连续提取、短文本重复或原生图表标签未进入普通段落覆盖都不自动等于裁切。应打开对应当前 PNG，区分阅读顺序、矢量化、实际截断和缺字。`pdftohtml` 固定 `zoom=1.0` 后才把文本大小记录为 PDF points；不能使用默认 1.5 倍值直接标记 pt。

逐页至少检查：

- 页面是否空白、缺失、重复或错序；
- 文本是否截断、重叠、越界或异常换行；
- 字体替换是否损坏符号、CJK、希腊字母和数学式；
- 图像是否丢失、变形、模糊或裁掉轴/图例；
- 原生表格/图表的标签、单位和数值是否可读；
- 旧模板元素是否残留；
- 讲稿备注是否仍对应正确页面（由 PPTX/主线结构检查，PNG 本身不含备注）。

contact sheet 用于整册筛查，密集页和 warning 页仍需打开单页 PNG。自动检查与 Agent 视觉复核分别记录；脚本不会看图。

## 3. 两级复用的边界

### 完整机械复用

`work/mechanical_cache.json` 的指纹绑定 case、spec、requirements、目标/起始稿、每个输入文件和全部运行 Python 脚本，并核对 PPTX/PDF/evidence、六类独立报告及逐页 PNG 哈希。只有缓存和当前实际产物完全一致，才跳过 inventory、build、audit、evidence、story、render 和 render fidelity。

完整复用**不跳过真实视觉复核**。已有 review manifest 也必须在当前 PPTX/PDF/PNG 哈希下有效；不能因缓存命中把 pending 改成 reviewed。

### 仅构建阶段复用

`work/build_stage_cache.json` 只绑定构建相关脚本、case/spec/requirements、全部输入和模板/起始稿，用于渲染器或后续诊断失败后的恢复。它只复用 hash-validated 的可编辑 PPTX 和 build/evidence/migration 报告，随后仍重新执行独立模板/要求审计、来源与原生数据核对、主线检查、真实渲染和保真诊断。

非完整缓存路径每次都会刷新 `input_inventory.json` 和分页文本，防止输入集变化后沿用旧清单。指定 `--no-reuse` 可强制新构建和渲染，但不能强制跳过 Agent 看图。已有成功结果受保护；验证新版本应使用独立 output/work 目录。

## 4. 常见故障与陈旧产物

- `soffice` 返回零但 PDF 不存在：视为导出失败，读取 stderr 和输出目录，不继续伪造成功记录。
- PDF 页数不符：检查隐藏页、损坏包及导出日志，不通过复制 PNG 掩盖。
- 渲染失败：不得让旧 PDF 被当作当前成功产物；恢复后重跑渲染和保真诊断。
- PDF 文本缺失：以当前 PPTX/PDF 哈希核对；旧 PDF 不含新文本时必须进入 `render_text_not_found` disposition 通道，不能静默通过。
- 字体替换：用 `fc-match` 和 `pdffonts` 核实请求、解析和实际字体，再检查当前 PNG 的字形和换行。
- 看图范围：初始化清单把含图/表/图表或有当前 warning 的页标为 `full_png_required`，其余页为 `contact_sheet_permitted_if_legible`；联系表上看不清任何文字时仍须打开单页 PNG。同一 warning 码可用一条带 `slides` 列表的 disposition 覆盖多页，但每页仍需自己的 reviewed 记录。
- 文字与背景同色（`render_text_color_matches_background`）：常见于深色封面继承了母版的深色标题样式。用页面 `title_color`/`subtitle_color` 显式指定颜色后重建，并重新看图；该诊断只比较文本框内的主色，渐变或图片背景仍以看图为准。
- 图片丢失：检查源路径、包内 media、格式和 LibreOffice 支持性；转换格式须保留 provenance。
- 特殊对象损坏：保留原对象并记录限制，或按任务许可构建有据等效对象；不要无记录地光栅化整页。
- 导出超时：一次诊断后使用独立 profile/替代渲染器；同一策略失败两次即停止。

## 5. 部分结果与操作性消息

渲染不可用时仍可交付真实 PPTX、证据映射、构建/审计报告，但 `status` 必须为 `partial`，PDF/PNG 字段依原合同写 `null` 或省略，并明确未验证导出一致性。只有实际存在的文件才能列为产物。

初始化占位和控制器错误会分别写入 partial 的 `uncertainties`，同时逐字登记到 run state 或 `work/operational_uncertainties.json`。只有所有其他最终门禁通过后，控制器才从**当前** `uncertainties` 移除这些已登记的操作性消息；Agent 写入的科学限制按原值保留，故障历史仍保留在 `changes`。终审失败会立即恢复 partial 并记录新的实际错误。

## 6. 看图、warning disposition 与终审

`review_slides.py init` 只生成与当前 PPTX/PDF/PNG 哈希绑定的 pending 清单。Agent 实际看图后填写逐页 observations、六项布尔检查、issues/release recommendation，以及每条当前 audit/render warning 的 disposition。

`accepted_after_inspection` 只用于看图后确认的误报或可接受诊断；`residual_limitation` 使最终状态保持 partial。相同 PNG SHA-256 可支持此前实际观察的同像素复用，但必须明确记录来源并重新绑定当前 PPTX/PDF；像素变化必须重新打开。

只有 `review_slides.py validate` 产生 `status=pass` 且 `success_gate.accepted=true`，才能继续 `check_result.py`。pending、false check、未解决问题、残留限制、陈旧 disposition 或缺失必要诊断均不能成功。
