# 合成接口示例（最小调用示例）

本目录全部内容均为**合成示例**，仅用于验证接口，不是正式案例、预制答案或分数。

- `case.json`：合成 case id `SYNTHETIC-EXAMPLE-0001`，声明结果契约及 `findings.csv`、PNG、PDF 三个交付物。
- `task.md`、`material/`：合成任务、材料及每组三个原始重复测量；催化剂量为空，正确交付写 `not reported`。
- `run_demo.sh`：端到端执行契约初始化、审计、统计、真实出图、CSV 生成和严格交付校验。
- `sample-output/`：标明为示例的 JSON、CSV 与图注，数值与合成数据一致。

运行：

```bash
SKILL_DIR=/skills/weekly-skill
bash "$SKILL_DIR/examples/run_demo.sh" /tmp/visualization-demo
```

运行时会生成真实 PDF/SVG/PNG、图注、统计、实际绘图数据和复现配置。这些二进制图件在运行时生成，不作为文本提交包中的预制结果。
