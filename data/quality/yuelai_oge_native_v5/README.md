# 悦来 V5 云端统计成果

2026-12-03 以固定完整悦来边界，在 OGE 对 `T51SUR_20250825T023611` 执行一次原生统计。

| 文件 | 内容 |
| --- | --- |
| [HGZ_YUELAI_NATIVE_V5_COUNTS.geojson](HGZ_YUELAI_NATIVE_V5_COUNTS.geojson) | OGE 原样返回的边界与统计属性 |
| [HGZ_YUELAI_NATIVE_V5_COUNTS_20261203_log.txt](HGZ_YUELAI_NATIVE_V5_COUNTS_20261203_log.txt) | 同一成功任务的原始服务端日志 |
| [backend_stats.json](backend_stats.json) | 后台解析真实结果并按 100 m²/像元换算的面积 |

正类 748,190 像元，有效观测 1,001,478 像元。植被候选面积 74,819,000 m²，合 74.819 km²、112,228.5 亩。这里的有效观测不等于已去云观测，植被候选面积不单独提供水稻类别判定。

平台任务名：`HGZ_YUELAI_NATIVE_V5_COUNTS_20261203`；输出：“我的资源 → 批处理结果 → HGZ_YUELAI_NATIVE_V5_COUNTS.geojson”。

重现时直接使用 [固定配置](../../../deployment/oge/yuelai_native/verification-full-coverage-input.json) 和 [生成脚本](../../../oge_scripts/27_yuelai_full_coverage_counts_v5.py)。完整提交记录及哈希见 [结构化运行记录](../../catalog/yuelai_oge_full_coverage_execution_2026-12-03.json)。旧景、旧脚本和旧结果均保留。
