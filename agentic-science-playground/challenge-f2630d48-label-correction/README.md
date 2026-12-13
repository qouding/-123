# 科研绘图 G04：文字修正与中英双语排版 Skill

本目录是 Agentic Science Playground `challenge-f2630d48` 的独立作品。入口为 `SKILL.md`，用于指导 AI 在保留科学图形及指示关系的前提下，按给定准确文本修正标签并完成中文、英文或中英双语排版。正式平台测试所需的图片、标签核对和 `result.json` 由执行者按案例现场生成，本目录不预放测试结果图片。

## 文件分工

| 文件 | 用途 |
|---|---|
| `SKILL.md` | 完整执行流程、语言约束、路径选择、返修与最终验收 |
| `SUBMISSION.md` | 好任务、好作品、好效果及实测限制 |
| `references/prompt-template.md` | 位图参考图编辑和定向修复提示词 |
| `references/raster-editing.md` | 纯色矩形标签区域的确定位图编辑方法 |
| `references/vector-editing.md` | 唯一 ID SVG 文字节点替换方法 |
| `references/quality-gate.md` | 文字、语言、排版、图形和产物质量门 |
| `references/label-audit.md` | 标签计划与观察结果记录格式 |
| `references/result-contract.md` | `result.json` 契约校验方法和适用边界 |
| `scripts/raster_label_edit.py` | Pillow 位图标签编辑、真实字体度量、溢出拒绝和区域外像素保护 |
| `scripts/svg_replace_text.py` | 标准库 SVG 精确文本节点替换 |
| `scripts/audit_labels.py` | 标准库逐码点标签审计、图像格式和画布尺寸检查 |
| `scripts/validate_result.py` | 标准库 JSON-Schema 常用子集及声明文件检查 |

## 调用顺序

1. 读取 `/input/case.json` 和任务书，复制权威目标文字并建立标签计划，读取案例 `output_contract`。
2. 重新打开原图，判断标签背景与源格式。纯色矩形标签优先使用确定位图脚本；可编辑 SVG 使用矢量脚本；复杂背景采用原图参考的生图局部编辑。
3. 实际生成所需语言版本的图片，不额外生成未要求的版本。
4. 重新打开成品，逐字核对并检查字形、换行、遮挡、画布尺寸、非目标文字与图形关系。
5. 生成标签审计，最后写入含准确 `case_id` 的 `/app/output/result.json`，再执行契约和文件路径检查。

## 依赖与限制

`svg_replace_text.py`、`audit_labels.py` 和 `validate_result.py` 仅依赖 Python 标准库。`raster_label_edit.py` 需要 Pillow 和包含目标字形的字体文件，输出 PNG；复杂背景不得用纯色填充强行覆盖。SVG 栅格化需要运行环境中的可靠渲染器，渲染后仍须目检。生图编辑使用平台提供的图像工具，最终高精度编辑需要参考原图。

本 Skill 不自行决定术语翻译，不删除科学限定语，不修复未授权文字，也不保证任意复杂位图都能无损修改。实测结果和失败样例见 `SUBMISSION.md`。
