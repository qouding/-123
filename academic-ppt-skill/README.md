# Evidence-first Academic Slides Skill

一个面向科研汇报生成与局部编辑的可执行 Skill：以原始论文和数据为事实依据，以实际模板和起始演示稿为设计约束，交付可编辑 PPTX、逐页证据映射、真实 PDF/PNG 渲染、演讲备注和可回退版本记录。

## 适用与不适用

适用于从论文生成固定页数学术汇报、按模板重排页序、插入原论文图表、压缩/改写页面、替换有来源的图，以及需要逐页复核的多轮编辑。它不替代论文精读、文献综述、底层科研数据分析，也不会从位图曲线猜取数据。

## 文件

- `SKILL.md`：Agent 触发入口和完整运行流程。
- `scripts/pdf_index.py`：按 PDF 页建立可定位文本索引。
- `scripts/deck_tool.py`：模板检查、基于模板建稿、局部编辑、结构审计、逐页 diff。
- `scripts/evidence_audit.py`：原文引句、页码、数值 token 与页级链接检查。
- `scripts/render_deck.py`：隔离 LibreOffice 用户配置，导出 PDF、逐页 PNG 和联系表。
- `scripts/package_audit.py`：实际产物、合同字段、页数、预览和 QA 状态检查。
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

## 质量边界

`evidence_audit.py` 的通过表示引句与数值可在指定页找到，不证明解释正确；`deck_tool.py audit` 的通过表示结构检查未发现错误，不证明视觉质量；`render_deck.py` 只负责真实导出，不自动宣称完成视觉检查。最终状态必须由实际文件和逐页检查共同决定。

本作品不包含固定测试答案、预生成论文结果、账号凭证或二进制提交文件。
