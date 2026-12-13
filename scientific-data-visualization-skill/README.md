# 科研数据可视化 Skill（challenge-9562cc8d）

Agentic Science Playground 题目「科研数据可视化 / Research Data Visualization」的参赛作品。

- 入口文件：[`SKILL.md`](SKILL.md)
- 方案说明：[`SUBMISSION.md`](SUBMISSION.md)
- 目录：
  - `scripts/` —— 契约（contract）、数据审计（data_audit）、可视化（vizlib）、成图质检（figure_qa）、增益/溯源测量（gain_check）
  - `tests/` —— 20 项确定性自测（含负例对照）
  - `templates/` —— 图件契约、变更日志、result 骨架模板
  - `examples/` —— 合成接口示例（非答案）

这是一条「原始数据 → 可投稿图件」的可复跑流水线：图表选择、视觉编码、标注图注、发表级导出、成图质检与增益/溯源测量，最终交付 `result.json`（含原始 `case_id` 与全部 `output_contract` 字段）。
