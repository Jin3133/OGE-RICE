# 分区成果后台接口（2026-12-10）

新增独立空间业务资源，保留原悦来全区成果及其历史版本。核心需水、面积换算和关注分级继续调用 OGE `irrigation_business_v3`，后台不进行栅格统计或本地需水计算。

## 数据与接口

- 统计来源：`data/catalog/yuelai_spatial_workspace_manifest.json`。每个分析分区必须有可追溯 OGE 任务、有效正类/观测像元数及 WGS84 几何。
- `GET /api/v1/spatial-workspace/current`：当前结果、完整可选分析分区、选中范围、指标、等级、mask和来源。`?revision=N`读取历史。
- `POST /api/v1/spatial-workspace/runs`：请求 `{quota_record_id, unit_ids?}`，以 Idempotency-Key 去重。默认全部真实分析分区，可选择非空子集；传入未知或重复编号时返回明确错误。
- `GET /api/v1/spatial-workspace/operations/{id}`：读取并继续查询原 OGE 任务。
- `GET /api/v1/spatial-workspace/mask`：先核对本地原始平台成果缓存的 SHA256，通过 FileResponse 供浏览器按 Range读取；缓存缺失时原样转发 OGE 下载，不处理栅格。`mask.tif`为同一接口别名。

## 持久化与恢复

使用独立 operation_type `spatial_workspace_business`、资源头 `spatial_workspace/yuelai-spatial-v1` 和不可变成果快照。原全区 `yuelai-v5` 不被改写。提交前先保存请求及 durable marker，取得过程号后立即提交数据库。已有任务号只续查；开始提交但未保存过程号时不自动重新 POST。

任务完成时，成果、版本头和成功状态在同一事务保存；随后向 `data/derived/spatial-workspace/yuelai-v1/verified-workspace.json` 导出交付副本。文件写入失败不撤销已成功数据库事务。新环境可读取已核验副本，普通用户不需要配置 OGE。

页面轮询 GET 会继续已有的 queued/running 操作，后台重启后仍能继续原任务，不会因查询创建新分析。用户修改定额或分析分区必须显式 POST。

## 表达

`available_units`保留完整源分析分区供选择；`units`只包含当前已纳入云端计算的范围，不把未计算分区需水置零。掩膜是全悦来种植分布背景，分区指标对应所选范围。source和calculation分别记录遥感统计任务及业务任务。

目前分析单元按规则空间网格组织，称“分析分区”，不冒称实际灌片。新成果未产生时只显示已完成全区历史摘要，不填造分区值。

## 验证

9项聚焦单元检查通过：非法像元/重复编号拒绝、真实源内子集选择、保存云端值不本地重算、交付副本来源哈希匹配、未知范围拒绝、mask不假设NoData、不同源结果拒绝及原始掩膜缓存无鉴权Range读取和数据库故障明确503响应。真实OGE分区调用另记云端执行证据；本地SDK替身测试不计为远端成功。

若分区计数经 OGE 正规化脚本形成，source同时保留统计来源过程号和原始栅格统计过程号 raster_source_process_id；后台不自行补差值。

## 首次真实分区业务验收

全部四个分析分区、400 m³/亩请求已真实完成，空间资源第 1 版：

- 操作号：`oge_spatial_6b2c3884ff3969c8f2d6b99d6a2348cd`。
- OGE 业务任务：`job-70efe84c-fe31-48af-8a34-7a382c40981e`。
- 云端返回四区合计 112,228.5 亩、44,891,400 m³，两个高关注分区。
- `verified-workspace.json` 已导出，原全区 `yuelai-v5` 第 4 版保持原样。
- 真实缓存掩膜 Range 请求返回 HTTP 206、`bytes 0-7/2625536`，客户端未提供 OGE 账号或令牌。

后台只 POST 一次；后续读取操作和当前成果只续查该任务。执行证据见 `data/catalog/spatial_workspace_business_execution_2026-12-10.json`，快照及 Range 结果见 `data/quality/spatial_workspace_business_2026-12-10/`。随后由主进程使用真实浏览器改为 460 定额验收下一版，本段记录保留首次400结果。
