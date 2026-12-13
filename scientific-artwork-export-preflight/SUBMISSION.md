# 好任务

本 Skill 面向已有 Matplotlib 作图脚本的规范交付：输入技术要求 JSON 与返回 `Figure` 的 `make_figure()`，按指定文件名和物理页面导出 TIFF、PDF 或 EPS，并对真实生成文件执行技术预检和渲染核对。适用对象包括需要期刊单栏/双栏尺寸、特定位图分辨率、RGB/CMYK/灰度色彩、TIFF 压缩、字体嵌入、透明背景、矢量保留及最小线宽的科研图稿。期望产出为规范图稿、逐项包含 `required`、`measured`、`pass` 的 `preflight.json`，以及与之状态一致的 `result.json`。

该任务直接处理作图软件预览与交付文件之间的差异。仅以源图尺寸或保存参数判断合规，会遗漏像素取整、字体替换、整页栅格化、EPS 页面边界偏移及实际文件无法渲染等问题，因此需要同时执行文件解析和输出渲染。

本 Skill 不承担科学数据分析、科研内容重设计、OCR、ICC 打样、出血生成、叠印审查或期刊系统适配；不声称未经实际运行的 Adobe、出版系统或其他外部软件兼容性。透明背景 EPS、不可获得且不允许替代的字体、无法满足的文件大小上限、原生位图采样不足和未解决的严重文字重叠应明确失败，不以修改报告代替修复。

# 好作品

根目录 `SKILL.md` 给出执行契约和强制检查规则，`export_artwork.py` 是唯一运行时入口，统一调用方式为：

```bash
python export_artwork.py <要求.json> <作图脚本.py> <输出目录>
```

`README.md` 说明配置示例、字段别名、依赖、测量来源与适用边界；`requirements.txt` 列出 Python 依赖。`tests/self_test.py` 与三个 `make_figure_*.py` 样例构成可复用的正反对照测试，生成文件应放在 Skill 包之外。

实现先解析平面或嵌套 JSON，校验格式与扩展名的一致性，再导入指定脚本并调用 `make_figure()`。尺寸调整后禁止 `bbox_inches="tight"`：TIFF 在目标 DPI 画布生成真实像素矩阵并写入颜色、压缩和分辨率标签；PDF/EPS 由 Matplotlib 矢量后端输出。页面缩小时按比例调整相对字号，显式字号及最小字号优先；边缘对象依据显示包围盒修复，主要标题、轴标签和注释执行重叠检测。

字体不可用时记录真实替代，并按是否允许替代判定合规。需要嵌入字体时使用 Type 42。普通矢量 artist 的透明度在导出前按底色合成，避免 Ghostscript 因透明度压平把整页转换为位图；CMYK/灰度矢量转换后重新检查路径、文字、字体和边界。EPS 色彩转换恢复原始 DSC 页面边界。原生图像 DPI 按数组采样数与最终显示尺寸计算，不把插值称为细节恢复。

预检读取 TIFF 标签和像素、PDF 页面对象及内容流、EPS DSC 与 PostScript 操作符，并解码 TIFF 或用 Ghostscript 渲染 PDF/EPS。最终输出与导出前画布在共同比较分辨率下比较；像素尺寸、DPI、色彩、压缩、矢量、字体、线宽、透明度、页面边界、文字重叠和文件大小均保留独立实测及方法说明。任一项失败均使 `all_pass=false`，异常情况下仍输出失败报告。

# 好效果

在 Python 3.12.4、Matplotlib 3.10.9、NumPy 2.3.2、Pillow 12.2.0、pypdf 6.10.2、Ghostscript 10.02.1 环境中，通过以下命令完成最终自测：

```bash
python tests/self_test.py <独立验证目录>
```

九个正面案例均生成实际文件、`preflight.json` 和 `result.json`，且全部检查通过：RGB/LZW TIFF、CMYK/Deflate TIFF、透明 RGBA/LZW TIFF、灰度/JPEG TIFF、嵌入字体 RGB PDF、透明背景 PDF、CMYK/透明度压平 PDF、嵌入字体 RGB EPS、CMYK EPS。案例同时覆盖平面与嵌套配置、毫米与英寸尺寸、150–400 DPI TIFF、线宽与文件大小限制。CMYK PDF 的最终预检仍能读取矢量路径、文字对象和嵌入字体；CMYK EPS 的实际高分辨率页面边界与要求一致。

五个负面对照均按预期失败：透明背景 EPS 仅失败于 `transparency`；64×64 原生位图在高 DPI 要求下失败于 `dpi` 和 `min_source_image_dpi`；不可能的字节上限失败于 `max_file_size_bytes`；不存在且不允许替代的字体失败于 `font_family`；人为构造的 Figure/轴标题冲突失败于 `major_text_overlap`。另对 80×55 mm、400 DPI CMYK TIFF 的渲染预览进行了人工检查，确认修复后的标题、标签与注释无明显重叠或裁切。

自测由 `tests/self_test.py` 的记录验证，未执行平台隐藏案例、期刊投稿系统或专有软件兼容性测试，也未获得或声称任何平台基准分数。复杂图像透明度、极端字体/页面约束及输入本身存在的严重版面冲突仍可能失败，并按设计保留为预检失败。
