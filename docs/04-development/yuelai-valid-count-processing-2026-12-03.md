# 悦来有效像元计数与面积结果处理

## 处理路线

保留悦来固定边界、2025-08-14 的 `T51SUR_20250814T023131` 和 NDVI 阈值 0.25。将原有掩膜求和改为正式的值域筛选与有效像元计数：`Coverage.filter(mask, 1.0, 1.0)` 仅保留正类，再用 `Coverage.reduceRegion` 的 `num` 返回其非 NoData 像元数。

不能直接对原始 0/1 掩膜使用 `num` 作为正类数，因为有效背景 0 也会被计入。NDVI 自身的 `num` 另外返回有效观测像元数；同一次任务还返回 B04、B08 的有效计数，区分原始波段与 NDVI 的数据条件。

平台统计请求仍使用完整悦来 `aoi`、EPSG:32651、10 m 尺度和 5,000,000 像元上限，没有改成外包矩形。后台只把云端计数乘以声明的像元面积 100 m²，不下载或重新统计栅格。

## 官方依据

- [Coverage.filter，model 1564](https://openge.org.cn/models#1564)：参数为 Coverage、Double min、Double max；输出说明为仅保留 `[min,max]` 内像元，范围外为 NoData。官方示例也使用这三个参数。
- [Coverage.reduceRegion，model 1563](https://openge.org.cn/models#1563)：`num` 统计非 NoData 有效像元，波段索引从 0 开始。
- 未采用 `Coverage.area`：公开实现存在固定转到 EPSG:3857 的行为，不能据此直接保证所需的 UTM 网格面积口径；本次避免为面积乘以 100 猜测未经核验的标量算子。

## 固定入口与一次云端任务

| 项目 | 保存内容 |
| --- | --- |
| 配置 | `deployment/oge/yuelai_native/verification-valid-count-input.json` |
| 脚本 | `oge_scripts/23_yuelai_valid_positive_counts_v4.py` |
| 平台脚本 | 我的资源 → 代码脚本 → `hgz_yuelai_valid_positive_counts_v4.py` |
| 任务草稿 | `task_2026_12_03_11_45_49` |
| 任务名 | `HGZ_YUELAI_NATIVE_V4_COUNTS_20261203` |
| 记录编号 | `7fb46b28-b7c2-4b4e-8108-e515e0be03d7` |
| DAG | `523df5e1-66c3-4131-b9f6-b2c5c5d1d341` |
| Job | `job-cfbe7aa8-2110-4c05-9b4b-8dc7065415a7` |
| 输出 | 我的资源 → 批处理结果 → `HGZ_YUELAI_NATIVE_V4_COUNTS.geojson` |

V4 面积统计任务仅提交一次，业务响应 `code:200`；后文另列元数据导出与运行时诊断任务。V1–V3 原始脚本、配置和结果均保留。生成器再次生成三版旧入口时 SHA256 与原提交记录逐字节一致。

## 结果接收

新增 `src/oge_main/infrastructure/oge_regional_stats.py`，提供 `parse_regional_stats`。调用任务传入预期单元、边界版本/哈希、CRS 和尺度，解析单要素 GeoJSON，校验有限整数及 `0 ≤ positive ≤ observed`，有效观测须大于零。

返回 `candidate_area_m2 = positive_pixels × pixel_area_m2` 和 `valid_observation_area_m2 = observed_pixels × pixel_area_m2`，并保留计数和来源。该模块不发网络请求、不读影像、不写数据库，不再使用江夏的 1 km 面积限制。旧江夏 HTTP 入口保持原行为。

聚焦测试覆盖大区域结果、无效数值、不同任务边界/网格、真实零正类与正类数超过有效观测等情况，24 项通过。这里的测试结果属于解析器检查，不能替代云端数值验证。

## 本次结果状态

云端任务已完成，[原始 GeoJSON](../../data/quality/yuelai_oge_native_v4/HGZ_YUELAI_NATIVE_V4_COUNTS.geojson)返回正类、NDVI、B04 和 B08 四项计数均为 0。解析器因此返回 `OGE_REGIONAL_COUNT_INVALID`，未生成候选面积或需水结果。不能把“无有效观测”解释为“真实零种植面积”。

该结果将排查范围收敛到读取、选波段和区域交集。B04/B08 诊断仍经过 `selectBands`，不等同于对原始 Coverage 的未选名 band 0 统计。公开实现中，不存在的波段名会返回空数据，因此也不能据这四个 0 判定原始影像完全为空。

已另外核验 [Coverage.metadata，model 344](https://openge.org.cn/models#344)：官方参数为 `coverageID`、`productID`。平台保存 `hgz_yuelai_source_metadata_v1.py`，2026-12-03 11:53:23 点击一次运行，仅查询元数据并通过 `.log` 输出。浏览器控制台随后确认 Python 通道 WebSocket 连接失败；11:57:52 中断该日志查询，不再依赖它返回结果。

改用 [25_yuelai_metadata_export_v1.py](../../oge_scripts/25_yuelai_metadata_export_v1.py) 将元数据作为 Feature 属性导出，任务 `HGZ_YUELAI_SOURCE_METADATA_20261203` 已完成，未进行分类或面积归约。[元数据原始文件](../../data/quality/yuelai_oge_source_metadata_v1/HGZ_YUELAI_SOURCE_METADATA_V1.geojson)实际返回文本，而不是页面简介所称的 JSON 字符串，原样保留。该文件列出 B01–B12（包括 B8A，未含 B10）源文件，原始 CRS 为 EPSG:32651、大小 10980×10980、原点 (300000,3600000)、像元 (10,-10)、CellType=uint16raw、NoData=None。该源文件登记范围覆盖固定悦来边界；运行时加载情况另由下述探针日志核对，不能仅用源文件登记推断所有像元有效。

继续使用已核验的 [bandNames，model 153](https://openge.org.cn/models#153) 和 [projection，model 350](https://openge.org.cn/models#350)，将运行时信息导出到独立文件。入口为 [26_yuelai_runtime_probe_v1.py](../../oge_scripts/26_yuelai_runtime_probe_v1.py)，草稿 `task_2026_12_03_12_04_32`、任务名 `HGZ_YUELAI_RUNTIME_PROBE_20261203`。同一任务还检查未按名字选波段的原始 band 0 全图 num/max 和悦来范围 max，用于区分选波段、空间交集和有效值问题；全图统计使用官方默认参数，不能据此计算面积。

## 运行时探针最终状态与日志

探针任务已失败，没有生成预期的 `HGZ_YUELAI_RUNTIME_PROBE_V1.geojson`。任务 ID 为 `8cb9e815-4426-4739-8fba-b256d6569fd3`，Job 为 `job-91f5019c-6671-48e8-b0b4-c7282a962383`。平台原始日志已成功导出并按原字节保存为 [HGZ_YUELAI_RUNTIME_PROBE_20261203_log.txt](../../data/quality/yuelai_oge_runtime_probe_v1/HGZ_YUELAI_RUNTIME_PROBE_20261203_log.txt)，大小 203,617 字节，SHA256 为 `2beda2e869a8009a65a2ac85a58c02506cea70914a5680ebf610a9372002969f`。

保存前检查了 Bearer、JWT、AppKey、Authorization 及凭据赋值特征，匹配数均为 0。日志保留平台任务标识、算子参数和运行时信息，未覆盖任何旧版输出。

日志明确区分了两个依次发生的问题：

| 时间与日志行 | 实际行为 | 结论 |
| --- | --- | --- |
| 12:05:12–12:05:13，第 358–382 行 | 加载器选择 B02 为参考波段，实际加载元数据 CRS 为 EPSG:32651、像元 10 m；计划加载 B01、B02、B03、B04、B05、B06、B07、B08、B8A、B09、B11、B12，共 12 波段 | 已有运行时加载投影及波段计划依据。不是只看目录，也没有发现 B04/B08 不在计划中 |
| 12:05:13–12:05:45，第 385–406 行 | 原始 band 0 在完整悦来边界内执行 `max`，scale=10、maxPixels=5,000,000；日志出现有效空间交集及正确裁切外包范围，算子完成后返回 NaN | NaN 已在区域原始波段统计中出现，早于后续全图失败；不必经过 NDVI 或按名字选波段才会出现 |
| 12:05:46，第 409–450 行 | 另一项全图 band 0 `max` 使用默认 maxPixels=100,000,000，平台报告像元数 121,176,064，抛出 `OPERATOR_INTERNAL_ERROR/03002` 并中断 DAG | 这是独立的全图超限错误，导致探针无法完成导出；不能用它解释前一步区域 NaN |

区域预处理日志确认 `srcCrs=32651`、`outputCrs=32651`、`needResample=true`、`needReproject=false`，存在区域交集；裁切范围为 `[346177.0637512376,3529925.658200002,356897.54967037484,3546942.9384983624]`，与固定悦来边界一致。裁切输出日志同时保留 43×43 瓦片布局；GeoTrellis 允许数据 extent 小于 layout.extent，不能据此认定布局损坏、空间错位或具体实现错误。

本次没有取得 `Coverage.bandNames` 和 `Coverage.projection` 最终导出字符串，也没有取得全图 `num/max` 的有效完成结果；现有确认来自已执行的加载器日志。源文件 `NoData=None` 不等于悦来区域每个运行时像元都有效。探针失败后未发布面积或需水结果，未重跑该默认全图统计。电脑随后锁屏，本轮先收尾归档。

浏览器操作记录：一次导航粘贴误将 V4 脚本放入 Bing 查询，页面返回 Bad Request；已恢复 OGE 并向用户说明，后续地址使用直接设置值。该问题未改变已经保存的 V4 脚本或任务结果。

[结构化运行记录](../../data/catalog/yuelai_oge_valid_count_execution_2026-12-03.json)保留提交响应及结果状态。

[元数据与探针结构化记录](../../data/catalog/yuelai_metadata_query_2026-12-03.json)已更新为真实失败状态，分别保存区域 NaN、全图超限、原始日志路径及哈希。

## 继续处理：找到旧景有效足迹缺口

解锁后检查数据中心完整预览，发现旧景 `T51SUR_20250814T023131` 只有东侧窄条带有内容，悦来边界落在透明区。原选景仅根据目录矩形相交和整景云量，漏查了有效足迹。这与云端原始波段区域 `max=NaN`、V4 有效计数为 0 一致。

将检索期扩展为 2025-08-01 至 2025-08-31，同一 T51SUR 瓦片共查到 15 景。目视核验后选择 `T51SUR_20250825T023611`，目录 imageId 为 `3360383`，整景云量为 1.9%；预览完整覆盖悦来。两景原始缩略图、完整边界叠加和透明度检查见 [覆盖诊断记录](../../data/quality/yuelai_scene_coverage_2026-12-03/preview_coverage_diagnosis.md)。预览只用于解释数据缺口，不计算业务面积。

保留 V1–V4，另存 [V5 配置](../../deployment/oge/yuelai_native/verification-full-coverage-input.json) 和 [独立脚本](../../oge_scripts/27_yuelai_full_coverage_counts_v5.py)。完整边界、NDVI 阈值、10 m UTM 网格、正类筛选和 `num` 计数均不变，只更换源影像和相应来源标识。2026-12-03 12:49 创建草稿 `task_2026_12_03_12_49_05`，提交一次任务 `HGZ_YUELAI_NATIVE_V5_COUNTS_20261203`，状态为运行中。

[V5 结构化记录](../../data/catalog/yuelai_oge_full_coverage_execution_2026-12-03.json)保存固定输入、脚本哈希、任务名称及实际结果状态。结果沿用完整悦来边界，不能以预览像素数替代。

### V5 已完成并取得有效结果

任务 ID 为 `6e017276-dc34-4eb8-8af5-a02f3f9160ac`，Job 为 `job-7f6d065d-254c-4771-9aff-8e240ade8c72`。同一算法只更换完整覆盖影像后，四项计数均取得有效有限值，原先空值问题解决。本次没有修改统计阈值、边界或求和规则来凑出数值。

| 字段 | 云端实际返回 |
| --- | ---: |
| 正类像元 `positive_pixels` | 748,190 |
| NDVI 有效像元 `observed_pixels` | 1,001,478 |
| B04 有效像元 | 1,001,479 |
| B08 有效像元 | 1,001,480 |
| 分析网格 | EPSG:32651，10×10 m |
| 正类面积 | 74,819,000 m²，即 74.819 km²、112,228.5 亩 |

前四项为 OGE 原生统计；面积由后台将云端正类计数乘以已声明的 100 m² 像元面积换算，没有在本地读取或重新统计遥感栅格。后台 `parse_regional_stats` 已读取这次真实 GeoJSON，核对任务边界和网格后成功接收。

成果固定保存在 [data/quality/yuelai_oge_native_v5/](../../data/quality/yuelai_oge_native_v5/README.md)：原始统计 GeoJSON、成功任务日志和 `backend_stats.json`。OGE 平台输出位于“我的资源 → 批处理结果 → HGZ_YUELAI_NATIVE_V5_COUNTS.geojson”，固定脚本为“我的资源 → 代码脚本 → hgz_yuelai_full_coverage_counts_v5.py”。

本次 74.819 km² 对应 NDVI>0.25 的植被候选范围，完成的是真实灌区边界的云端统计链路；尚未单独发布悦来微服务、接入网页或生成需水结果。已有江夏服务不受影响。
