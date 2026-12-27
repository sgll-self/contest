# 好任务

本作品解决已有 Matplotlib 科研图在交付 TIFF、PDF 或 EPS 时的物理尺寸、原生/有效分辨率、颜色模式、字体、透明度、线宽、压缩、图文碰撞与裁切不合规问题。输入是官方 12 字段技术要求 JSON 与提供 `make_figure()` 的作图脚本；输出为指定文件名的真实图文件及官方结构的 `preflight.json`。它不重设计科研内容，也不把修改 DPI 标签或渲染器插值放大冒充为恢复原生图像细节。

# 好作品

根目录 `export_artwork.py` 是评测器可直接执行的固定入口，调用形式为 `python export_artwork.py <要求.json> <作图脚本.py> <输出目录>`，单例限时 120 秒。`width_mm` 被显式采用；未指定固定高度时按原图纵横比推导并受 `max_height_mm` 约束。TIFF 先按目标 DPI 原生栅格化，再转换 RGB/CMYK/Grayscale 和压缩；预览与交付色彩模式分开处理，避免 CMYK 直接写 PNG 的失败。

PDF/EPS 保留矢量内容。`fonts: embed` 检查实际嵌入的非 Type 3 字体和可提取文字；`fonts: outline` 按 Matplotlib 原始行布局、数学模式和旋转逐行转曲。禁止透明度时拼合颜色及支持的 RGBA/颜色映射图像，并关闭矢量艺术家的栅格化以避免抗锯齿软蒙版。最小线宽显式覆盖刻度、数据线、Collection 与 Patch，再从实际 PDF drawing 或 EPS `setlinewidth` 读取。

PDF 位图 DPI 由输出像素数和页面放置尺寸计算，原生源图像 DPI 另行报告，渲染器重采样不计作恢复细节。Figure 级页脚/标题与轴装饰文字实际相交时进行有界布局调整；无法解决时 `figure_text_clearance` 失败。官方必填键使用规定的数值、枚举和上限表达，`all_pass` 由全部真实检查计算。

# 好效果

基础套件通过根目录实际完成 TIFF、嵌入字体 PDF/EPS、转曲 PDF/EPS 五种导出并重新读取，全部检查通过。文件大小分别为 71,310、12,101、32,880、22,103、71,989 字节，宽度均为 89 mm，TIFF 为 300 DPI；转曲与嵌入 PDF 的真实预览平均归一化像素绝对差为 0.02171。

新增八案例压力矩阵覆盖 600 DPI 无压缩 CMYK TIFF、1200 DPI LZW 灰度 TIFF、RGBA 位图、栅格化 Collection、允许透明度的 PDF、嵌入/转曲 EPS、多行数学文本、Figure 页脚和 35 mm 极矮页面。前七类正例全部通过，PDF 内嵌位图实测有效 DPI 约 301、最小线宽 0.5 pt、禁止透明度案例无软蒙版；复杂图转曲/嵌入预览像素差为 0.03029。35 mm 案例中页脚与 x 轴标签仍有实际重叠，被 `figure_text_clearance` 明确判为失败，没有计为成功。

缺少 `make_figure()` 的负例返回退出码 2。16×16 原生位图案例中，渲染后 PDF 有效 DPI 约 301，但原生有效 DPI 仅约 7.74，`native_image_dpi` 与 `all_pass` 按预期失败，防止把插值放大写成高分辨率细节。本机没有可用 EPS 渲染器，因此未声称完成 EPS 视觉渲染或外部软件兼容验证；边界像素检查仍只是裁切诊断。这些结果均来自合成样例，不是官方分数。
