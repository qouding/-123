# 科研数据可视化 Skill（challenge-9562cc8d）

Agentic Science Playground 题目「科研数据可视化 / Research Data Visualization」的参赛作品。

- 入口：[`SKILL.md`](SKILL.md)
- 方案说明：[`SUBMISSION.md`](SUBMISSION.md)
- 核心工具：`scripts/run_case.py` 按计划统一执行审计、图件、统计表和只读 SQLite 查询；`scripts/render_figure.py` 支持直方图、散点、箱线、小提琴、分组均值图和相关热图。
- 每次出图同时交付 PDF/SVG/300-dpi PNG、图注、统计、实际绘图数据、复现配置、绘图入口和 QA 报告。
- `scripts/verify_case.py` 从原始输入独立复算绘图行、统计和相关系数；`scripts/contract.py` 递归校验结果契约及全部声明交付物。
- `tests/self_test.py` 提供确定性自测和负例对照；`examples/run_demo.sh` 可端到端运行合成接口示例。

本 Skill 不包含正式案例的预制结果；所有数值均应在运行时从实际输入计算。
