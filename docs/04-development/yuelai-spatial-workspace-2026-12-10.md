# 悦来提取图层与四分区云端统计（2026-12-10）

## 官方依据

按团队提供的《OGE开发者实战全流程培训手册》第3–8页，使用初始化、标准参数块、`getProcess(...).execute(...)`、`export`、个人微服务发布和双请求头鉴权流程。

统计复用已真实成功的 V5 算子签名：`Geometry.MultiPolygon`、`Coverage.toFloat`、`Coverage.normalizedDifference`、`Coverage.multiplyNum`、`Coverage.subtractNum`、`Coverage.gt`、`Coverage.filter`、`Coverage.reduceRegion`、`Feature.loadFromGeometry`、`Feature.set`、`FeatureCollection.createFromFeature`。掩膜裁剪采用已有代码与官方手册使用的 `Coverage.clip`。

## 设计

保留原悦来边界与源影像。按投影 bbox 中心建立四个几何交集，切分线对齐10m像元边界，防止共享中心像元重复。几何处理在本地进行；影像提取、面积所需计数、掩膜裁剪均在 OGE 进行。

平台分析两个 `export` 时只返回第一个输出定义。本轮没有据此盲跑多输出任务，改为一个统计 FeatureCollection 服务和一个裁剪 Coverage 服务。二者的影像、边界、阈值与空间网格固定一致。

## 实际运行与纠错

首个统计任务 `job-09038ee2-64f8-4c79-bcc8-43610f60d078`（结果18303）平台状态成功，但结构化结果的 `sw_positive_pixels` 为 OGEGeometry 对象字符串，其他全区与三个分区字段为数值。严格检查拒绝写入业务manifest。没有通过“全区减三个分区”在本地补数，也没有使用本地栅格统计。

已保留原始异常文件并发布独立 V2；V2 使用逐区唯一几何和计数变量、显式 Feature.set 列表，避免循环内重复调用节点的引用混淆。原服务保留。仅补一次针对性统计任务，成功掩膜不重跑。V2实测仍在同一SW字段返回Geometry字符串，说明单纯更改Python变量不能解决平台异常；后续不自动重复运行。

掩膜任务 `job-03776c92-e97c-47ea-b9cf-f4cdf78ff37a`（结果18304）实际成功，输出文件为GeoTIFF。只读文件头确认裁剪范围及网格，并将整个平台生成文件原样缓存用于后续上图；没有在本地进行分类或面积计算。

平台的下载入口本次忽略 HTTP Range，返回200；因此使用原文件缓存及后台 FileResponse 提供 Range，避免浏览器每次预览从平台重新获取。缓存、来源、字节数、哈希、NoData和投影均被记录。

## 交付契约

`data/catalog/yuelai_spatial_workspace_manifest.json` 是后端空间工作区的固定入口。仅在四区正类和有效观测计数分别精确等于同任务全区计数时写入。包含四个WGS84分析区 Feature、云端源任务、掩膜实际record_id和缓存哈希。

区域类型明确为 `analysis_grid`，不称真实灌片；后续业务服务用这些真实计数计算面积、需水和关注排序。

当前工具及服务目录见 [服务说明](../../deployment/oge/spatial_workspace/README.md)。所有运行原始记录在 `data/quality/yuelai_spatial_workspace_2026-12-10/` 中，原先的任务、边界和服务均未覆盖。

## 最终结果与云端补集正规化

原生V2仍有单字段传输类型异常后，停止重跑影像。通过 OGE 轻量脚本正规化：读取同一V2的全区正类、其他三区正类和四区有效观测，首先验证四区观测之和等于全区，再按已证明无缝互斥的分区恒等式在OGE内计算SW，并验证每区0≤正类≤有效观测。

正规化输出使用units_base64，避免嵌套JSON字符串影响平台DAG序列化。最终四区正类64045、116982、265979、301184，合计748190；观测93804、155933、354846、396895合计1001478。全区正类及观测均精确匹配原V5。

已生成 `data/catalog/yuelai_spatial_workspace_manifest.json`。每区保留 count_method，SW为full_minus_disjoint_other_zones，其他区native_reduce_region；manifest的source_process_id是正规化任务，raster_source_process_id单独指向V2。不能把SW表述为已成功直接reduceRegion计数，也不能把正规化服务误表述成新的遥感分类。

正规化任务job-41f82a4f-515d-45ac-8a3d-c50129d34654，结果18307；新增影像计算为零。本轮原生影像相关任务共3个，轻量正规化1个；已成功掩膜从未重跑。
