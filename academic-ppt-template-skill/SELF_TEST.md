# 合成回归、多页迁移与真实看图记录

本文件只记录本地合成接口的实际执行结果。它们不构成组织方案例、真实科研结论、基础 Agent 对照或正式评分。测试生成的 PPTX/PDF/PNG、运行报告和 attestation 均不放入 Skill 文本包。

## 1. 基础套件：42/42 通过

最终执行 `tests/smoke_test.py` 的实际报告为 `status=passed`、`check_count=42`、`passed_checks=42`、`error=null`，起止时间为 `2026-12-20T09:00:00.374211+00:00` 至 `2026-12-20T09:00:34.698106+00:00`，Python 3.12.4。

覆盖输入/模板清点、真实目标继承、起始稿重排、A→B 重建、证据与引文、原生图表逐点/表格逐行核对、计算值推导、PDF/PNG、partial-first、合同类型、故障恢复和最终成功门禁。返回非零的负向检查表示系统正确拒绝违规结果，不等于一次成功交付。逐项名称见 [`references/selftest-schema.md`](references/selftest-schema.md)。

```bash
python -m pip install -r requirements.txt
PYTHONDONTWRITEBYTECODE=1 python -B tests/smoke_test.py \
  --work-dir /tmp/academic-ppt-skill-smoke
```

`reportlab` 仅用于测试现场生成合成源 PDF。复跑后必须读取新报告，不得沿用本文计数代替执行。

## 2. 主线、PDF 保真与恢复套件：48/48 通过

`tests/story_render_recovery_test.py` 的最终报告为 `status=passed_mechanical_and_negative_diagnostics_pending_agent_visual_review`、`check_count=48`、`passed_checks=48`、`error=null`，起止时间为 `2026-12-20T08:58:08.993201+00:00` 至 `2026-12-20T08:59:41.785723+00:00`。报告中的 `output_dir` 和 `pipeline_work_dir` 指向该次独立机械输出，避免覆盖此前已经终审的成功结果。

主案例为 5 页、70 秒、10 个 speaker beats 的合成学术型接口，含原生图表和表格。检查覆盖：

- 五种研究角色、结论到关键结果的依赖、页内 claim/visual 引用、beat 时长与实际 PPTX 备注；
- 缺限制角色、结论依赖丢失、跨页视觉引用、beat 时长不一致及真实案例缺 story 的拒绝；
- 当前 PDF 的正文/表格文本覆盖、越界词框、`zoom=1.0` 的 PDF-point 字号、请求/解析字体和实际 PDF base fonts；
- 原生表格/图表小字号诊断、按裁切像素和显示英寸计算的有效 DPI，以及小尺寸高 DPI logo 不被固定像素阈值误拒；
- 渲染器故障的诚实 partial、旧 PDF 失效、只复用 editable build 后重跑独立审计/主线/渲染/保真、输入变化后的清单刷新；
- 不存在字体的实际 fontconfig/PDF fallback、旧 PDF 缺新正文时的 `render_text_not_found` disposition 通道；
- 渲染文字颜色与所在位置背景几乎相同时的 `render_text_color_matches_background` 提示，以及正常深色表头白字不被误报；
- 封面显式 `title_color` 写入重开后的 PPTX、`height_in` 压缩单行原生表格；
- 表格直接值与实际单元格或自身引文不符时给出精确错误码，不再退化为 `internal_verification_error`；
- 非研究型案例凭 `case.json` 原文引用通过主线检查、无引用被拒绝、研究型案例仍完整核验；看图提示标记含视觉对象的页，分组 disposition 覆盖同码 warning 且未复核页仍不通过；
- 操作性初始化/故障消息与科学限制的分离清理，以及控制器不虚构 `request_count`。

故障只注入运行目录中的脚本副本，包内文件未被修改。自动测试结束时视觉清单仍刻意保持 pending；脚本没有、也不能代替 Agent 看图。

```bash
PYTHONDONTWRITEBYTECODE=1 python -B tests/story_render_recovery_test.py \
  --work-dir /tmp/academic-ppt-story-render-test
```

## 3. 8 页跨模板科研式压力案例

`tests/realistic_case_test.py` 生成明确标注 synthetic 的 8 页源 PPTX A、不同母版/布局名的目标模板 B、8 页可抽取文本的源 PDF、两张位图、原生折线图和原生表格。最终规格含五类研究角色、16 个 speaker beats、3 个图表数据点、3 个表格数据行和固定 320 秒总时长；第三条限制及全部关键结果均绑定实际来源，不依赖隐含视觉推断。

`prepare` 会渲染源 A、验证 PDF 分页引文，并在源对象 `source_review.status=pending` 时停止。Agent 实际打开全部源 PNG，检查文本、原生图表/表格和两张位图的处置后才登记 reviewed；源页修改后重新打开受影响页面。逐页观察、源 PNG 哈希和已审规格哈希另存于验证目录，未作为脚本自动批准。

最新当前代码的独立 output/work 复跑结果：

| 项目 | 实测结果 |
|---|---|
| 首次完整机械流程 | 22.173 s（控制器 stdout 的 `elapsed_seconds`） |
| 同指纹完整机械复用 | 2.497 s |
| 完整复用跳过阶段 | inventory、build、audit、evidence_verification、story_validation、render、render_fidelity |
| 页面数量 | PPTX 8、PDF 8、PNG 8 |
| 缓存身份 | case/spec/requirements/全部输入/全部运行脚本及当前产物与报告哈希一致 |
| 遥测边界 | `request_count=null`；baseline Agent 对照未执行 |

上述耗时测于新增可选 `title_color`/`height_in` 字段之前；该案例未使用这两个字段，构建路径不受影响，但未在新增字段后重新计时。耗时只包含本机机械命令，不包含论文阅读、规格撰写、Agent 视觉复核或模型请求。不能用两次耗时推导通用加速比例、正式 900 秒预算内的必然完成或相对基础 Agent 的增益。

```bash
PYTHONDONTWRITEBYTECODE=1 python -B tests/realistic_case_test.py prepare \
  --work-dir /tmp/academic-ppt-skill-realistic
# Agent 实际查看新源 PNG，逐对象填写 source_review 后才执行：
PYTHONDONTWRITEBYTECODE=1 python -B tests/realistic_case_test.py run \
  --work-dir /tmp/academic-ppt-skill-realistic
```

## 4. 真实 Agent 复核与最终合同正向回路

8 页成品的每张当前 PNG 均由 Agent 实际打开检查，重点精读流程图、原生图表、原生表格、散点图、计算和限制页。观察确认正文未裁切、源位图保留完整标注、B 模板样式实际应用、图表/表格文本可读。第 4、5 页 PDF 未连续提取的正文经逐字看图确认属于阅读顺序诊断；Calibri 在当前环境解析为 Carlito，未见缺字或替换导致的溢出。所有当前 warning 都有具体 disposition，没有以缓存命中代替视觉复核。

独立 output/work 重建后，8 张新 PNG 与已实际查看的 PNG 逐张 SHA-256 完全一致，复核清单才重绑定相同观察到新 PPTX/PDF；该关系及上一份已审清单哈希写入 `same_pixel_observation_reuse`。任何像素不同都会拒绝复用。最终 `review_validation.status=pass`、`reviewed_png_count=8`、`expected_png_count=8`，`result_validation.status=valid`、`errors=[]`、`warnings=[]`，`result.json` 才保留 success。

5 页恢复案例采用相同的实际看图和同像素绑定规则，最终 5/5 页 review pass，`result_validation.status=valid`、`errors=[]`、`warnings=[]`。两个最终结果的当前 `uncertainties` 均为 `[]`：初始化占位和已经恢复的注入故障被清除，故障历史仍留在 `changes`。另用字符串和对象两种合同消息形状验证科学限制不会被该清理逻辑删除。

这些正向结果只说明合成接口的机械门禁与当次真实复核闭合，不是官方 outcome。复跑时必须重新填写当前版本的观察和合同字段，不能复制旧 attestation、绝对路径或时间戳；新版本使用独立 output/work 目录，保持同一绝对 deadline，并在看图后追加 `--resume-after-review`。

## 5. 未覆盖范围与能力边界

尚未验证组织方固定案例的科学正确性、使用增益或正式得分，也没有当前 Harness 的 baseline-Agent 对照。真实论文的复杂语义、中文与扫描源的完整流程、任意商业字体/母版和全部科学数据格式未由这些合成测试证明。

跨模板实现是在 B 的真实母版/布局上按规格重建，不是完整的源对象迁移器。SmartArt、OLE、组合对象变换、专有公式、动画、嵌入应用状态及复杂对象等价仍需显式解决；源图片的 crop、effects、rotation、遮罩和组合关系不因导出原始 blob 而自动继承。无法形成所需可编辑等价物时必须保持 `partial`，并指出源页 shape id 和缺失能力。

自动边界/容量估计、文本覆盖、原生字号和有效 DPI 都是诊断，不替代逐页看图；文本匹配不证明科学蕴含，主线结构不证明科学正确，哈希一致也不证明 Agent 已经阅图。材料、软件、来源或复核不完整时，保留真实产物和 `partial`，不写成功。完整门槛见 [`references/result-json.md`](references/result-json.md)，复用和恢复见 [`references/render-and-recovery.md`](references/render-and-recovery.md)。
