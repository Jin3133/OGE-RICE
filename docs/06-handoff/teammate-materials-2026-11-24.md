# 禾灌智析队友交接材料清单

> 更新日期：2026-11-24
>
> 适用仓库：[Jin3133/OGE-RICE](https://github.com/Jin3133/OGE-RICE)
>
> 协作分支：`mac-development`
>
> 交接对象：负责 Web 系统、FastAPI 联调、OGE 服务适配、Docker 部署和赛事交付的队员

## 1. 本次交接的目的

本次交接不是让队友重新设计一套系统，而是让队友在现有源码、数据契约和业务规则基础上，继续完成 Web 联调、OGE 服务接入、Docker 复现和比赛交付材料。

队友拿到本清单后，应该能够确认：

1. 从哪个分支开始；
2. 哪些代码和文档已经存在；
3. 当前 OGE 算法的真实登记信息；
4. 前后端使用哪份接口契约；
5. 哪些大文件不在 GitHub；
6. 第一轮需要交付什么。

## 2. 仓库与分支

```bash
git clone git@github.com:Jin3133/OGE-RICE.git
cd OGE-RICE
git fetch origin
git switch mac-development
git pull --ff-only origin mac-development
```

交接时的基准提交为：

```text
d8132b4 fix: package model as OGE container operator
```

队友开始开发前应再执行 `git log -1 --oneline`，如果远程已有更新提交，以远程 `mac-development` 最新提交为准。

## 3. 必读文档

| 文档 | 位置 | 用途 |
| --- | --- | --- |
| 开发计划 | `docs/01-planning/development-plan.md` | 了解阶段目标与交付节奏 |
| 业务需求 | `docs/02-requirements/business-requirements.md` | 确认系统能做什么、不能对外表述什么 |
| API契约 | `docs/api-contract.md` | 前后端联调的字段、状态、幂等和版本规则 |
| API实现设计 | `docs/03-design/api-implementation-design.md` | 了解 FastAPI、operation和Worker的事务边界 |
| 业务领域设计 | `docs/03-design/business-domain-design.md` | 了解管理单元、定额、任务和结果版本 |
| 空间统计设计 | `docs/03-design/spatial-statistics-design.md` | 了解候选区栅格如何转换为面积统计 |
| 数据库与版本 | `docs/03-design/persistence-research.md` | 了解PostgreSQL/PostGIS和历史回溯规则 |
| 测试计划 | `docs/05-testing/test-plan.md` | 完成系统验收时使用 |
| 开发日志 | `docs/04-development/development-log.md` | 了解已完成工作和决策原因 |

前后端字段冲突时，优先以 `docs/api-contract.md` 和 `src/oge_main/api/` 的当前实现为准，不要从旧交接文档中重新复制数据结构。

## 4. 可直接使用的源码

| 模块 | 位置 | 当前作用 |
| --- | --- | --- |
| FastAPI应用 | `src/oge_main/api/` | 提供任务、管理单元、业务结果和模型任务接口 |
| 领域模型 | `src/oge_main/domain/` | 版本化管理单元、定额、遥感结果等对象 |
| 应用服务 | `src/oge_main/application/` | 面积统计、参考需水和模型任务编排 |
| 数据库实现 | `src/oge_main/infrastructure/` | PostgreSQL/PostGIS仓储与事务 |
| 前端 | `web/` | Vue 3 + TypeScript + Vite、WebGIS、任务与结果页面 |
| 模型Worker | `tools/run_model_pipeline_worker.py` | 异步执行模型、登记遥感成果并刷新结果 |
| 数据库迁移 | `migrations/` | Alembic迁移 |
| OGE容器包装 | `deployment/oge/deeplabv3plus/` | 第三方容器算法脚本、Dockerfile和说明 |

## 5. 前后端联调样例

业务对象样例在：

```text
examples/domain/v1/
```

包括：

- `analysis-task-create.json`；
- `analysis-task.json`；
- `area-statistic.json`；
- `feedback-record.json`；
- `irrigation-district.json`；
- `irrigation-quota-definition.json`；
- `irrigation-quota-assignment.json`；
- `management-unit.json`；
- `remote-sensing-result.json`。

完整业务流程样例在：

```text
examples/business-cycle/demo-task-v1.json
examples/business-cycle/demo-task-v2-feedback.json
```

空间统计任务样例在：

```text
examples/spatial-statistics/v1/job.example.json
```

队友应优先从这些文件生成前端类型和测试请求，不要手工猜测字段。

## 6. 当前 OGE 算法信息

| 项目 | 当前值 |
| --- | --- |
| 算法名称 | `灌区耕地候选区提取` |
| 算法ID | `Coverage.irrigationCroplandCandidateV1.F6WXKCKM` |
| 算法类型 | OGE第三方容器算法 |
| 资源类型 | CPU |
| 输入 | `input`，Coverage/TIF，必填 |
| 参数 | `threshold`，Double，默认`0.60` |
| 输出 | `output`，Coverage/TIF |
| 登记状态 | 已注册，私有 |
| 当前联调状态 | 已完成容器本地验证；OGE开发中心首次真实影像调用尚在收尾 |

开发中心调用预期写法：

```python
import oge

oge.initialize()
service = oge.Service.initialize()

image = service.getCoverage(
    coverageID="<coverage-id>",
    productID="<product-id>",
)

candidate = service.getProcess(
    "Coverage.irrigationCroplandCandidateV1.F6WXKCKM"
).execute(image, 0.60)
```

首次平台调用成功后，由刘婧补充：

- 实际请求代码；
- 运行任务编号；
- 运行状态截图；
- 结果图层或成果文件说明；
- 如有错误，补充错误信息和解决记录。

## 7. 环境与启动信息

环境变量模板：

```text
.env.example
```

关键变量：

```text
OGE_DATABASE_URL
OGE_TEST_DATABASE_URL
OGE_PIPELINE_ALLOWED_ROOTS
OGE_FARM_DATASET
```

队友自己的 `.env` 不能提交。真实 OGE Token、AppKey 和账号信息也不得写入仓库。

数据库：

```bash
docker compose -f compose.postgis.yml up -d
```

FastAPI：

```bash
export OGE_DATABASE_URL='postgresql+psycopg://oge:oge_dev_password@127.0.0.1:55432/oge_rice'
export OGE_PIPELINE_ALLOWED_ROOTS='/absolute/path/to/oge-main:/absolute/path/to/project-data'
oge-api
```

Worker：

```bash
python tools/run_model_pipeline_worker.py --poll-seconds 2
```

Web：

```bash
docker compose -f compose.web.yml up --build
```

本地默认地址：

- Web：`http://localhost:5173`；
- FastAPI：`http://localhost:8000`；
- Swagger：`http://localhost:8000/api/v1/docs`。

## 8. GitHub中没有的大文件

以下文件由于体积、版权或安全原因不纳入Git：

| 文件 | 本机位置 | 说明 |
| --- | --- | --- |
| OGE推理权重 | `deployment/oge/deeplabv3plus/model-inference.pt` | 已进入OGE容器镜像；不在GitHub |
| OGE镜像包 | `deployment/oge/deeplabv3plus/oge-rice-deeplab-amd64-1.0.0.tar` | 约423MB；已上传OGE；不在GitHub |
| 原始训练数据 | 仓库外数据目录 | 不对外提交 |
| 真实Token/AppKey | 不应形成交接文件 | 只在各自本地环境中配置 |

队友完成Web、FastAPI、数据库和Docker联调时，暂时不需要这两个模型大文件。只有在队友需要独立重建OGE镜像或离线运行模型时，再通过团队内部文件渠道单独传递。

## 9. 正式表述边界

页面、API和文档必须遵守以下表述：

- 当前遥感模型产出统一称为“耕地候选区”；
- 未获得可靠水稻归属证据时，不得称为“水稻识别结果”；
- 候选区面积与水稻定额相乘的结果称为“演示性情景测算”；
- 参考灌溉需水量不等于实际取水量、供水量或实际用水量；
- 江夏5 km网格是技术试验范围，不得冒充真实灌区或灌片；
- 缺测和未观测区域不能表达为零面积或非耕地。

## 10. 队友第一轮需要回传的信息

队友完成第一轮环境检查后，按以下格式回复：

```markdown
## 队友端第一轮验收

- 使用分支：
- 当前提交：
- 操作系统：
- Docker版本：
- Node.js版本：
- Python版本：
- PostgreSQL/PostGIS启动结果：
- FastAPI启动结果：
- Swagger访问结果：
- Web启动结果：
- 地图加载结果：
- 任务创建结果：
- 历史任务查询结果：
- 当前阻塞问题：
- 需要刘婧提供的额外材料：
```

## 11. 双方联调时再提供的材料

以下材料不必现在等齐，在对应环节联调时由刘婧补充：

1. OGE算法首次实际运行成功的请求和响应；
2. OGE个人微服务最终API地址；
3. 脱敏后的请求头格式；
4. 遥感成果图层或文件获取方式；
5. 用于比赛演示的固定任务ID；
6. 演示区域、生育阶段和定额的最终值；
7. 演示性情景测算的标准结果JSON；
8. 赛事提交所需的OGE运行截图。

## 12. 当前最佳行动

队友收到本文档后，首先不是修改源码，而是：

1. 拉取 `mac-development`；
2. 按本文档启动PostGIS、FastAPI和Web；
3. 根据 `docs/05-testing/test-plan.md` 做第一轮环境验收；
4. 将实际报错、缺项和需要的材料按第10节格式回传；
5. 双方确认问题后再开始分支开发，避免重复修改同一模块。
