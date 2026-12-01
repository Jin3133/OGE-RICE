# 分析范围与农艺推荐的数据出处

分析任务的空间推荐将用户提供的 WGS 84 几何与本地行政参考边界做全范围覆盖匹配。跨省或无法确定唯一归属时，返回空省份并允许手动选择。仅在已建立来源关联的江夏区和海门区范围内，推荐相应灌溉分区与地区作物历。行政参考边界用于定位与选择分析范围，版本与正式灌片分开管理。

| 数据 | 来源及处理 |
| --- | --- |
| 省级参考边界 | geoBoundaries gbOpen CHN ADM1，`CHN-ADM1-43563684`，2019 年公开领域数据。原始文件使用上游简化版本，保留原有几何，仅补充省份代码和中文名称。 |
| 江夏区、海门区行政参考范围 | geoBoundaries gbOpen CHN ADM3，`CHN-ADM3-62558664`，2017 年简化参考边界。上游海门要素名为 `Haimen City`，显示采用现有业务区划名称“南通市海门区”。边界年份不变。 |
| 江夏灌溉分区 | 湖北水稻灌溉定额 DB42/T 1528.1—2019 表 A.1，江夏区属江汉平原区（Ⅶ区）。 |
| 海门灌溉分区和作物历 | 江苏农业用水定额与南通市农业农村局区域农情，来源及适用范围见 `data/reference/agronomy/haimen-rice-v1.json`。 |
| 江夏中稻作物历 | 叶佩等，《湖北中稻抽穗开花期高温热害风险分析及区划》，中国农学通报 2022 年，第 38 卷第 8 期，表 1。江夏农气站的多年抽穗开花参考窗口为 8 月 3 日至 8 月 23 日。本次只收录这一阶段。 |

省级和县区数据各自存放为可独立下载的 GeoJSON FeatureCollection。数据文件中记录了上游固定版本链接、年份、具体许可与原始要素 ID。江夏和海门县区数据由 **geoBoundaries、Lee Beryman、© OpenStreetMap contributors** 提供。提取并添加属性后的县区数据文件 `data/reference/agronomy/scope-districts-v1.json` 按 [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/) 提供。上游 [OpenStreetMap 数据署名及许可](https://www.openstreetmap.org/copyright) 与 [geoBoundaries 使用说明](https://www.geoboundaries.org/) 可查。

日期推荐使用两个端点。仅在完整日期区间落入同一阶段窗口时推荐该阶段。跨阶段时列出重叠窗口，保留用户选项。不依据作物历生成灌溉定额。

- [江夏中稻作物历论文及表 1](https://www.casb.org.cn/CN/10.11924/j.issn.1000-6850.casb2021-0345)
- [湖北灌溉用水定额](https://slt.hubei.gov.cn/fbjd/xxgkml/qtzdgknr/hybz/202011/P020201112415449601917.pdf)
