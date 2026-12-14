# 科研绘图 S06：规范导出与文件检查 Skill

本目录是 Agentic Science Playground `challenge-aa714625` 的独立作品。入口为 `SKILL.md`，统一执行脚本为根目录 `export_artwork.py`。它调用输入脚本的 `make_figure()`，按 JSON 技术要求导出 TIFF、PDF 或 EPS，并检查最终保存文件。

## 调用

```bash
python /skills/weekly-skill/export_artwork.py \
  <要求.json> <作图脚本.py> <输出目录>
```

运行后生成：

- 配置 `file_name` 指定的实际图文件；
- `preflight.json`：逐项 `required`、`measured`、`pass` 及汇总 `all_pass`；
- `preflight_preview.png`：从最终图文件真实渲染的检查预览；
- `result.json`：文件路径、产物清单和与预检一致的状态。

退出码 0 表示全部检查通过，1 表示已导出但预检未全部通过，2 表示导出或测量失败。任何情况下都应读取报告，而不是只看退出码。

## 文件分工

- `SKILL.md`：执行步骤、格式约束、成品检查和真实性要求。
- `export_artwork.py`：配置解析、导出、渲染、测量及报告写回。
- `references/configuration.md`：配置别名、默认值、导出规则和限制。
- `references/preflight.md`：报告结构及各指标的测量来源。
- `SUBMISSION.md`：任务范围、设计、真实验证结果和已知限制。
- `requirements.txt`：Python 依赖；系统还需 Ghostscript (`gs`) 与 Poppler (`pdffonts`)。

正式 Skill 包不包含 TIFF、PDF、EPS 或 PNG 测试产物。自备验证的范围与结果见 `SUBMISSION.md`。
