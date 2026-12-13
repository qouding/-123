# Series Figure Consistency Skill

用于系列科研图的素材复用、风格统一以及新增/替换图稿的规则继承。入口是 `SKILL.md`；运行智能体必须结合具体案例调用图像生成/编辑工具，实际产出图稿，而非只返回设计建议。

## 包结构

- `SKILL.md`：执行流程、科学内容保护规则、生图参考角色和完成判据。
- `references/contracts.md`：输入发现、中间生产计划、默认 `result.json` 和审计边界。
- `references/style-and-assets.md`：可复用素材映射、共享样式 token 和目视复核清单。
- `references/prompt-patterns.md`：已有图、新增、局部替换和失败修正的生图提示模式。
- `references/svg-manifest.md`：确定性科学层 manifest、素材实例化及 plan fragment 规范。
- `scripts/inventory_inputs.py`：盘点输入路径、哈希、常见图像尺寸、重复文件及原始输出合同。
- `scripts/compose_svg.py`：按核实清单生成可编辑 SVG 科学层和对应审计片段，内联指定素材。
- `scripts/audit_run.py`：交叉核对结果合同与实际文件，检查可见 SVG 科学结构、素材实例、实际样式及 PNG 来源哈希。
- `scripts/render_svg.py`：依次尝试 CairoSVG、rsvg-convert、Inkscape，生成尺寸一致且绑定最终 SVG SHA-256 的 PNG。
- `SUBMISSION.md`：任务选择、设计说明、已执行验证和限制。

## 调用方式

将本包挂载为 `/skills/weekly-skill`，让执行智能体完整读取 `SKILL.md`，再处理 `/input/case.json` 与任务书。盘点与审计脚本仅使用 Python 标准库；SVG 渲染脚本调用环境已有后端，不自动安装依赖。典型运行关系：

```text
/input/case.json + task.md + figures/assets/reference
                    │
                    ▼
             读取 SKILL.md
                    │
       科学清单 + production_plan.json
                    │
       asset_map.json + style_config.json
                    │
          图像生成/编辑 + SVG 修正
                    │
                    ▼
       /app/output + result.json + 审计/看图
```

不在正式案例中运行时，也可把本包内的审计器用于任何已规范化的交付目录：

```bash
python scripts/audit_run.py \
  --plan /path/to/production_plan.json \
  --output /path/to/output
```

退出码 `0` 表示结构审计未发现错误，`1` 表示存在错误或计划不可读；标准输出为 JSON 摘要。审计通过不等于科学内容或视觉身份已获证明，仍必须对照源图逐张查看。

输入盘点和同步渲染：

```bash
python scripts/inventory_inputs.py --input /input --output /app/work/input_inventory.json
python scripts/compose_svg.py --manifest FIGURE.manifest.json --output FIGURE.svg --plan-fragment FIGURE.plan.json
python scripts/render_svg.py --check
python scripts/render_svg.py --svg FIGURE.svg --png FIGURE.png --width 1200 --height 900
```

盘点器不解释科学含义。渲染器拒绝超过 1% 的宽高比改变，逐个尝试可用后端，并把最终 SVG 的 SHA-256 写入 PNG `Source-SVG-SHA256`；后续 SVG 修改必须重新渲染，审计才能确认预览未过期。

## 输入

支持案例中明确给出的：

- 一幅或多幅已有图稿，以及待增补或替换的图稿说明；
- 对象 ID、科学标签、节点/连线、数量和保留要求；
- 可用素材及其与对象、图稿的对应关系；
- 参考样式图或明确的色板、字体、线宽、图标、画布规则；
- 交付格式、文件路径和 `output_contract`。

`output_contract` 优先于文档中的默认文件名和默认 JSON 结构。输入没有给出科学事实时，Skill 不会自行创造实验结果、数据关系或结论。

## 输出

按案例合同生成实际文件。默认包括：

- 每幅处理后图稿的可编辑 SVG 和 PNG 预览（若合同要求）；
- `asset_map.json`：资产身份、来源哈希、对象及图稿对应关系、指定次数；
- `style_config.json`：共享色板、字体、描边、图标规则和必要的单图覆盖；
- `result.json`：原样 `case_id`、合同要求的全部字段及真实运行状态；支持字段类型、状态枚举、数组项结构以及图稿 ID/路径与实际文件的交叉审计。

## 新增或替换图稿的复用

1. 读取同一案例已验收的 `asset_map.json` 和 `style_config.json`。
2. 为新图建立独立科学内容清单，继承共享样式，不继承其他图的科学内容。
3. 对相同对象复用既有 `asset_id` 和资产文件；仅添加合同允许的新映射。
4. 将原图作为内容参考、既有资产作为对象参考、已验收图作为辅助风格参考，调用图像编辑工具。
5. 验收新增图及受影响的替换图，确认无关旧图和既有配置未发生变化。

## 适用边界与限制

- 主要面向流程图、机制图、结构示意图和对象型科研插图。数据图可以统一外观，但不得通过生成模型改变数据点、坐标、刻度或统计结果。
- 图像工具可能误写密集文字、数学符号或微小对象。高细节模式不能替代检查；必要时应矢量重建文字和结构。
- 自动审计验证的是文件与声明结构，不识别图像中的资产视觉身份，也不证明科学语义正确。
- 位图转可编辑 SVG 需要根据已核实的内容清单重建；单纯嵌入位图不满足可编辑要求。
- SVG 到 PNG 的同步渲染依赖运行环境提供的渲染器。没有渲染器时须采用合同允许的其他实际出图路径，并如实记录限制。
- 未提供或无法读取的必要素材不能被虚构替代；应按案例合同报告阻塞或部分完成状态。
