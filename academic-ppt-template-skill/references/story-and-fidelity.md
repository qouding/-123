# 研究主线、结构化讲稿与 PDF 保真诊断

本文件对应 `story_model.py`、`verify_story.py` 和 `render_fidelity.py`。主线检查回答“角色、依赖、引用与讲稿是否闭合”；PDF 诊断回答“当前导出中哪些对象需要进一步看图”。二者均不证明科学蕴含、视觉美观或正式案例正确性。

## 1. 页 ID、视觉 ID 与研究角色

每页使用稳定、唯一的 `id`。需要被讲稿指向的 `figures[]`、`tables[]`、`charts[]` 分别设置页内唯一 `id`；源/目标 PPTX 的运行时 `shape_id` 仍由构建器另行记录，不能代替这些规格 ID。

真实学术案例的顶层 `story` 必须覆盖 `question`、`method`、`result`、`limitation`、`conclusion`。角色可以共享页面，但角色声明的每个 `claim_id` 必须能在该角色的某个页面证据中找到。结论须声明其依赖角色及所使用的关键结果；`uses_results` 和 `key_results` 中的结果引用必须属于 `result` 角色且有来源。

```json
{
  "story": {
    "research_question": "当前案例实际研究问题",
    "audience": "实际受众",
    "required_roles": ["question", "method", "result", "limitation", "conclusion"],
    "speaker_beats_required": true,
    "coverage": [
      {"role": "question", "slide_ids": ["question"], "claim_ids": ["Q1"]},
      {"role": "method", "slide_ids": ["method"], "claim_ids": ["M1"]},
      {"role": "result", "slide_ids": ["results"], "claim_ids": ["R1", "R2"]},
      {"role": "limitation", "slide_ids": ["limitations"], "claim_ids": ["L1"]},
      {
        "role": "conclusion",
        "slide_ids": ["conclusion"],
        "claim_ids": ["C1"],
        "depends_on_roles": ["question", "result", "limitation"],
        "uses_results": [{"slide_id": "results", "claim_id": "R2"}]
      }
    ],
    "key_results": [{"slide_id": "results", "claim_id": "R2"}]
  }
}
```

以上只展示字段形状。真实角色分配应由当前材料决定，不能为满足结构而编造限制、结果或结论。

案例说明本身表明任务不是研究论文叙事时（例如纯模板适配），可声明 `"case_kind": "non_research"`，并在 `"justification": {"quote": "..."}` 中原样引用 `case.json` 里证明这一点的句子。验证器要求引文出现在当前案例描述中；仍声明的角色照常完整核验，未分配的研究角色记入 `non_research_story_scope` warning。研究论文案例不得借此省略结果或限制。`spec.story` 与构建后 `evidence_map.story` 必须完全一致。

`synthetic_only: true` 的简化例外只在**实际 case 元数据**同时含 `synthetic_only: true` 和非空 `synthetic_label` 时适用；规格中自行添加 synthetic 字样不能豁免真实案例。即使合成案例提供完整主线，验证器仍会实际检查其依赖与讲稿。

## 2. `notes_beats`：把讲稿、时间和证据绑定到当前页

页面可同时保留普通 `notes` 与结构化 `notes_beats`。每个 beat 包含：

```json
{
  "beat_id": "results-endpoint",
  "text": "先解释 R1 的条件，再比较 R2 的端点差；不扩大到材料未支持的总体。",
  "duration_sec": 25,
  "claim_ids": ["R1", "R2"],
  "visual_ids": ["endpoint-chart"],
  "transition_to": "limitations"
}
```

- `beat_id` 在整册唯一，`text` 非空，`duration_sec` 为有限正数。
- 一页所有 beat 的时长之和必须等于该页 `duration_sec`；这不是实测朗读时间。
- `claim_ids` 只能引用本页证据；`visual_ids` 只能引用本页实际插入且有当前 `shape_id` 的图、表或图表。跨页引用会失败。
- `transition_to` 可选，目标必须是实际页面 ID。过渡语不能替代下一页的科学证据。
- 证据可以经 bullets、含 `claim_ids` 的结构化 takeaway 或 speaker beats 引用；普通字符串 takeaway 不被误当作带来源主张。所有本页 evidence 仍须至少被其中一种内容引用。

构建器把 beats 编译为带 `[beat_id | start–end s planned]` 标记的实际 PPTX 备注。`verify_story.py` 重新打开成品，核对 beat 文本、时长、页面归属和实际备注哈希；仅检查规格文本而没有进入 PPTX 不算完成。

独立命令：

```bash
python "$SKILL_DIR/scripts/verify_story.py" \
  --spec /app/work/deck_spec.json \
  --evidence /app/output/build/evidence_map.json \
  --pptx /app/output/presentation.pptx \
  --case /input/case.json \
  --out /app/output/build/story_validation.json
```

成功要求 `status="pass"` 且 `success_gate.accepted=true`，并绑定当前 spec、case、evidence 和 PPTX 哈希。该报告不判断引文是否蕴含主张；后者仍由 `verify_evidence.py` 的来源检查与 Agent 原文复核负责。

## 3. 当前 PDF 的文本覆盖与边界

`render_fidelity.py` 必须在 `render_deck.py` 之后运行：

```bash
python "$SKILL_DIR/scripts/render_fidelity.py" \
  --pptx /app/output/presentation.pptx \
  --render-report /app/output/rendered/render_report.json \
  --out /app/output/rendered/render_fidelity.json
```

工具固定当前 PPTX/PDF 哈希，并使用：

- `pdftotext -layout`：逐页提取正文、组合内文本及表格单元格；规范化后比较 PPTX 段落与对应 PDF 页文本；
- `pdftotext -bbox-layout`：记录实际单词框，超过页面边界 0.5 pt 以上形成诊断；
- `pdftohtml -xml -i -zoom 1.0 -stdout`：读取实际渲染文本字号。默认 1.5 倍缩放不能直接标为 pt，因此本实现固定 1.0，结果以 PDF points 记录；
- `fc-match` 与 `pdffonts`：分别记录请求/主题字体的实际解析结果和 PDF 内实际 base fonts。

`text_coverage.status="available"` 是最终成功的必要条件。未连续提取、短文本多次出现或重复文本只表示需要检查，**不自动等于裁切**；阅读顺序、表格/图表交错和矢量化都会造成误报。原生 chart XML 数值由证据验证器另行核对，图表标签的字形与可读性仍须看实际 PNG。

## 4. 原生字号、有效 DPI 与字体替换

`audit_deck.py` 另检查原生表格/图表字号，默认诊断线为 12 pt，可用 `--minimum-native-pt` 调整。它是可读性诊断，不是跨模板统一的科学标准；页脚和图注不与正文强制同一字号。

图片清晰度使用**裁切后源像素数 ÷ 实际显示英寸**计算有效 DPI，默认低于 120 时给出 `low_effective_dpi` warning，可用 `--minimum-effective-dpi` 调整。小尺寸高 DPI logo 不应再仅因绝对像素小于固定阈值被拒绝；裁切、旋转、效果和组合变换仍需真实看图。

请求字体经 fontconfig 替换，或 PDF 实际字体与请求不一致时，产生 `font_substitution` warning。最终接受前必须检查对应 PNG 的缺字、CJK/希腊字母/数学符号、换行和溢出；记录“已接受当前环境替换”不等于宣称其他机器具有相同字体。

渲染文字的颜色取自 `pdftohtml`，并与该文本框在当前页 PNG 内的主色比较；两者最大通道差不超过 24 时产生 `render_text_color_matches_background` warning。它针对“文字可提取、在边界内、却与背景同色而不可见”的情况，例如深色封面上继承母版深色样式的标题。比较只采样文本框自身区域，因此深色表头上的白字不会被误报；渐变、衬底图片和抗锯齿字形仍需直接看图。

`render_fidelity.json` 的 warning 会合并进 `render_report.json`，并由 `render.render_fidelity.sha256` 绑定报告版本。`status="review"` 可以在诊断命令中正常返回，但只有实际看图后的 warning dispositions 全部通过，最终合同才能成功。

## 5. 与其他门禁的先后关系

推荐顺序为：构建/迁移 → 独立目标模板与运行要求审计 → 来源和原生数据核对 → 主线/实际讲稿核对 → 真实 PDF/PNG → PDF 保真诊断 → Agent 逐页看图及 warning dispositions → 最终合同校验。

任一报告陈旧、哈希不匹配或必要诊断不可用都应保持 `partial`。文本匹配不证明科学正确，结构完整不证明视觉可读，缓存命中也不证明 Agent 已经看图。
