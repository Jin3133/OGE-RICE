# 悦来灌区 OGE 微服务与需水闭环

## 本轮目标与当前状态

本轮将已经成功的悦来 V5 全边界统计发布为独立个人微服务，再由网页新任务调用、自动取回本次像元数、计算种植季参考需水并保存成果版本。旧江夏服务和全部历史源文件保留。

当前后台和网页已实现并启动；OGE 服务源稿已在开发中心另存。发布表单自动推断 Coverage，与实际矢量输出不符，因此取消该次表单，待通过官方发布接口显式设置 FeatureCollection 后再验证。尚未从网页启动本轮新的云端任务。本机私有会话令牌已过期，正在等待刷新；不能把上一轮批处理数据当作本轮微服务结果。

## 固定输入与成果

- 服务名称：`yuelai_candidate_stats_v5`，个人服务。
- 服务源稿：`deployment/oge/yuelai_native/yuelai_candidate_stats_v5.py`。
- 输入：`coverageID=T51SUR_20250825T023611`，`ndviThreshold=0.25`。
- 边界：`HGZ_YUELAI`，`yuelai-affine-6gcp-v1`；完整固定边界内按 EPSG:32651、10 m 网格统计。
- 输出：单要素 FeatureCollection，属性包含正类数、有效观测数、尺度、波段有效数量、影像与边界版本。后台只换算云端像元计数，不处理本地遥感栅格。
- 来源选择依据：[两景覆盖诊断](../../data/quality/yuelai_scene_coverage_2026-12-03/preview_coverage_diagnosis.md)。

## 发布方式

遵循 [当前官方前端发布契约](yuelai-service-publication-reference.md)。`analyzeScript` 的原始参数与输入定义保留，仅显式将输出定义的 `dataType` 设置为 `FeatureCollection`，避免生成 TIF。发布后读回服务详情，核对声明与源码；发布本身不启动遥感计算。

在已配置私有鉴权的本机环境执行：

```sh
PYTHONPATH=src OGE_YUELAI_LIVE_ENABLED=1 .venv/bin/python deployment/oge/yuelai_native/publish_service.py --publish
```

此处 `.venv` 为运行项目的 Python 环境。令牌仅保存在环境变量或仓库外的 `~/.config/oge-main/jiangxia-smoke.json`（0600），不写前端或提交到 Git。发布脚本先查同名服务，存在时只读回验证，不重复创建。

## 后台接口

统一前缀：`/api/v1/oge/assessments/yuelai-v5`。

| 方法与路径 | 作用 |
| --- | --- |
| GET `/configuration` | 返回完整 WGS84 边界、默认影像、默认整季定额及选项；首次运行前即可上图 |
| GET 前缀本身 | 查询当前真实成果；尚未取得微服务结果时返回 null |
| POST `/runs` | 创建一次真实 OGE 任务；无请求体，携带 `Idempotency-Key`，返回业务 operation |
| GET `/runs/latest` | 返回启用状态及最新操作、OGE processId、成果版本或错误 |
| GET `/versions` | 查询不可变历史成果 |
| PATCH 前缀本身 | 修改适用定额，沿用同一云端面积重算需水并追加版本 |

定额反馈请求示例：

```json
{
  "expected_revision": 1,
  "quota_record_id": "jiangsu-sushuijie-2025-2.tongnan_yangtze_plain.rice.advanced.p50",
  "reviewed_by": "灌区管理人员",
  "reason": "按适用的先进定额更新种植季参考需水"
}
```

选项实际 ID 以 `/configuration` 的 `quota_options` 为准。`expected_revision` 防止覆盖其他人更新。新任务使用幂等键及同样区运行锁，提交不会自动重试；取回结果后，来源、需水、成果版本、审计和任务成功状态在同一数据库事务写入。失败不替换已有成果。

## 需水口径

自动匹配江苏通南沿江平原区水稻整季定额，默认常规定额 P50 为 460 m³/亩，也提供同区已整理的 400、580、510 m³/亩选项。

需水按 `云端正类面积(m²) × 3/2000 × 适用定额(m³/亩)` 计算。展示名称为“种植季参考需水量”，不把整季定额写成某个生育阶段定额。以此前已成功的 74,819,000 m² 为算式核对基准：460 对应 51,625,110 m³；400 对应 44,891,400 m³。此算式基准不导入当前成果，当前成果须来自本轮新微服务任务。

## 网页与持久化

分析任务、成果研判、系统总览均接入悦来结果；配置和地图取后台固定边界。网页发起任务后查询后台状态，取得新版本后更新面积、需水和结果列表。定额反馈生成新版本并可查询历史、导出 JSON。刷新页面通过后台恢复最新任务和成果，云端面积不存为临时浏览器默认值。

本机运行时端口：后台 `127.0.0.1:8000`，网页 `127.0.0.1:5173`，开发 PostGIS `127.0.0.1:55432`。Vite 本地代理设置 `OGE_WEB_API_TARGET=http://127.0.0.1:8000`。容器构建与源码包已纳入固定悦来边界，Compose 可设置 `OGE_YUELAI_LIVE_ENABLED=1`，凭据通过私有环境注入。

## 已完成的检查

- 后台 7 项聚焦测试通过：真实 V5 载荷解析、默认定额、400 定额重算、同任务结果提取及来源校验。
- 前端 TypeScript 检查与 Vite 生产构建通过。
- 实际 PostGIS 已完成迁移并登记固定悦来参考边界，配置接口与网页代理返回正常。
- 尚待实际发布、网页新任务、同任务面积入库、需水更新及反馈版本的端到端记录。
