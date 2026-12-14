# 合成回归自测记录

## 范围与当前结果

2026-12-14 UTC 在隔离临时目录运行当前 `tests/smoke_test.py`。实际 `/tmp/ppt-skill-final-v3/self_test_report.json` 记录 **`status=passed`、`check_count=38`、`passed_checks=38`、`error=null`**，起止时间为 `2026-12-14T03:14:40.469826+00:00` 至 `2026-12-14T03:14:55.623502+00:00`，Python 3.12.4。该实际报告及其生成的 PPTX/PDF/PNG 等文件未混入提交包。

38 项通过表示接口与预期正/负向门禁在该合成环境中执行成功，**不表示真实科研内容正确、相对基础 Agent 有定量提升或已获得任何官方分数**。论文式文本、数值、图、PPTX 和模板均由测试现场合成，名称含 `synthetic`，不来自组织方固定案例。完整逐项名称见 [`references/selftest-schema.md`](references/selftest-schema.md)。

本次覆盖：

- 模板示例排除、原位重排、不同母版 A→B 重建、逐对象源图片导出和错误模板/无 path 模板要求拒绝；
- 原生可编辑 table/chart、每个实际对象的 shape-id/type/review 对账及漏登记原生对象拒绝；
- 文本图冲突、最小字号溢出、图片拉伸、stale hash、非法 evidence 的显式失败；
- LibreOffice/Poppler 真实导出、失败时旧产物失效、源 PDF 引文/页码匹配和源区域裁切；
- early partial、success 防覆盖、缺失/损坏报告拒绝，以及点路径合同和对象数组 messages；
- **pending 视觉复核在 review validate 和最终 check_result 两层均被拒绝**。

复跑命令：

```bash
python -m pip install -r requirements.txt
PYTHONDONTWRITEBYTECODE=1 python tests/smoke_test.py --work-dir /tmp/academic-ppt-skill-test
```

复跑依赖本机实际的 LibreOffice、Poppler 和 Python 包。重新运行后须读取新报告，不能用本文计数替代执行。

## 真实正向成功另行验证

smoke 不自动看图；预期拒绝 pending 与最终正向成功发生在不同阶段。当前版本另行验证了受控恢复的原位 pipeline：early result 存在而 run state 缺失时可恢复，首轮机械流程以 evidence pass 和真实 PDF/PNG 输出停在 partial。主代理实际打开联系表和两张全分辨率 PNG，填写逐页具体观察和六项检查，无问题页明确使用 `release_recommendation="release"`。随后以相同绝对 deadline 运行 `--resume-after-review`，其 `/tmp/ppt-v3-inplace/output/result_validation.json` 为 **valid、0 errors、0 warnings**，合成 result 才保留 success。

跨模板迁移页和原生图表页也已实际渲染查看。工具本身不会检查像素或建立语义蕴涵；运行者必须对当前 PPTX 重新执行相同事实核验，不能复制这些旧临时目录中的复核记录。smoke 中的负向条目反映各检查当时的返回码，之后真实成功重写同路径报告时需按时间顺序理解。

## 未覆盖事项

- 组织方三个固定案例的科学正确性、实际使用增益和最终评分；
- PowerPoint 与 LibreOffice 对动画、SmartArt/OLE、专有公式及商业字体的完全一致；
- 任意自定义 JSON Schema 方言、极端复杂母版和全部科学数据格式；
- 真实论文理解、扫描件语义阅读、裁切合理性和任意模板的视觉质量。

真实案例上未完成上述核验时，保持 `partial` 并记录具体限制。完整成功门槛见 [`references/result-json.md`](references/result-json.md)，预算见 [`references/artifact-budget.md`](references/artifact-budget.md)。
