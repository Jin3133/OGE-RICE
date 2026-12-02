# 悦来灌区分析范围 v1

本目录固定保存悦来灌区现有六控制点仿射配准成果，供 OGE 脚本生成、边界上传及业务任务引用。稳定管理单元编号为 `HGZ_YUELAI`，边界版本为 `yuelai-affine-6gcp-v1`。

## 文件

| 文件 | 坐标参考 | 用途 |
| --- | --- | --- |
| `hgz_yuelai_analysis_boundary_v1_wgs84.geojson` | EPSG:4326，经度、纬度 | 平台范围检索、Web 地图与地理范围传递 |
| `hgz_yuelai_analysis_boundary_v1_utm51n.geojson` | EPSG:32651，东向、北向米坐标 | 投影空间分析与平台边界资源 |
| `georeferencing-fit.json` | 拟合使用 EPSG:32651，内含 WGS84 边界 | 六控制点变换、残差及来源报告 |

完整索引位于 [`data/catalog/yuelai_boundary_registry.json`](../../../catalog/yuelai_boundary_registry.json)，记录源文件、SHA256、坐标参考、bbox 和拟合参数。

## 数据来源与含义

三份文件逐字节复制自本地已整理的 `outputs/oge-inputs/yuelai-v1/` 数据包，不重新拟合、不重新简化，也不改变既有几何与属性。两份边界对应江苏省南通市海门区悦来灌区现有裁切影像的配准足迹，用作本项目分析范围；`official_service_boundary` 保持 `false`。源影像采集日期与年份均记录为 `null`，不从旧业务任务编号推断年份。

配准报告保留 6 个控制点、仿射最小二乘方法、约 2.0162 米拟合 RMSE 和约 3.4868 米最大拟合残差。该记录沿用原配准来源状态，直接为本轮 OGE 分析范围准备提供版本依据。

## 引用与版本

OGE 入口与任务清单应引用本目录固定路径和稳定单元编号。平台上传后的实际资源编号另行登记，当前不把文件名视为已存在的平台资源 ID。后续调整边界时创建新版本，并保留本版本及相应来源、哈希和拟合报告。
