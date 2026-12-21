# Evidence-first Academic Slides Skill

一个面向科研汇报生成与局部编辑的可执行 Skill：以原始论文和数据为事实依据，以实际模板和起始演示稿为设计约束，交付可编辑 PPTX、逐页证据映射、真实 PDF/PNG 渲染、演讲备注和可回退版本记录。

## 适用与不适用

适用于从论文生成固定页数学术汇报、按模板重排页序、插入原论文图表、压缩/改写页面、替换有来源的图，以及需要逐页复核的多轮编辑。它不替代论文精读、文献综述、底层科研数据分析，也不会从位图曲线猜取数据。

## 文件

- `SKILL.md`：Agent 触发入口和完整运行流程。
- `scripts/pdf_index.py`：按 PDF 页建立可定位文本索引。
- `scripts/pdf_visual.py`：渲染实际 PDF 页并按已审查坐标裁剪，保存来源与裁剪记录。
- `scripts/deck_tool.py`：模板检查、基于模板建稿、文本/备注/图片/几何局部编辑、结构审计、逐页 diff。
- `scripts/evidence_audit.py`：原文引句、页码、数值 token、PPT 可见数值与页级链接检查。
- `scripts/render_deck.py`：隔离 LibreOffice 用户配置，按任务文件名导出 PDF、逐页 PNG 和联系表。
- `scripts/package_audit.py`：从实际结果动态发现 PPTX/PDF/预览，检查合同字段、页数和 QA 状态。
- `tests/smoke_test.py`：可复跑的合成新建/换图/渲染/负向数值/自定义文件名/错误哈希与路径测试。
- `SCORE_ANALYSIS.md`：三次平台得分、版本对应、评分标准对照和本轮合并依据。
- `VALIDATION.md`：本轮真实端到端测试、负向测试及证据边界。
- `references/schemas.md`：规划、证据、编辑、版本、视觉检查和结果 JSON 格式。
- `references/quality_gates.md`：验收门槛、异常分类和公平对照要求。
- `examples/minimal_example.md`：明确标注的最小调用示例。

## 安装与依赖

Python 依赖见 `requirements.txt`。系统工具为 `pdftotext`、LibreOffice（`libreoffice` 或 `soffice`）和 `pdftoppm`。运行前先检查：

```bash
python -c "import pptx, PIL"
pdftotext -v
libreoffice --version
pdftoppm -v
```

平台安装位置为 `/skills/weekly-skill`。其他环境可将本目录整体复制到任意只读 Skill 目录，并把 `SKILL_DIR` 指向该目录。

## 最小调用

```text
加载 evidence-first-academic-slides。
读取 /input/case.json、/input/task.md 及全部实际输入。
按指定模板、受众、时长和页数生成或编辑学术演示稿。
工作文件写入 /app/work；最终可编辑文件、导出件、证据、预览和版本记录写入 /app/output。
```

具体命令序列和输入输出字段见 `SKILL.md` 与 `references/schemas.md`。不要在输入未齐时沿用示例中的标题、引文或科学 claim。

## 可复跑测试

测试只生成合成软件夹具，需要额外的 Matplotlib，不使用正式案例：

```bash
python -m pip install matplotlib
python tests/smoke_test.py --skill-dir .
```

脚本覆盖 4:3 模板、自定义 PPTX/PDF 文件名、PDF 图区裁剪、保留 shape ID 的换图、几何编辑、真实渲染、结构/证据/diff 审计和错误数值拦截，并增加错误视觉哈希、错误显式产物路径和空备注负例。它刻意让 `visual_qa` 保持待检查；调用者应查看输出中的全尺寸 PNG 后再将视觉状态改为通过。动态合同测试在视觉待检查时只允许 `VISUAL_QA` 一项失败，防止把文件发现或导出错误隐藏为视觉问题。

## 质量边界

`evidence_audit.py` 的通过表示引句与数值可在指定页找到，不证明解释正确；`deck_tool.py audit` 的通过表示结构检查未发现错误，不证明视觉质量；`render_deck.py` 只负责真实导出，不自动宣称完成视觉检查。最终状态必须由实际文件和逐页检查共同决定。

本作品不包含固定测试答案、预生成论文结果、账号凭证或二进制提交文件。
