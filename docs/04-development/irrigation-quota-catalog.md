# 水稻灌溉定额资源库

首版日期：2026-12-01。数据在 `data/reference/agronomy/rice-irrigation-quotas-v1.json`，后端查询接口为 `GET /api/v1/agronomy/irrigation-quotas`。资源不依赖 OGE 额度，不需要改数据库结构。修改版本文件后重启 API 进程，加载新的库版本；已经保存的测算保留原定额和值。

## 首版覆盖

| 数据源 | 已录范围 | 可用情况 |
| --- | --- | --- |
| [湖北 DB42/T 1528.1—2019](https://slt.hubei.gov.cn/fbjd/xxgkml/qtzdgknr/hybz/202011/P020201112415449601917.pdf)，表 5、表 A.1 | 江汉平原Ⅶ区（含江夏），早/中/晚稻 × 淹灌/浅灌适蓄/间歇 × P50/P75/P85/P90 | 36 条整季净灌溉定额；供该标准有效期内的任务使用 |
| [湖北 DB42/T 1528—2026](https://std.samr.gov.cn/db/search/stdDBDetailedCNF?id=4C5221104D07279CE06397BE0A0A4596) | 2026-04-13 起取代 2019 版 | 已入库版本和官方出处；新版数值待核对，不使用已失效的 2019 版补位 |
| [江苏苏水节〔2025〕2号](https://jswater.jiangsu.gov.cn/module/download/downfile.jsp?classid=0&filename=5deb443a47ff4aef883660ce94a26b70.pdf#page=68)，附件 5 表 1 | 通南沿江平原区，P50/P90 通用值、管道输水先进值 | 4 条种植季记录。以原始 PDF 的 m³/hm² 为准；如 P50 通用值 6,900 m³/hm² 即 460 m³/亩。原表仅列水稻，未细分早中晚稻；不自动套用到三类稻季，也不自行认定净/毛。记录依据的是该通知附件，不把其生效日期写成另一个地方标准的日期 |
| 湖南、江西、浙江 | [湖南 DB43/T 388.1—2025](https://std.samr.gov.cn/db/search/stdDBDetailed?id=362A11FBEBB4D663E06397BE0A0A0053)、[江西 DB36/T 619—2024](https://std.samr.gov.cn/db/search/stdDBDetailedCNF?id=15A49251EA997407E06397BE0A0AF60A)、[浙江 DB33/T 769—2022](https://std.samr.gov.cn/db/search/stdDBDetailedCNF?id=EAE0B3C7F0110384E05397BE0A0A4086) | 建立官方来源索引，数值尚未录入 |

未录入的省份或阶段不返回默认数值。来源索引不代表数值已审定。扩库时保留原始文件、表号、原单位、适用分区和生效区间，独立复核后再录数值。省级代码用于检索；真正选用时还需匹配省内分区、稻季、灌溉方式和保证率，有净/毛口径的按原表存。

## 查询与使用

- 2025 年江夏当前任务的组成：`province_code=42&analysis_date=2025-08-16&zone_code=jianghan_plain&season=middle_rice&method=flooding&assurance_pct=50`。返回唯一的整季 325 m³/亩；重新计算使用该记录 ID 和数值写入新快照。
- 阶段定额必须传 `scope=stage&stage_code=heading_flowering` 等条件。原表没有该阶段的总灌溉定额时返回空列表。单次灌水深度、田间水层控制值、按天平均分摊的整季量都不注册为阶段定额。
- 页面直接展示遥感估算种植面积和整季/阶段参考需水。阶段任务按所选作物的定额使用遥感面积，不要求额外的作物确认图或人工测量；现有江夏业务界面固定中稻口径。定额链接和任务记录按需展开。结果的原始 GeoJSON 和历史快照不改；业务展示不会写入新 OGE 任务。
