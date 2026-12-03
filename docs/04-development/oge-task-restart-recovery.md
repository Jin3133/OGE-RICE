# OGE 任务重启恢复（2026-12-03）

## 恢复规则

后台现在通过 FastAPI lifespan 启动恢复 Worker，每约 6 秒扫描数据库中悦来类型的 queued/running 操作。处理单条操作时使用独立 PostgreSQL 连接持有会话级 advisory lock；HTTP 请求期间不保持数据库事务。每轮显式解锁后才归还连接池，进程退出时连接关闭，锁由数据库释放。这样，启动扫描和原请求的 BackgroundTask、两个后台实例之间可以争抢同一条操作，但只有取得锁的一方执行。

| 数据库保存的状态 | 恢复动作 | 是否向 OGE 提交计算 |
| --- | --- | --- |
| queued，提交尚未开始且无任务号 | 先提交持久化的“开始提交”标记，再执行首次提交 | 首次提交一次 |
| 已有 process_id，包括旧记录误标 queued | 按原任务号 GET 查询并取回成果 | 否 |
| running，提交已开始但没有存下任务号 | 标记为待核对，保留操作记录；阻止直接重复提交 | 否 |
| 已完成 | 不再处理 | 否 |

提交连接断开、HTTP 响应无法确认等情况也保留为提交待核对。OGE 没有在当前契约中提供可用的幂等提交键，因此不能声称可以从一个丢失的响应推断任务号；本实现优先避免重复计算。发现明确的鉴权拒绝或平台拒绝时按失败记录处理。

## 查询与成果保存

- 每次续查重新读取服务端鉴权。令牌过期时保持原 operation_id 和 process_id，进入 waiting_credentials；更新私有配置后自动继续 GET，无需重建任务。
- 网络中断、临时 HTTP 或 TLS 查询错误保持运行记录，进入 reconnecting，之后继续查原任务。
- 不再因为进程内十分钟计时到期将外部任务判为失败。实际完成和失败以 OGE 响应为依据。
- 真正的任务失败或成果来源校验失败会记录失败原因，保留已有成果。
- 新成果、版本头、审计和操作成功状态仍在同一事务提交；重复扫描已完成操作不会追加第二版成果。

运行元数据保存在原 `result_summary` JSONB 中，不需要数据库迁移：`sync_state`、`worker_id`、`recovery_count`、`last_checked_at`、`status_message`。接口返回同步状态、恢复次数、最近检查时间和简明消息，不返回私有凭据。

## 网页行为

成果卡片每约 4 秒查询后台。后台重启导致查询失败时保留已有状态并自动重连，首次打开时遇到暂时不可用也会重试读取。恢复后仍显示原 OGE 任务号，可显示“已恢复，继续查询”“等待后台鉴权”或“正在重新连接”。

任务列表、总览采用同样的状态重连策略；首次读取失败的列表在重新连接后重新获取。网络状态提示与提交错误分别保存，避免状态查询成功后擦掉一次提交的错误原因。网页自动恢复只调用查询接口，不会自动点击“运行”或提交新的计算。

## 验证范围与结果

本轮没有新提交 OGE 云端计算。使用独立 PostgreSQL schema 与测试专用 OGE 响应桩验证恢复机制；生产代码没有加入模拟模式。原真实悦来全局成果和已保存任务均保持第 3 版，分别为 51,625,110 m³、44,891,400 m³。

聚焦检查包括：

1. 已存任务号恢复、重复处理仅保存一次成果。
2. 两个执行线程争抢同一 queued 操作，仅首次 POST 一次。
3. 已开始提交但任务号缺失时不重发。
4. 令牌过期、更新令牌、网络中断后继续使用同一任务号。
5. 启动扫描发现未完成记录。
6. 实际强制结束 API 子进程并启动新进程，由 lifespan 自动恢复；两个进程的请求记录只有 GET，成果版本仍为 1。
7. queued 记录等待鉴权后仅首次提交一次；不确定的提交响应不重发。
8. 真实终止失败保留原成果。

与原有任务隔离及定额测试合计 17 项通过。前端 TypeScript 检查和生产构建通过。

另一次隔离服务代理检查经过 `运行中 → 后台终止（代理 HTTP 500）→ 新进程恢复原任务号 → 完成`。请求日志记录两个后台 PID、21 次 GET、0 次 POST，恢复次数 2。详见 [接口验收证据](../../data/quality/oge_recovery_2026-12-03/README.md)。浏览器自动化连接连续超时，本轮尚未完成该过程的浏览器动态画面复核，不将接口验收表述成浏览器操作验收。

测试 schema 初始化改为显式建表并核对 operations 所属 namespace，避免 search_path 将 public 中的现有表误作已创建的隔离表。早期检查新增的单条测试操作及其测试成果已按专用编号清理；原任务及历史随后再次核对。

## 代码与依据

- 恢复调度与锁：`src/oge_main/application/oge_recovery.py`。
- 单条操作恢复、状态与事务：`src/oge_main/api/routes/yuelai_assessments.py`。
- 应用启动与关闭：`src/oge_main/api/app.py`，开发与容器共用。
- 自动重启测试：`tests/integration/test_oge_task_recovery.py`；响应桩仅在 `recovery_api_harness.py` 的测试子进程中使用。

生命周期处理依据 [FastAPI lifespan 官方文档](https://fastapi.tiangolo.com/advanced/events/)；锁的连接结束释放与显式解锁语义依据 [PostgreSQL 16 advisory locks](https://www.postgresql.org/docs/16/explicit-locking.html#ADVISORY-LOCKS) 和 [锁函数说明](https://www.postgresql.org/docs/16/functions-admin.html#FUNCTIONS-ADVISORY-LOCKS)。
