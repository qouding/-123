# 变更日志（change_log.csv）规范

每条被改动/删除/合并/换算的记录都要有一行，保证逐条可溯源、可逆。列固定如下（顺序可变，列名不变）：

| 列 | 类型 | 说明 |
|-|-|-|
| `record_id` | string | 记录标识（行号/主键组合），定位原记录 |
| `field` | string | 受影响字段名 |
| `rule_id` | string | 对应规则表 rule_id |
| `action` | string | 动作枚举（同 rules.json） |
| `original` | string | 原始值（`repr` 字符串，防精度丢失） |
| `result` | string | 结果值（`repr` 字符串） |
| `evidence` | string | 依据定位（字典条目/工单步骤） |
| `reason` | string | 为何这样处理 |
| `timestamp` | string | ISO-8601 UTC 时间 |

## 示例（CSV）

```csv
record_id,field,rule_id,action,original,result,evidence,reason,timestamp
12,ALT,R003,convert_unit,'42.0 mg/L','42000.0 μg/mL','字典:单位统一μg/mL','按字典统一单位',2026-12-13T02:00:00+00:00
7,ALT,R001,classify_missing,'ND',None,'字典:ND=未检测','未检测不填补，标记not_detected',2026-12-13T02:00:01+00:00
```

## 硬性要求

- `original`/`result` 用 `repr()` 保存，日期/精度/单位不丢。
- 同一 `rule_id` 的行数 = rules.json 里的 `n_affected`。
- 删除/合并的记录必须能通过 `record_id` 在原始快照 `/app/work/raw/` 里找回。
- 幂等性：重跑不重复追加（按 `rule_id + record_id` 去重或重写日志）。
