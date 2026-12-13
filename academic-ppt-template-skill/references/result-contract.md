# 最终结果合同

## 1. 原合同优先

`/input/case.json` 的 `output_contract` 是唯一字段权威。它可能是字段列表、JSON Schema 片段或自定义对象。`check_result.py` 能提取常见的 `properties`、`required`、`fields` 和字段名列表，但 Agent 仍须阅读原始合同，处理嵌套结构、枚举、值类型和特殊路径要求。

无论推荐结构如何，都必须包含原合同的全部必需字段及 `case_id`。不得用本说明中的通用字段替换原字段，也不得仅提交 PPTX 而遗漏结构化结果。

## 2. 推荐补充字段

在原合同允许额外字段时，加入：

```json
{
  "case_id": "actual-id",
  "status": "success",
  "artifacts": {
    "pptx": "/app/output/presentation.pptx",
    "pdf": "/app/output/rendered/presentation.pdf",
    "png_dir": "/app/output/rendered/slides",
    "evidence_map": "/app/output/build/evidence_map.json",
    "audit": "/app/output/build/audit.json",
    "render_report": "/app/output/rendered/render_report.json"
  },
  "sources": [],
  "uncertainties": [],
  "changes": [],
  "reproduction": {
    "build": "实际执行命令",
    "audit": "实际执行命令",
    "render": "实际执行命令"
  }
}
```

示例结构展示数据形状，不是固定科学内容，也不代替 case-specific 字段。

## 3. 状态与路径

- `success`：合同要求的可编辑文件和导出件已生成，所需检查完成；未解决项不妨碍合同完成。
- `partial`：仍有可复核产物，但材料、版式、字体或导出等限制使合同未完全满足。
- `failed`：无法形成要求的主要产物；仍保留输入清点、日志和失败原因。

具体枚举若由原合同规定，必须使用原枚举。路径字段不能指向计划生成但不存在的结果。不可用导出以 `null` 表示；如果原合同不允许 `null`，按合同采用明确失败结构而不是伪造路径。

## 4. 来源、不确定性和修改记录

来源应能关联到输入清单哈希；页级细节在 `evidence_map.json` 保存。不确定性写具体对象和影响，例如“源 PDF 第 8 页 Figure 4 仅 600 dpi 栅格，图例在 50% 缩放后可读性有限”，不写无行动的泛泛免责声明。

变化记录至少覆盖使用的模板/起始稿哈希、实际布局替换、原页保留/删除、字体变化、图像裁切/转换和渲染异常。不要记录未执行的修改。

## 5. 交付前校验

```bash
python "$SKILL_DIR/scripts/check_result.py" \
  --case /input/case.json --result /app/output/result.json \
  --output-dir /app/output --out /app/output/result_validation.json
```

再手动核对一个 PPTX 来源事实、一个核心结果页和最后一个结论页，防止“合同合法但内容错配”。声明 `success` 时，构建、审计、渲染报告必须存在且可解析，状态分别属于脚本接受的集合，并与当前 PPTX 的 SHA-256 一致；缺失、损坏或过期报告会导致校验失败。验证脚本不证明科研结论正确或版式美观。
