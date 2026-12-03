# 已保存任务如何从 Web 调用 OGE

## 当前架构

网页通过 `/api/v1` 请求 FastAPI 业务后台，后台通过 HTTPS 调用 OGE 个人微服务。遥感影像读取、NDVI 提取和像元统计在 OGE 执行；后台负责任务记录、计数面积换算、参考需水计算和版本保存；网页负责配置、查询与展示。

```mermaid
sequenceDiagram
    participant U as Web 网页
    participant B as 业务后台
    participant D as PostgreSQL/PostGIS
    participant O as OGE 个人微服务
    U->>B: 保存任务范围、日期与定额
    B->>D: 保存任务及版本
    U->>B: 提交任务编号与预期版本
    B->>D: 核验并保存输入快照、运行操作
    B-->>U: HTTP 202，返回业务操作编号
    B->>O: 带私有鉴权调用已发布服务
    O-->>B: processId（OGE 任务号）
    B->>D: 将任务号关联到原业务操作
    loop 等待同一任务完成
        U->>B: 查询这条任务的运行状态
        B->>O: 按原 processId 查询结果
    end
    O-->>B: 统计成果记录与 GeoJSON
    B->>D: 同一事务保存面积、需水、成果版本及完成状态
    U->>B: 查询本任务成果
    B-->>U: 面积、定额、需水及历史版本
```

这里有两种任务号：网页首先取得我们自己的 `operation_id`；OGE 接受计算后返回 `process_id`。一个已保存任务还具有 `draft_id` 和任务 `revision`。成果自己的 `revision` 独立递增，避免把“任务配置第几版”和“成果第几版”混在一起。

## 实际请求与返回

### 网页提交给业务后台

`POST /api/v1/oge/assessments/yuelai-v5/runs`

请求头使用 `Idempotency-Key`，用于识别同一次提交；请求体只传已保存任务的身份：

```json
{
  "draft_id": "draft_e9e1210bf95844f3b414a5e40be721f7",
  "expected_revision": 1
}
```

后台从数据库读取实际边界和定额，不采用页面另传的面积或需水数值。提交前核对任务版本、固定悦来边界、2025 年单季稻整季、分析时段包含 2025-08-25，以及对应江苏定额记录。

### 业务后台提交给 OGE

`POST https://openge.org.cn/api/management/gp-service/process/yuelai_candidate_stats_v5/api`

```json
{
  "coverageID": "T51SUR_20250825T023611",
  "ndviThreshold": 0.25
}
```

后台附带 `Authorization: Bearer <私有会话令牌>` 与 `appKey: <私有应用密钥>`。凭据从服务端环境或仓库外的私有配置读取，不返回网页，也不写入运行快照、源码和文档。Vite 开发时代理本地 `/api`，容器中由应用提供同源接口；当前调用 OGE 的这一段由业务后台直接发起，不经浏览器跨域直连。

返回中的 `processId` 是运行凭证，不能把 HTTP 200 当作遥感计算已经完成。后台记录该号码，再查询 `GET /api/computation-api/process/{processId}`。网页每约 4 秒查询本项目后台，后台计算 Worker 每约 6 秒查询 OGE；这些是状态查询，不是重新提交遥感任务。

### 从同一任务取回成果

OGE 完成后提供该任务的结果记录 ID。后台核对 `recordId` 与本次 `processId`，再调用：

`GET https://openge.org.cn/api/asset/algorithm-processing-result/download?id=<本次结果记录ID>`

取得 JSON/GeoJSON 中的正类像元数、有效观测数、影像与边界标识，并检查来源一致性。当前服务没有本地栅格处理环节，后台只将 OGE 统计的正类像元数乘 100 m² 换算为面积，再转为亩。

参考需水采用本次保存任务中的定额：`面积（亩）× 定额（m³/亩）`。修改定额时沿用原云端面积，追加成果版本，不再次运行 OGE。

## 本轮新增的任务关联

- `GET /configuration?draft_id=...`：读取该已保存任务的名称、版本与适用定额。
- `GET /runs/latest?draft_id=...`：查询该任务自己的最近运行。
- `GET /task-runs`：供任务列表和总览恢复各任务的运行状态。
- `GET ?draft_id=...`、`GET /versions?draft_id=...`：分别查询本任务当前成果和历史成果。
- `PATCH ?draft_id=...`：在本任务下修改定额并生成新成果版本。

以上路径均接在 `/api/v1/oge/assessments/yuelai-v5` 后。省略任务参数时保留原有固定样区入口及三版历史数据。

每个任务采用独立成果编号。提交时固定任务配置快照；计算结束即使任务后续已被编辑，成果仍关联启动时的任务版本和定额。两条任务不会互相覆盖结果。成果、审计、版本头和运行成功状态在同一数据库事务内提交，事务失败保留旧版成果。

同一个提交编号不重复发任务，同一条任务运行中也不再建立第二次计算。若提交连接中断、无法确认 OGE 是否已经创建任务，先保留该操作供核查，阻止直接重复提交。

## 当前服务支持范围

这版 OGE 服务在脚本中固定了完整悦来边界，调用参数为影像编号和阈值。任意绘制的边界尚未作为参数传入该服务；页面保存其他范围不等于当前服务支持执行该范围。本轮接通的是悦来真实固定范围，后续扩展区域需同时扩展 OGE 服务的输入并验证，而不是仅修改前端文本。

关闭网页后任务由后台继续处理。后台现在增加持久化扫描与任务号续查：重启后自动发现未完成记录，按原 processId 查询，处理锁防止多个进程重复执行。尚未存下任务号的不确定提交保留待核对，不自动重发。实际强制重启测试、网页重连逻辑及验证范围见 [任务重启恢复](oge-task-restart-recovery.md)。

## 验证记录

针对性验证包括原有 7 项悦来测试和新增 PostGIS 回滚测试：独立任务结果隔离、启动时定额、提交幂等、过期任务版本拒绝、反馈版本并发检查和历史来源保留。集成测试的 OGE 网络被替换，不消耗云端额度；真实网页运行另外记录。

本轮已从网页保存任务 `draft_e9e1210bf95844f3b414a5e40be721f7` 第 1 版，所选整季定额 400 m³/亩；提交得到后台操作 `oge_yl_d33dd82d4b4c7f3ed628ac9eb3309de5` 和 OGE 任务 `job-e4eff60a-b522-4213-97f1-cded4f698c08`。新任务已成功返回正类 748,190 像元，自动生成 112,228.5 亩和 44,891,400 m³ 需水。随后在网页将定额改为 460 生成第 2 版（51,625,110 m³），再恢复 400 生成当前第 3 版，所有版本共用本次任务的面积。

从任务列表和系统总览均能进入本任务成果，历史回看和刷新恢复已验证。原全局样区的 460 定额和三版历史保持不变。后端完成后重启的成果读取也单独核对，未以此替代运行中重启恢复验证。本轮云端计算只提交 1 次；8 项聚焦测试、TypeScript 检查与生产构建均通过。

[本轮完整记录](../../data/catalog/yuelai_saved_task_execution_2026-12-03.json) 与 [证据目录](../../data/quality/yuelai_saved_task_run_2026-12-03/README.md) 保存了真实输入、OGE 输出和成果快照，不作为网页预置结果。

调用依据：[OGE 发布契约与实测](yuelai-service-publication-reference.md)、[已发布服务源稿](../../deployment/oge/yuelai_native/yuelai_candidate_stats_v5.py)、[后端任务入口](../../src/oge_main/api/routes/yuelai_assessments.py)、[OGE 调用适配器](../../src/oge_main/infrastructure/oge_yuelai.py)。
