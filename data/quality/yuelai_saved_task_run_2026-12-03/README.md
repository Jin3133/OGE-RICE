# 已保存悦来任务的真实执行证据

2026-12-03，从网页新建任务向导选择悦来边界、2025-08-16 至 2025-10-05 单季稻整季、400 m³/亩定额，保存后点击“运行已保存任务”。本轮只提交一次云端计算。

- 任务：`draft_e9e1210bf95844f3b414a5e40be721f7`，任务版本 1。
- 业务操作：`oge_yl_d33dd82d4b4c7f3ed628ac9eb3309de5`。
- OGE：`job-e4eff60a-b522-4213-97f1-cded4f698c08`，服务 `yuelai_candidate_stats_v5`。
- 返回正类 748,190 像元，按 10 m 网格得到 74,819,000 m²，即 112,228.5 亩。
- 成果版本 1：400 定额，44,891,400 m³；反馈版 2：460 定额，51,625,110 m³；当前版 3：恢复 400，44,891,400 m³。

`task-configuration.json` 保存关联任务配置，`backend-request-snapshot.json` 保存提交时的数据库请求快照（无鉴权），`operation.json` 保存最终操作状态。`oge-process-status.json` 与 `oge-counts.geojson` 从同一个新 OGE 任务读取，完整留存服务返回。

`assessment-revision-1.json` 为自动生成的第一版，`assessment-versions.json` 和 `assessment-current.json` 为反馈后历史与当前成果。`global-assessment-before-feedback.json`、`global-assessment-after-feedback.json` 已比较一致，证明任务内反馈未覆盖原样区历史。

网页验证包含任务保存和运行、自动结果展示、计算依据中的任务与操作关联、定额反馈、历史回看、任务列表完成状态、总览跳转和刷新恢复。识别方法仍是原 OGE 原生方案，本轮不改变算法或声明新的识别精度。

完整说明见 [Web 与 OGE 调用链](../../../docs/04-development/web-oge-saved-task-execution.md)。
