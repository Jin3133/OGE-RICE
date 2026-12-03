# 悦来灌区 OGE 原生面积验证

本目录保存使用悦来固定分析边界的 OGE 验证配置。完整边界直接嵌入生成脚本，计算不依赖当前返回 503 的个人矢量上传入口。

## 当前可用版本：V5

V5 已于 2026-12-03 在 OGE 成功完成：正类 748,190 像元、有效观测 1,001,478 像元，按 10 m 网格换算植被候选面积为 74.819 km²（112,228.5 亩）。使用完整覆盖的新景 `T51SUR_20250825T023611`，保留固定悦来边界和 V4 的统计方法。旧景仅东侧条带有效，悦来落在透明区域；两景对比和原始结果均已归档。

- [V5 固定配置](verification-full-coverage-input.json)
- [V5 独立脚本](../../../oge_scripts/27_yuelai_full_coverage_counts_v5.py)
- [原始结果、后台接收结果与日志](../../../data/quality/yuelai_oge_native_v5/README.md)
- [完整运行记录](../../../data/catalog/yuelai_oge_full_coverage_execution_2026-12-03.json)

平台入口：“我的资源 → 代码脚本 → hgz_yuelai_full_coverage_counts_v5.py”；输出：“我的资源 → 批处理结果 → HGZ_YUELAI_NATIVE_V5_COUNTS.geojson”。

## 个人微服务与网页闭环

V5 已另发布为个人微服务 `yuelai_candidate_stats_v5`（编号 700），源稿为 [yuelai_candidate_stats_v5.py](yuelai_candidate_stats_v5.py)。2026-12-03 网页只提交一次新任务，实际返回 GeoJSON 像元计数；后台自动生成面积、种植季参考需水，并完成定额反馈与历史版本保存。

- [发布与后台调用说明](../../../docs/04-development/yuelai-oge-service-workflow.md)
- [本次新服务原始结果和三版需水快照](../../../data/quality/yuelai_oge_service_v5/README.md)
- [固定边界登记与服务索引](../../../data/catalog/yuelai_boundary_registry.json)

该服务复用下文固定边界，不依赖个人矢量上传。旧版脚本和批处理成果全部保留。

```bash
python tools/build_yuelai_oge_verification.py --config deployment/oge/yuelai_native/verification-full-coverage-input.json
```

以下为保留的历史版本和定位过程。

## 固定边界

边界统一引用 [`data/catalog/yuelai_boundary_registry.json`](../../../data/catalog/yuelai_boundary_registry.json)，业务对象为 `HGZ_YUELAI`，版本为 `yuelai-affine-6gcp-v1`。WGS84、UTM 51N 边界和六点配准报告保存在 [`data/boundaries/yuelai/v1/`](../../../data/boundaries/yuelai/v1/README.md)。该边界由现有悦来影像配准成果固化，后续任务直接复用。

生成工具先校验三项资产 SHA256，再生成完整独立脚本。边界登记表已记录 V2、V3 两个平台脚本路径，两者均已在代码资源列表确认存在；脚本名称不作为独立 `myData` 矢量资源 ID。修订边界时新增版本目录及索引版本，保留历史任务对应的旧版文件。

## 三版入口

| 版本 | 配置 | 脚本与影像组织 |
| --- | --- | --- |
| V1 | [verification-input.json](verification-input.json) | [`20_yuelai_embedded_boundary_area_v1.py`](../../../oge_scripts/20_yuelai_embedded_boundary_area_v1.py)，按边界外包范围检索 Sentinel-2 集合并中值合成 |
| V2 | [verification-single-scene-input.json](verification-single-scene-input.json) | [`21_yuelai_single_scene_area_v2.py`](../../../oge_scripts/21_yuelai_single_scene_area_v2.py)，直接读取已核验单景 `T51SUR_20250814T023131` |
| V3 | [verification-region-reduction-input.json](verification-region-reduction-input.json) | [`22_yuelai_region_reduction_area_v3.py`](../../../oge_scripts/22_yuelai_region_reduction_area_v3.py)，保持 V2 单景读取，仅去掉预裁剪，直接按完整悦来边界归约 |

V2 所选影像采集于 2025-08-14，目录云量为 17.14%，OGE 数据中心所示影像范围覆盖悦来全边界。核验信息保存在 [影像登记](../../../data/catalog/yuelai_sentinel2_selected_scene_2026-12-03.json)。

```bash
python tools/build_yuelai_oge_verification.py
python tools/build_yuelai_oge_verification.py --config deployment/oge/yuelai_native/verification-single-scene-input.json
python tools/build_yuelai_oge_verification.py --config deployment/oge/yuelai_native/verification-region-reduction-input.json
```

在仓库根目录执行上述命令；将生成脚本载入 OGE 开发中心。V2 保留 V1 的边界和统计参数，单独替换影像读取路径。V3 仅移除预先 `Coverage.clip`，所有 `reduceRegion` 仍传完整悦来 `aoi`，未改成外包矩形范围。其依据为此前从平台保存的 model 1563 参数定义中的 `geometry` 参数；本轮 API 文档面板为空白，没有重新读取到对应页面。

## 计算参数

- 产品：OGE `S2_MSIL2A`；V1 检索时窗为 2025-08-01 至 2025-08-15，目录云量上限 20。
- 特征：B08、B04 的 NDVI，阈值 0.25。
- 统计：EPSG:32651、10 m 分析网格、最大像元数 5,000,000。
- 输出：正类分析像元数、植被候选面积 m²、`observed_pixels` 辅助诊断计数和边界、参数依据。
- 导出名：V1 为 `HGZ_YUELAI_NATIVE_V1_STATS`，V2 为 `HGZ_YUELAI_NATIVE_V2_STATS`，V3 为 `HGZ_YUELAI_NATIVE_V3_STATS`。

本次验证平台影像读取、裁剪和云端面积计算链路，未用本地统计替代平台结果。`observed_pixels` 的常数栅格构造尚不能作为已完成云清洗的覆盖评价。

依据为官方脚本培训 PPT 第 14、15、23 页、OGE 产品页的 `getCoverage` 示例和已成功的江夏 V6 统计脚本。未增加缺少官方签名依据的 NoData 填补或忽略 NaN 操作。

## 历史 V1–V3 结果（保留）

2026-12-03，V1 已完成一次实际云端任务，并生成 `HGZ_YUELAI_NATIVE_V1_STATS.geojson`。任务记录编号为 `6a92afd8-08ce-458b-ac0a-9709741c61a5`，DAG 编号为 `7bef1b07-0735-4900-aa43-84c48ff6cfc9`。

原始文件在 OGE 的“开发中心 → 我的资源 → 批处理结果”，本地按原样保存在 [`data/quality/yuelai_oge_native_v1/`](../../../data/quality/yuelai_oge_native_v1/HGZ_YUELAI_NATIVE_V1_STATS.geojson)。边界标识与哈希正确，但三项数值统计均为 `"NaN"`，尚未通过面积有效性验证。文件实际 CRS 为 EPSG:32651，应以文件声明为准。

V2 已实际提交一次并完成：草稿为 `task_2026_12_03_11_21_22`，任务名为 `HGZ_YUELAI_NATIVE_V2_STATS_20261203`，DAG 为 `a8255325-0d83-4934-840b-3a42b57e5e2f`。三项统计仍均为 `"NaN"`，原始文件保存于 [`data/quality/yuelai_oge_native_v2/`](../../../data/quality/yuelai_oge_native_v2/HGZ_YUELAI_NATIVE_V2_STATS.geojson)，详见 [V2 运行记录](../../../data/catalog/yuelai_oge_single_scene_execution_2026-12-03.json)。

V3 已提交并完成一次，提交时响应 `code: 200`、状态 `running`，最终平台状态为已完成：

| 项目 | 实际记录 |
| --- | --- |
| 任务草稿 | `task_2026_12_03_11_26_06` |
| 任务名称 | `HGZ_YUELAI_NATIVE_V3_STATS_20261203` |
| 任务记录编号 | `7fedcd95-b370-4904-94a0-dd5d4d40621e` |
| DAG 编号 | `fcc9b29f-bd6b-410e-8a46-2aca01135074` |
| Job 编号 | `job-96916d94-bfce-460c-9e1c-d3fb15de998e` |

V3 原始结果已保存于 [`data/quality/yuelai_oge_native_v3/`](../../../data/quality/yuelai_oge_native_v3/HGZ_YUELAI_NATIVE_V3_STATS.geojson)，SHA256 为 `2f0e6f748938ca92398c55a660df9a4cdcefa321f1be9d372ee4d297164cc755`，三项数值仍均为 `"NaN"`。详见 [V3 运行记录](../../../data/catalog/yuelai_oge_region_reduction_execution_2026-12-03.json)。

三版任务均产生文件，但尚无有效面积，也未验证云端已读取有效像元。简单切换单景和取消预裁剪均未解决问题，根因仍未定位。本轮不再重跑；下一步先核实具体 Coverage 的有效数据、NoData 和归约语义对应的官方算子文档，再设计针对性诊断。三版配置、脚本和原始输出均保留。

V2 平台另存已成功，并在“我的资源 → 代码脚本”列表确认出现 `hgz_yuelai_single_scene_area_v2.py`，可以直接复用。V1 旧另存操作尚无资源 ID 可确认，本地固定入口及已提交任务中的完整脚本仍可恢复。

V3 已在平台新建资源 `hgz_yuelai_region_reduction_area_v3.py`，写入并保存后，在代码资源列表亲自确认其存在，未覆盖 V2。

详见 [结构化运行记录](../../../data/catalog/yuelai_oge_execution_2026-12-03.json) 和 [完整开发记录](../../../docs/04-development/yuelai-oge-native-verification-2026-12-03.md)。

## 后续结果处理（2026-12-03）

另存 V4 [有效像元计数配置](verification-valid-count-input.json) 和 [脚本](../../../oge_scripts/23_yuelai_valid_positive_counts_v4.py)，采用正式的 `Coverage.filter` 与 `reduceRegion(..., "num", ...)`。任务已完成，但正类、NDVI、B04、B08 的计数均为 0，尚无有效观测，未生成业务面积。后台结果解析模块已补齐，可根据任务中的固定边界版本和分析网格接收有效云端计数并换算面积。

源文件元数据已通过独立 GeoJSON 任务取回；运行时诊断日志确认实际加载 CRS 为 EPSG:32651、10 m 网格，悦来边界与源影像有交集。区域统计的 NaN 仍待定位；诊断任务另一个整景统计因超过默认像元上限失败，该错误不解释先前的区域 NaN。

最新状态、原始结果及服务端日志见 [有效像元计数与结果处理记录](../../../docs/04-development/yuelai-valid-count-processing-2026-12-03.md)。V1–V4 和全部原始输出保留，后续从固定配置继续。
