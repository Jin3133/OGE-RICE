# 已有灌区资料的 OGE 接入准备

记录日期：2026-12-02。

## 本轮决定

优先复用已有灌区。以悦来灌区作为首个完整业务对象，常乐作为后续扩展。计算分块在灌区内部组织，结果最终按灌区及已有管理单元汇总。暂不安排队友分工。

已有灌区资料承担不同作用：配准轮廓提供分析范围，自有 RGB 提供高分辨率空间参考及后续模型输入，历史标签提供训练与对照资料。OGE 平台影像需按灌区所在位置重新检索，完成在线提取、空间统计及参考需水计算。

## 实际找到的资料

| 灌区 | 影像与标签 | 地理参考 | 本轮处理 |
| --- | --- | --- | --- |
| 悦来 | 8056×9111 RGB，294 个 LabelMe 多边形及标签掩膜 | 六点配准、WGS84 分析边界、UTM 51N 整图 | 生成 OGE 接入包 |
| 常乐 | 7038×5578 RGB，262 个多边形及标签掩膜 | 已有像素轮廓，未找到配准整图 | 登记，待衔接配准 |
| 塘田 | 6154×7821 RGB，312 个多边形 | 未找到配准成果 | 登记，待衔接配准 |
| 宝应临城 | 10321×6875 RGB，755 个多边形 | 未找到配准成果 | 登记，待衔接配准 |

原始目录为 `/Users/j/Documents/data/rice-数据10.14/`。本轮实际找到这四处，未将早先提到但未找到的其他灌区列为已到位资产。详细清单见 [灌区资产目录](../../data/catalog/irrigation_asset_inventory_2026-12-02.csv)。

## 悦来接入包

本地位置：`/Users/j/Documents/科研/oge/oge-main-merge/outputs/oge-inputs/yuelai-v1/`。

```text
yuelai-v1/
  README.md
  00_catalog/
    asset-manifest.json
    upload-index.csv
    georeferencing-fit.json
    haimen-rice-parameters.json
    prior-local-model-run.json
  10_boundaries/
    hgz_yuelai_analysis_boundary_v1_wgs84.geojson
    hgz_yuelai_analysis_boundary_v1_utm51n.geojson
  20_reference/
    hgz_yuelai_annotation_v1.tif
    hgz_yuelai_valid_footprint_v1.tif
  30_imagery/
    hgz_yuelai_rgb_v1.tif
```

八项资产合计 87,129,786 字节，清单与说明文件另计。Manifest 保存来源、SHA256、栅格元数据及建议的平台文件名。平台资源 ID 仍为空，状态为本地已准备，不能当作已上传清单。

## 版本核对

使用原项目 `oge-main/data/derived/georeferencing/yuelai/business-draft-fit-response.json` 的六点仿射，与 `data/derived/business-cycle/yuelai-v1/management-unit.geojson` 一致。RGB、人工掩膜与有效覆盖掩膜均为 8056×9111、EPSG:32651，仿射变换一致。

同目录的旧 `fit-response.json` 是八点版，参数与当前整图不同；本包没有混用该版本。报告中的约 2.02 米是拟合残差，原始记录随包保存。本轮未重新计算配准。

已有文件中的业务 ID 含有 2024，但原 PNG 和 LabelMe 没有真实采集日期记录，接入清单将采集日期保留为空。之后检索到的平台影像使用自己的真实日期。RGB 没有近红外波段，NDVI 等分析由新选平台影像承担。

边界来自已配准影像足迹，作为本次灌区分析范围。人工标签属于历史参考数据，旧本地模型结果仅保存来源清单，没有标为本轮云端计算结果。

## 官方材料与既有经验

依据为本地官方《OGE创新应用大赛培训ppt-脚本编辑培训.pptx》：

- 第 8 页：开发资源面板、个人数据上传。
- 第 14 页：`getCoverageCollection(productID, datetime, bbox, cloudCoverMax)`；示例日期为逗号分隔的起止字符串，范围为 `[west, south, east, north]`。
- 第 15 页：个人 GeoTIFF 使用 `service.getCoverage("myData/文件.tif")`，矢量使用 `service.getFeatureCollection("myData/文件.geojson")`；也可用 `Geometry.Polygon` 构造几何。
- 第 25 页：参数块生成服务接口，实体类型参数使用资源 ID。

上述路径是官方示例格式，上传后的实际名称与调用引用要在资源列表核对。既有实测只证明个人矢量可读取，不能据此推断任意整区裁剪稳定；见 [平台试验记录](../experiment-log.md)。既有江夏 `T50RKU` 影像不覆盖悦来，V6 固定的 EPSG:32650 也要随南通区域改为合适投影。

## 下一次平台操作

1. 上传本包 WGS84 分析边界至个人矢量资源，登记实际资源名、ID 与读取结果。
2. 按悦来范围和分析时期检索 Sentinel-2，登记可访问的产品、采集日期、云量和 coverageID。
3. 检查影像覆盖后，在悦来灌区内部组织计算分块。裁剪时使用灌区实际轮廓，分块结果再汇总回完整灌区。
4. 按需要上传已有 RGB GeoTIFF，核对个人栅格引用及波段元数据；标签与有效覆盖按用途接入。
5. 以已跑通的 V6 算子链另建服务版本，完成适用于悦来的提取、面积统计及云端参考需水。使用任务选中的海门适用定额及其整季或阶段口径。

本轮运行了接入包生成工具，核对复制文件校验值、栅格尺寸、坐标参考、仿射变换及边界版本。没有启动新推理或 OGE 计算，也没有修改现有任务结果。浏览器连接请求超时，尚未完成上传。

## 登录后上传尝试

用户确认登录后，已通过 Microsoft Edge 原生窗口成功连接平台，页面显示 Jin。浏览器扩展通道不可用时可复用 `cua.getApp("Microsoft Edge")`，无需据此判断用户未登录。

已分别打开个人中心上传数据、开发中心个人矢量资源上传，选择本包 27,379 字节的 WGS84 GeoJSON，提交资源名 `hgz_yuelai_analysis_boundary_v1_wgs84`。两个入口均在同一重名检查接口失败：

```text
/api/asset/myData/checkDuplicate?assetType=myData&assetName=hgz_yuelai_analysis_boundary_v1_wgs84
HTTP 503 Service Unavailable
```

个人数据列表请求也观察到 HTTP 503，因此页面“暂无数据”不能作为旧资源已丢失的判断依据。两处报错均由 Edge DevTools Network 界面核对，截图已显示在对话中。未获取或输出认证请求头。

本次没有获得成功上传响应或资源 ID，没有启动新计算；接入包原快照保持不变。结构化记录见 [上传尝试记录](../../data/catalog/yuelai_oge_upload_attempt_2026-12-02.json)。官方材料没有给出独立备用上传接口。恢复后继续此文件上传；官方支持的坐标构造几何可作为独立处理路线，但不能将其写成“已上传个人资源”。

### 2026-12-03 重试

在 Edge 新开 OGE 开发中心，确认 Jin 登录状态后，重新选择相同 WGS84 边界并提交一次。资源重名检查仍返回 `503 Service Unavailable`，Network 显示请求耗时约 321 ms。未获得资源 ID，未启动新云端任务。截图已在对话展示，结构化记录见 [12 月 3 日重试](../../data/catalog/yuelai_oge_upload_attempt_2026-12-03.json)。

下一项排查可以由另一设备或网络查看“我的数据”列表，以区分当前访问路径问题与平台资源服务问题。无需重新处理边界或重复提交大影像。已有官方几何坐标构造路线可用于后续独立推进云端分析，实际上传恢复后仍需补充资源登记。

## 再生成

```bash
cd /Users/j/Documents/科研/oge/oge-main-merge
/Users/j/Documents/科研/oge/oge-main/.venv/bin/python tools/prepare_oge_irrigation_bundle.py \
  --source-project /Users/j/Documents/科研/oge/oge-main \
  --output /另一个新目录/yuelai-v2
```

工具要求新输出目录，保留原始资料与已有接入包。
