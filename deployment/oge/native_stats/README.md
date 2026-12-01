# 江夏 V3 OGE 原生统计微服务

## 发布与验证状态

- 开发中心已保存 `jiangxia_candidate_stats_v3.py`，位于“我的资源 → 代码脚本”。
- 在该脚本右侧“⋯ → 发布为服务”选择“个人服务”，服务名为
  `jiangxia_candidate_stats_v3`，确认参数为 `augustCoverageID` 和
  `octoberCoverageID`。发布不等于运行；首次真实验证从业务后台发起，不再另跑一次在线自测。
- 此前批处理 `task_2026_11_28_23_56_22` 输出单要素 GeoJSON，结果为
  37 个正类像元、3,700 平方米。该任务是比较基准，不是微服务调用证明。
- 2026-11-29 已确认发布成功：OGE「个人中心 → 我的服务管理」显示
  `jiangxia_candidate_stats_v3` 为「运行中」。发布表单识别出两个字符串场景参数，
  但将服务输出标为 `Coverage`。
- 从 FastAPI 后台发起一次真实调用，收到 HTTP 200，但 OGE 业务码为
  `40003`（`token过期或异常`），`data` 为 `null`。没有返回正类像元数或面积，
  尚未验证鉴权通过后服务回传的结果格式。本机检查发现第二项误填了 AppKey。
  联调脚本增加本机拦截，避免用 AppKey 作为令牌再次请求 OGE。
  本轮未重试，未调用 DeepLabV3+。
- 后续已从 Edge 的 OGE 同域请求取得实际 `Authorization` 并仅更新本机令牌，保留 AppKey。
  新一轮只发起一次个人服务 POST，仍收到 `40003`、`data: null`。
  使用同一令牌从后台发起只读的 OGE `getUser` 查询也收到 `40003`；
  同时 Edge 仍可打开服务列表。尚不能区分令牌失效与浏览器/后台鉴权条件差异。
  未获得像元数与面积，也未调用 DeepLabV3+。
- 网页核对：Edge 中 OGE 自身的只读账号请求返回业务码 `20000`。
  上次从可访问性文本取得的令牌只有两段，缺 JWT 签名，不能用于后台鉴权，
  不应将此前的 `40003` 当作浏览器会话过期。联调脚本已增加本机校验。
- 个人服务详情所列正式入口为
  `POST https://api.openge.org.cn/gateway/management/gp-service/process/jiangxia_candidate_stats_v3/api`。
  OGE 自有工具箱则走同域 `POST /api/management/gp-service/process/jiangxia_candidate_stats_v3/page`，
  成功时返回业务码 `20000` 和 `data.processId`，不是直接返回统计值；
  任务中心查询使用 `/api/asset/algorithm-processing-result/search`。
  网页端单次验证任务：`JX1K_V3_frontend_check_20261129`，
  `processId: job-63be8da3-4b28-4aa3-90d7-6d684dddecde`。
- 该任务于 23:15:07 开始、23:17:01 完成（1 分 54 秒）。网页「浏览处理结果」
  读取 `GET /api/computation-api/process/{processId}`，返回业务码 `20000`，
  结果记录 `17133` 的 `resultStatus` 和 `resultFileStatus` 均为 `1`，
  但 `jsonResult`、`bandStats`、`vectorTms` 为 `null`，没有返回两个统计字段。
  工具箱成果记录名为 `JX1K_V3_frontend_check_20261129.tif`；
  同一记录的下载请求 `/api/asset/algorithm-processing-result/download?id=17133`
  返回 HTTP 500。个人中心的任务记录也明确标注 `format: tif`、`resultMode: fileAndService`；
  批处理下载入口返回 `20001/暂无数据`。因此只验证了网页鉴权、提交和异步状态，
  不得将上次独立 GeoJSON 的数值作为本次回包。

## 已跑通：按批处理记录从 OGE 自动读取 GeoJSON

`GET /api/v1/oge/candidate-stats/jiangxia/verified-batch`
使用服务端预先配置的批处理成果引用，从 OGE 批处理下载接口读取该文件的响应体，
解析单要素 `FeatureCollection`，校验单元、像元数量及面积的一致性，再返回业务 JSON。
不读本地 GeoJSON/TIF，不启动新计算，也不隐式替代实时调用接口。

- 实测：FastAPI 返回 HTTP 200，`positive_pixels: 37`、`candidate_area_m2: 3700.0`，
  同时返回 `result_mode: verified_batch` 及 `batch_task_name: task_2026_11_28_23_56_22`。
  数据是先前明确选择 GEOJSON 导出的真实云端成果，不是工具箱任务的回包。
- 本机已配置私有的 `~/.config/oge-main/jiangxia-verified-batch.json`，只存批处理引用，
  不存统计值。其他环境通过 `OGE_JIANGXIA_BATCH_RESULT_ID`、
  `OGE_JIANGXIA_BATCH_USER_UUID`、`OGE_JIANGXIA_BATCH_TASK_NAME` 配置；三者均需设置。
  不把这些内部标识嵌入前端。
- 若 OGE 返回无数据、非矢量文件或统计字段不完整，则返回错误，不填默认面积。
  将来要支持新任务全自动，仍需验证个人服务可申请 GeoJSON/JSON 输出，或验证一个官方支持的批处理提交接口可显式指定 GEOJSON。

## 后台接入

业务接口：`POST /api/v1/oge/candidate-stats/jiangxia`，无请求体；调用方携带
OGE 会话的 `Authorization: Bearer <token>`。将已有开放平台应用的
`OGE_APP_KEY` 注入后台运行环境，不要提交到 Git 或放到前端。
`OGE_NATIVE_STATS_SERVICE` 默认是上面的服务名。

### 本机单次联调

从 OGE 开放平台的“应用管理”取已授权应用的 AppKey；用同一账户登录
OGE 后，在浏览器开发者工具的“网络”页查看发往 `https://openge.org.cn`
的已认证 API 请求，从请求头复制 `Authorization`。不要复制 Cookie，
不要将任一凭据发到聊天、写入终端命令参数或提交到仓库。

在 macOS Terminal 运行：

```sh
cd "/Users/j/Documents/科研/oge/oge-main"
.venv/bin/python deployment/oge/native_stats/smoke.py configure
```

两项输入均不回显。配置写至 `~/.config/oge-main/jiangxia-smoke.json`
（仓库外、权限 `0600`，明文，仅供本机联调），此步骤不会发起云端任务。
确认服务已发布后，联调人员执行 `.venv/bin/python deployment/oge/native_stats/smoke.py run`；
它经真实 FastAPI 路由请求 OGE 一次，不打 mock，不读旧成果。
会话过期时需重新配置；联调用完应移除本机凭据文件。
已有 AppKey 时，可运行同一脚本的 `refresh-token` 子命令，只更新会话令牌。

后台通过 HTTPS 调用 OGE 个人微服务，只传入约定的两景 Sentinel-2 L2A ID；
允许直接 JSON 字段或带单要素的 GeoJSON。它不读取本地栅格或旧导出结果。
若上线后 OGE 仅返回任务编号、图层 ID 或下载地址，须按实际响应补齐自动取结果
流程；现有接口会明确报 `OGE_STATS_RESULT_NOT_RETURNED`，不会把提交成功当成计算成功。

返回字段为 `unit_id`、`positive_pixels`、`candidate_area_m2`、`source`、
`mask_version` 和 `candidate_type`。输出是季节性植被候选区统计，
不能直接作为确认后的水稻种植面积。与 DeepLabV3+ 无依赖关系。
