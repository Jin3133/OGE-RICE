# 悦来灌区 OGE 原生面积验证

固定入口为 [`oge_scripts/20_yuelai_embedded_boundary_area_v1.py`](../../../oge_scripts/20_yuelai_embedded_boundary_area_v1.py)，参数为 [verification-input.json](verification-input.json)。

边界统一引用 [`data/catalog/yuelai_boundary_registry.json`](../../../data/catalog/yuelai_boundary_registry.json)，对应 `HGZ_YUELAI`、`yuelai-affine-6gcp-v1`。WGS84、UTM51N 及原配准报告均已固定保存在仓库的 `data/boundaries/yuelai/v1/`。脚本直接嵌入该版本完整轮廓，不依赖个人矢量上传。

## 生成与复用

```bash
python tools/build_yuelai_oge_verification.py
```

生成工具先校验边界索引中的三项 SHA256，再写出可粘贴到 OGE 开发中心的独立脚本。后续区域任务复用该固定边界；边界修订建立新的版本目录和索引版本。

## 本次计算

- 数据：OGE `S2_MSIL2A`，2025-08-01 至 2025-08-15，目录云量上限 20。
- 影像组织：按悦来经纬度外包范围检索，中值合成，并用真实灌区轮廓裁剪。
- 特征：B08、B04 的 NDVI，阈值 0.25。
- 统计：显式请求 EPSG:32651、10 m 分析网格，最大像元数 5,000,000。
- 输出：正类分析像元数、植被候选面积 m²、有效观测分析像元数及参数依据，导出名 `HGZ_YUELAI_NATIVE_V1_STATS`。

本次用于验证平台影像和面积计算链路，方法口径为 NDVI 植被候选面积。没有执行本地影像处理以替代云端统计。

依据为官方脚本培训 PPT 第 14、15、23 页及已成功的江夏 V6 原生统计脚本。没有加入尚未核实的 SCL、重投影算子签名或个人数据上传接口。

## 当前运行位置

2026-12-03，平台 `/api/computation-api/executeCode` 返回 HTTP 200，任务面板出现 `task_2026_12_03_01_42_03` 和“提交”按钮。准备提交导出时 Mac 锁屏，尚未取得计算作业 ID 或面积结果。

解锁后先查看已生成任务，继续提交同一个任务；不要重新点击脚本运行制造重复任务。平台脚本另存操作已尝试，尚无资源 ID 可用于确认持久保存；本地固定版本已完整保留。

详见 [本次结构化运行记录](../../../data/catalog/yuelai_oge_execution_2026-12-03.json)。
