# 悦来边界固定保存与 OGE 原生验证

## 当前结论

2026-12-03，已用固定的悦来分析边界在 OGE 提交并完成 V1 云端任务，平台生成了 GeoJSON 文件。文件中的业务对象、边界版本和边界哈希与输入一致，但 `positive_pixels`、`candidate_area_m2`、`observed_pixels` 三项均为字符串 `"NaN"`，尚未获得有效面积结果。

V2 改为直接读取目录已核验的单景影像，V3 进一步仅去掉影像预裁剪，所有 `reduceRegion` 仍使用完整悦来边界。三版任务均已完成并生成 GeoJSON，但三项数值统计均为 `"NaN"`，尚未获得有效面积，也尚未验证云端读取到了有效像元。简单切换单景或取消预裁剪均未解决问题，根因仍未定位，本轮不再重跑。三个版本分别保存，不覆盖旧配置、脚本或结果。

## 已固定保存的资产

稳定业务对象为 `HGZ_YUELAI`，边界版本为 `yuelai-affine-6gcp-v1`。

| 资产 | 固定位置与内容 |
| --- | --- |
| 边界文件与配准依据 | [边界目录](../../data/boundaries/yuelai/v1/README.md)，保存 WGS84、UTM 51N 边界及六点配准报告 |
| 机器索引 | [边界登记表](../../data/catalog/yuelai_boundary_registry.json)，记录路径、SHA256、坐标参考、范围和来源 |
| V1 参数与脚本 | [集合配置](../../deployment/oge/yuelai_native/verification-input.json)、[V1 独立脚本](../../oge_scripts/20_yuelai_embedded_boundary_area_v1.py) |
| V2 参数与脚本 | [单景配置](../../deployment/oge/yuelai_native/verification-single-scene-input.json)、[V2 独立脚本](../../oge_scripts/21_yuelai_single_scene_area_v2.py) |
| V3 参数与脚本 | [区域归约配置](../../deployment/oge/yuelai_native/verification-region-reduction-input.json)、[V3 独立脚本](../../oge_scripts/22_yuelai_region_reduction_area_v3.py) |
| 生成工具 | [脚本生成器](../../tools/build_yuelai_oge_verification.py)，从固定边界和参数配置生成平台入口 |
| V1 运行与原始结果 | [结构化运行记录](../../data/catalog/yuelai_oge_execution_2026-12-03.json)、[云端原始 GeoJSON](../../data/quality/yuelai_oge_native_v1/HGZ_YUELAI_NATIVE_V1_STATS.geojson) |
| V2 运行与原始结果 | [单景运行记录](../../data/catalog/yuelai_oge_single_scene_execution_2026-12-03.json)、[云端原始 GeoJSON](../../data/quality/yuelai_oge_native_v2/HGZ_YUELAI_NATIVE_V2_STATS.geojson) |
| V3 运行与原始结果 | [区域归约运行记录](../../data/catalog/yuelai_oge_region_reduction_execution_2026-12-03.json)、[云端原始 GeoJSON](../../data/quality/yuelai_oge_native_v3/HGZ_YUELAI_NATIVE_V3_STATS.geojson) |
| 单景核验依据 | [数据中心影像登记](../../data/catalog/yuelai_sentinel2_selected_scene_2026-12-03.json) |

边界由现有悦来影像的六点配准成果固化，作为本次分析范围使用。完整轮廓嵌入脚本，OGE 计算无需再次上传个人矢量文件。边界登记表现已登记 V2、V3 两个已在平台代码资源列表确认存在的脚本路径；这些脚本名称不作为独立 `myData` 矢量资源 ID。这组资产位于项目固定目录，复用不依赖浏览器缓存或临时 `outputs` 文件夹。边界修订时新增版本，保留本版和对应任务记录。

生成工具会先核对边界登记表中的三项 SHA256，再写出独立脚本。后续修改时调整配置并重新生成，不在平台临时重画边界或手工替换部分坐标。

## 方法与官方依据

V1 按官方脚本培训材料第 14、15、23 页及已成功的江夏 V6 实现，组织 Sentinel-2 集合、中值合成、轮廓裁剪、NDVI、阈值掩膜和云端面积归约。参数为 2025-08-01 至 2025-08-15、目录云量上限 20、EPSG:32651、10 m 分析网格、5,000,000 像元上限，NDVI 使用 B08、B04，阈值 0.25。

统计字段分别为正类分析像元数、候选面积平方米及 `observed_pixels` 辅助诊断计数。后者从 NDVI 构造常数栅格后归约，尚不能据此声称已完成像元级云清洗或观测覆盖评价。本次方法用于检验平台读取、裁剪和统计链路，尚未作为水稻识别精度结论使用。

使用的平台入口包括 `getCoverageCollection`、`CoverageCollection.mosaic`、坐标构造几何以及 `Coverage.reduceRegion`；要素导出沿用已跑通的 `Feature.loadFromGeometry`、`Feature.set` 和 `FeatureCollection.createFromFeature`。未加入缺少官方签名依据的 NoData 填补或忽略 NaN 操作。

## V1 实际提交与结果

首次脚本运行生成草稿 `task_2026_12_03_01_42_03`。期间 Mac 锁屏；解锁后提交遇到“token过期或异常”，没有取得计算作业编号。该次鉴权失败保留在运行记录中，不计为成功计算。

重新登录后，开发中心任务面板已经重置。恢复同一份已保存脚本，生成草稿 `task_2026_12_03_11_04_51`，随后成功提交一次实际云端计算：

| 项目 | 实际记录 |
| --- | --- |
| 任务名称 | `HGZ_YUELAI_NATIVE_V1_STATS_20261203` |
| 提交接口 | `/api/computation-api/addTaskRecord` |
| 业务响应 | HTTP 200、`code: 200`、`成功新增一条任务记录` |
| 任务记录编号 | `6a92afd8-08ce-458b-ac0a-9709741c61a5` |
| DAG 编号 | `7bef1b07-0735-4900-aa43-84c48ff6cfc9` |
| 平台状态 | 已完成 |
| 平台文件位置 | 开发中心 → 我的资源 → 批处理结果 → `HGZ_YUELAI_NATIVE_V1_STATS.geojson` |
| 本地原始结果 | `data/quality/yuelai_oge_native_v1/HGZ_YUELAI_NATIVE_V1_STATS.geojson` |
| 原始结果 SHA256 | `34f861013390e88a834b1dac5f6fef03788856be54a6d306c89045002cd16fc0` |

导出表单的 CRS 默认为 EPSG:4326；实际下载的文件声明为 EPSG:32651，后续处理应读取文件中的实际 CRS。文件包含完整 MultiPolygon，`unit_id`、`boundary_version` 和边界哈希正确。

三项数值统计全部为 `"NaN"`。因此，平台接收任务、执行并生成文件的环节已经走通，面积数值有效性尚未通过。原始结果按原样保存，没有将 NaN 替换为零，也没有用本地面积计算结果代填。

平台脚本另存名称曾填写 `hgz_yuelai_embedded_boundary_area_v1`，但没有取得脚本资源 ID，当前不能确认其已作为独立脚本资源持久保存。已提交任务记录包含完整脚本；仓库中的固定脚本和边界可用于恢复。

## V2 单景验证与结果

OGE 数据中心在相同范围、日期和目录云量条件下查到一景影像：

| 项目 | 已核验内容 |
| --- | --- |
| 产品 | `S2_MSIL2A` |
| Coverage ID | `T51SUR_20250814T023131` |
| 影像目录编号 | `3352117` |
| 采集日期 | 2025-08-14 |
| 目录云量 | 17.14% |
| 影像范围 | `[120.8935026993, 31.5294153911, 122.0394650386, 32.5336869262]` |
| 与悦来范围关系 | 目录所示范围覆盖悦来全边界 |

V2 使用官方产品示例中的 `service.getCoverage(coverageID=..., productID=...)` 直接读取该景，替代集合检索与中值合成，其余边界、阈值、投影和统计尺度保持一致。目录覆盖核验与实际云端像元读取分别记录；目录中有影像并不等于本次数值统计已经通过。

V2 已另存为平台代码资源，并亲自展开“我的资源 → 代码脚本”，确认 `hgz_yuelai_single_scene_area_v2.py` 出现在列表。平台脚本资源与仓库固定入口均已保留，后续无需重新构造边界。

V2 已实际提交一次，独立导出名为 `HGZ_YUELAI_NATIVE_V2_STATS`：

| 项目 | 实际记录 |
| --- | --- |
| 任务草稿 | `task_2026_12_03_11_21_22` |
| 任务名称 | `HGZ_YUELAI_NATIVE_V2_STATS_20261203` |
| DAG 编号 | `a8255325-0d83-4934-840b-3a42b57e5e2f` |
| 最终平台状态 | 已完成 |
| 原始结果 SHA256 | `22c9ca8c9ee954be41dce6d5d93c47b53f148e0b023b5ff95b728dfddf222adc` |

V2 已完成并下载，原始文件保存为 [HGZ_YUELAI_NATIVE_V2_STATS.geojson](../../data/quality/yuelai_oge_native_v2/HGZ_YUELAI_NATIVE_V2_STATS.geojson)。文件实际 CRS 为 EPSG:32651；三项数值仍均为字符串 `"NaN"`。这说明单独将集合检索和合成改为明确单景读取，尚未解决无效统计问题，不能据此给出面积。

## V3 直接按区域归约

此前从平台保存的 model 1563 参数定义包含 `Coverage.reduceRegion` 的 `geometry` 参数；本轮 API 文档面板为空白，没有重新读取到对应页面。V3 据此仅去掉归约之前的 `Coverage.clip`，仍将完整的原悦来 `aoi` 传入每一次 `reduceRegion`，直接按该边界统计。影像、边界、阈值、投影、10 m 尺度和最大像元数均保持不变，未改成外包矩形范围。

在平台新建 `hgz_yuelai_region_reduction_area_v3.py`，写入 V3 脚本并保存，随后在代码资源列表亲自确认其存在，V2 资源继续保留。V3 已提交并完成一次：

| 项目 | 实际记录 |
| --- | --- |
| 任务草稿 | `task_2026_12_03_11_26_06` |
| 任务名称 | `HGZ_YUELAI_NATIVE_V3_STATS_20261203` |
| 任务记录编号 | `7fedcd95-b370-4904-94a0-dd5d4d40621e` |
| DAG 编号 | `fcc9b29f-bd6b-410e-8a46-2aca01135074` |
| Job 编号 | `job-96916d94-bfce-460c-9e1c-d3fb15de998e` |
| 提交响应 | `code: 200`、`成功新增一条任务记录`、状态 `running` |
| 最终平台状态 | 已完成 |
| 独立导出名 | `HGZ_YUELAI_NATIVE_V3_STATS` |
| 原始结果 SHA256 | `2f0e6f748938ca92398c55a660df9a4cdcefa321f1be9d372ee4d297164cc755` |

V3 原始文件已保存为 [HGZ_YUELAI_NATIVE_V3_STATS.geojson](../../data/quality/yuelai_oge_native_v3/HGZ_YUELAI_NATIVE_V3_STATS.geojson)，实际 CRS 为 EPSG:32651。`positive_pixels`、`candidate_area_m2`、`observed_pixels` 仍均为字符串 `"NaN"`。取消预裁剪没有修复无效统计，不能据此判定为有效影像读取或面积计算成功。

## 后续复用与验收

后续任务直接引用边界登记表和对应版本，不再次寻找或重建悦来范围。数值结果至少检查为有限且非负、候选面积与正类像元数乘以 100 m² 一致、正类像元数不大于诊断观测计数，并结合边界范围核查统计规模。

本轮保留三版结果，不再提交云端计算。下一步先核实具体 Coverage 的有效数据、NoData 表达方式及归约语义对应的官方算子文档，再设计能够区分影像读取与统计问题的针对性诊断。根因尚未定位，不预设为单一算子问题。任何修订新增配置、脚本和结果版本，保证来源与失败记录均可回溯。

## 后续只读排查

按用户要求暂停重跑后，已补充[NaN 排查记录](yuelai-nan-diagnosis-2026-12-03.md)：重新下载江夏 V6 已完成任务原始成果，确认 37 个正类像元及 3,700 m²；当前平台 model 1563 说明确认 `num` 可统计非 NoData 有效像元。此前 `NDVI × 0 + 1` 再求和的观测计数不能独立区分无效输入和归约异常，属于已确定的诊断设计问题。根因仍需区分原始波段/NDVI 有效数据与区域归约处理。本次新增计算任务为 0，未修改遥感实现或配置。
