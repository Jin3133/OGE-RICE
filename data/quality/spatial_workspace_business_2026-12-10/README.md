# 首次四分区需水业务验收

2026-12-10，真实调用 OGE `irrigation_business_v3`，复用已由 OGE 完成的四个分析分区像元统计；仅计算业务结果，没有重跑遥感。

- `current-400.json`：空间资源首次完成快照，400 m³/亩、4分区、112,228.5亩、44,891,400m³。
- `operation-400.json`：完成操作及唯一OGE业务任务号。
- `platform-400-status.json`：平台真实记录18308的成功状态。
- `mask-range-check.json`：原样平台掩膜缓存的真实HTTP206读取，不需客户端OGE令牌。

执行记录在 `data/catalog/spatial_workspace_business_execution_2026-12-10.json`。独立空间资源与旧全区成果分开保存，后续版本不会覆盖本目录首次验收文件。
