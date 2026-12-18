# 好任务

本作品解决已有 Matplotlib 科研图在交付 TIFF、PDF 或 EPS 时出现的物理尺寸、分辨率、颜色模式、字体、线宽、压缩和边缘裁切不合规问题。输入是组织方给出的技术要求 JSON 与提供 `make_figure()` 的作图脚本；输出是按指定文件名生成的真实图文件和可复核的预检报告。它不重设计科研图、不补造数据，也不把修改 DPI 标签或插值放大当作原生高分辨率输出。

# 好作品

固定入口为 `python scripts/export_artwork.py <要求.json> <作图脚本.py> <输出目录>`。脚本动态执行 `make_figure()`，按要求设置画布和最小线宽；TIFF 先以目标 DPI 原生栅格化，再由 Pillow 完成 RGB/CMYK/灰度转换与压缩；PDF/EPS 使用矢量后端并请求 Type 42 TrueType 字体。导出后重新打开实际文件，以 Pillow、PyMuPDF 或 EPS DSC/Type 42 字体数据测量属性。

`preflight.json` 的每项均含 `required`、`measured`、`pass` 和 `measurement_source`，`all_pass` 只汇总实际检查。边缘检查明确标为渲染边界的启发式诊断；未运行 Acrobat、Illustrator 或印刷流程时不作兼容声明。必需项失败会保留文件并标记 `partial`，不会手改报告获得全绿。

# 好效果

本地对同一幅带单位与特殊符号的合成校准图实际执行了三种导出。TIFF 为 90×60 mm、300 DPI、RGB、LZW，重读文件后尺寸、分辨率、颜色、压缩、线宽、大小和边界检查均通过；PDF 为 100×70 mm，页面尺寸、矢量对象和字体嵌入实测通过，并生成真实 PNG 预览；EPS 为 90×60 mm，页面框、矢量路径及 `/FontType 42` 与 `/sfnts` 字体数据检查通过。缺少 `make_figure()` 的负例返回非零状态，且失败被写入预检报告。

本机没有可用的 EPS 渲染器，因此 EPS 未声称完成视觉渲染或外部软件兼容验证。上述数据仅来自合成样例，不是官方评分；复杂内嵌位图的原生细节不能由提高导出 DPI 恢复。
