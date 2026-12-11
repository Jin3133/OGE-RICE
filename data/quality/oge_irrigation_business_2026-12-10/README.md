# 需水与分级 OGE 实测证据（2026-12-10）

本目录保存真实平台结果及运行后端的接口快照，不是离线响应替身。

- `before-current.json`、`before-run.json`：切换前的全局悦来成果及任务状态。
- `v3-general-process-status.json`、`v3-general-cloud-result.geojson`：460 m³/亩任务状态与原始平台文件。
- `backend-feedback-request.json`、`backend-feedback-operation.json`：400 m³/亩后台反馈请求及首次返回的操作号。
- `v3-advanced-process-status.json`、`v3-advanced-cloud-result.geojson`：后台业务任务的状态与原始平台文件。
- `after-current.json`、`after-versions.json`、`after-run.json`：自动更新后的第 4 版、历史列表和成功操作。
- `v2-general-process-status.json`：保留的 V2 失败状态。

GeoJSON 的 `units_base64` 解码后为单位结果 JSON。编码用于兼容平台 DAG 文本序列化，需水和等级在平台脚本中计算，后台不依据编码内容重新计算。

汇总见 [本轮迁移记录](../../catalog/oge_irrigation_migration_2026-12-10.json)，过程说明见 [恢复及实测文档](../../../docs/04-development/oge-irrigation-recovery-2026-12-10.md)。本轮未重跑影像，目录内没有下载的遥感栅格。
