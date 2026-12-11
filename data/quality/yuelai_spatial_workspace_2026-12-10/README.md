# 悦来真实空间成果与证据

本目录保留 OGE 原始响应、文件和校验依据，不是离线模型替身。

- `cloud-counts-v1-invalid.geojson`、`cloud-counts-v2-invalid.geojson`：保留原生统计的单字段Geometry字符串异常，均未在本地补数。
- `normalized-cloud-counts.geojson`：OGE正规化任务18307原始文件；units_base64解码后是四区真实计数及各自方法。
- `normalization-final-status.json`：正规化任务成功状态。
- `mask-final-status.json`、`mask-header-metadata.json`：mask18304真实成功状态及只读文件头元数据。
- `mask-cache.json`：平台原始TIFF缓存路径、2,625,536字节数及SHA256，未改像元。
- `analyzed-two-exports.json`：分析器只识别第一个export的原始返回，因此改为已验证的单输出路线。
- `operator-*.json`、`model-*.json`（如存在）：只读官方算子目录与文档，不是算子运行结果。

最终工作区manifest位于 [`data/catalog/yuelai_spatial_workspace_manifest.json`](../../catalog/yuelai_spatial_workspace_manifest.json)，所有单元正类合计748190、有效观测1001478，精确匹配全区。

SW计数的方法明确为OGE执行的补集恒等式 full_minus_disjoint_other_zones，其他三区为native_reduce_region；不能将SW宣称成直接原生计数。方法和源任务均保留在manifest中，不依赖本地差值或本地栅格统计。
