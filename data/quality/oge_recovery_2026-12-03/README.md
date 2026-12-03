# 重启恢复接口验收证据

本目录为隔离测试，不是新提交的 OGE 业务成果。原真实任务和成果历史均未重置。

测试服务在专用临时 PostgreSQL schema 中创建待恢复操作，由测试专用响应桩提供 OGE 查询响应。强制结束第一个后台进程，启动第二个进程，再通过网页使用的 Vite `/api` 代理查询同一操作。中断期间代理返回 HTTP 500，重启后自动扫描原记录，最终生成该操作的第 1 版成果。

- 操作：`op-browser-recovery`。
- 原任务号：`job-browser-recovery-test`，两个进程查询的号码一致。
- 后台 PID：30012、30072。
- GET 查询 21 次，POST 提交 0 次。
- `recovery_count` 为 2，最终状态 succeeded。

`isolated-transport-events.json` 为测试传输记录；`proxy-status-after-restart.json` 为代理返回的最终运行状态；`isolated-recovered-result.json` 为恢复完成后的隔离成果快照。临时服务、开发端口与专用 schema 在验收后均已清理。

浏览器控制连接超时，因此这里只证明实际进程重启、查询方式及代理接口状态，不宣称已观察浏览器画面的自动更新。恢复逻辑及其余测试见 [开发记录](../../../docs/04-development/oge-task-restart-recovery.md)。
