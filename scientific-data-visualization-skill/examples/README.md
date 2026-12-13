# 合成接口示例（最小调用示例）

本目录是交付要求中的「最小调用示例」。**全部内容均为合成示例，仅示范接口，不是任何正式案例、不是预制答案、不是分数。**

- `case.json` —— 合成 case（case id `SYNTHETIC-EXAMPLE-0001`），其 `output_contract` 声明了 `summary / key_findings / evidence_map / limitations / confidence` 五个字段。
- `task.md` —— 合成任务文本。
- `material/synthetic-material.md` —— 合成材料（两行数据，故意缺失 catalyst loading）。
- `material/synthetic-data.csv` —— 与材料一致的合成数据表。

## 示意输出（SAMPLE OUTPUT）

`sample-output/` 存放三份**示意输出**，均标明为示例，用于展示接口产物长什么样：

- `result.example.json` —— 按 `output_contract` 填好的 `result.json` 示意；
- `caption.example.txt` —— 独立可读图注的示意；
- `stats.example.json` —— `stats_helper.py` 输出的示意。

在真实案例上，运行 `SKILL.md` §7 的命令、把路径换成 `/input/case.json` 与 `/input/task.md`，即可复现同样的产物结构。合成材料的 catalyst loading 缺失，正确交付应写 "not reported"，而不是估计一个数。
