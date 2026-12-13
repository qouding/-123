# 科研数据可视化 Skill（challenge-9562cc8d）

Agentic Science Playground 题目「科研数据可视化 / Research Data Visualization」的参赛作品。

- 入口：[`SKILL.md`](SKILL.md)
- 方案说明：[`SUBMISSION.md`](SUBMISSION.md)
- 核心工具：`scripts/render_figure.py` 从 CSV/TSV/SQLite 真实生成直方图、散点、箱线、小提琴、分组均值图和相关热图。
- 每次出图同时交付 PDF/SVG/300-dpi PNG、图注、统计、实际绘图数据、复现配置、绘图入口和 QA 报告。
- `scripts/contract.py` 递归校验结果契约，并检查全部声明交付物。
- `tests/self_test.py` 提供确定性自测和负例对照；`examples/run_demo.sh` 可端到端运行合成接口示例。

本 Skill 不包含正式案例的预制结果；所有数值均应在运行时从实际输入计算。
