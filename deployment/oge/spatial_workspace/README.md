# 悦来空间分析服务

本目录保存真实 OGE 空间计算脚本和固定分析分区。现有统计、需水服务不被覆盖。

## 服务与计算分工

- `yuelai_spatial_workspace_v1`：首版四区统计。任务正常完成，但一个 SW 正类字段返回 OGEGeometry 字符串，原始文件保留，未用于业务成果。
- `yuelai_spatial_workspace_v2`：尝试用四组独立 Geometry/positive/observed 变量排除节点复用，其他输入不变；实际仍复现同一SW字段异常，因此未生成业务manifest。
- `yuelai_mask_v1`：独立单输出 Coverage 服务，平台读取 Sentinel-2、计算 NDVI 阈值、filter(1,1)、按完整 AOI 裁剪并导出 GeoTIFF。

所有栅格读取、特征、分类、像元计数和裁剪均在 OGE 内执行。本地只准备矢量分析分区、读取云端结构化结果，并缓存平台原始掩膜文件用于显示。没有本地遥感统计或模型推理。

## 固定数据与分区

产品 `S2_MSIL2A`，影像 `T51SUR_20250825T023611`，NDVI 阈值 0.25，EPSG:32651，10 m 网格，分析边界 `yuelai-affine-6gcp-v1`。

`units-wgs84.geojson` 为四个分析网格与现有 AOI 的交集。UTM 切分线为 X=351540、Y=3538430，对齐 10 m 网格边界。名称为悦来西北、东北、西南、东南分析区；不是实际管理灌片。

`build-metadata.json` 记录几何准备参数。Shapely 仅用于创建矢量交集；四区计数由 OGE `Coverage.reduceRegion` 执行，并与同一次任务中的全区结果逐项核对。

## 可复用入口

```bash
# 几何及首版脚本构建（开发环境需要 Shapely）
python tools/build_yuelai_spatial_workspace.py
# 创建针对图节点异常的显式变量 V2；不改任何已发布 V1
python tools/build_yuelai_spatial_workspace_v2.py

# 发布只核对源码/参数，不启动计算
PYTHONPATH=src python tools/run_yuelai_spatial_workspace.py publish --kind stats2
PYTHONPATH=src python tools/run_yuelai_spatial_workspace.py publish --kind mask
# submit 对已有记录仅查询原任务，不重复提交
PYTHONPATH=src python tools/run_yuelai_spatial_workspace.py submit --kind stats2
PYTHONPATH=src python tools/run_yuelai_spatial_workspace.py poll --kind stats2
PYTHONPATH=src python tools/run_yuelai_spatial_workspace.py poll --kind mask
# 结果完整并通过严格一致性校验后写入 manifest
PYTHONPATH=src python tools/finalize_yuelai_spatial_workspace.py
```

平台多输出分析仅返回首个输出定义，因此采用两项已验证单输出服务，锁定相同影像、边界、网格和阈值。未推断平台是否全面支持多输出，也未盲目提交未核验的多输出图。

掩膜真实记录 18304，任务 `job-03776c92-e97c-47ea-b9cf-f4cdf78ff37a`；原样缓存 `data/derived/spatial-workspace/yuelai-v1/mask-18304.tif`。元数据为 1280×2048、int8、EPSG:32651、10 m、NoData -128，共 2,625,536 字节。缓存 SHA256 为 `efe5a501d9eb28598cc373d0dbb4bbf3c309444fea9107a118aadca23c8093fb`。本地缓存不更改像元，Web 后台可直接 FileResponse 提供 Range。

当前发布和运行记录、原始统计、掩膜文件头及缓存校验记录保存在 `data/catalog/` 和 `data/quality/yuelai_spatial_workspace_2026-12-10/`。后续需水由 `irrigation_business_v3` 接收四区真实计数完成，不能在本地补齐异常计数或伪造等级。

## 最终真实成果

最终工作区入口为 `data/catalog/yuelai_spatial_workspace_manifest.json`。三个原生有效分区和同任务全区计数、四区观测计数经独立 OGE 轻量服务 `yuelai_stats_normalize_v1` 验证，SW 使用互斥分区补集恒等式在 OGE 内计算。该服务不读取任何影像；`count_method` 明确记录SW的 `full_minus_disjoint_other_zones`，其他区为 `native_reduce_region`。本地没有差值补数。

正规化任务 `job-41f82a4f-515d-45ac-8a3d-c50129d34654` / 结果18307实际成功：NW64045、NE116982、SW265979、SE301184，合计748190；有效观测合计1001478，分别与同任务全区值及原V5完全一致。

manifest 保留正规化任务、原始统计V2任务 `job-0853d32f-0868-4aa5-a555-450f7199d50c`、独立mask任务和每区统计方法。复制原始掩膜只是缓存平台成果用于Web展示，不对像元做变换或统计。

本轮共3个影像相关任务（统计V1、掩膜、统计V2）和1个轻量结构化正规化任务；没有隐藏失败或反复重发同一任务。旧异常输出均保留。
