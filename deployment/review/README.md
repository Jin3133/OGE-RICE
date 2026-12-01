# 禾灌智析 · 评审部署

这是 Vue 3 + FastAPI + PostGIS 的比赛评审部署配置，不是本地训练环境。应用容器对内监听 **80**，默认在本机仅通过 **127.0.0.1:8080** 访问；数据库容器不映射宿主端口。镜像目标为 **Linux/amd64**，Apple Silicon 验证通过 Docker Desktop 的跨架构支持运行。

## 本机一键启动

在源码包解压后的根目录执行，需 Docker Engine/Desktop、Docker Compose v2 或更新版。数据库密码留在忽略提交的私有文件中：

```sh
if [ ! -f .env.review ]; then
  (umask 077; printf 'OGE_REVIEW_DB_PASSWORD=%s\n' "$(openssl rand -hex 24)" > .env.review)
fi
docker compose --env-file .env.review -f compose.review.yml up --build -d --wait
```

- Web：[成果研判](http://127.0.0.1:8080/results)
- Swagger：[接口文档](http://127.0.0.1:8080/api/v1/docs)；原始 OpenAPI 路径为 `/api/v1/openapi.json`。
- `/readyz` 检查 PostGIS 连通性、数据库迁移版本和前端构建产物，失败返回 HTTP 503。
- 8080 被占用时，在 `.env.review` 指定 `OGE_REVIEW_PORT=8081`。
- 停止服务：`docker compose --env-file .env.review -f compose.review.yml down`。不加 `-v`，保留评审数据库。

已有打包镜像时可以省去构建：

```sh
docker load -i oge-rice-review-amd64-0.1.0-review.5.tar
docker compose --env-file .env.review -f compose.review.yml up --no-build -d --wait
python3 deployment/review/smoke.py
```

首次部署仍需要官方 PostGIS 镜像（已缓存时不需要下载）。应用镜像不包含数据库镜像。

## 两种运行方式

| 方式 | 表现 |
| --- | --- |
| 默认评审 | 新库先迁移，再只导入已经完成的江夏第 1–4 版成果。能查看 37 个像元、3,700 m²、1,803.75 m³ 整季参考需水以及版本记录。导入不消费 OGE 算力，不创建新任务，不覆盖已有成果。 |
| 私有环境实时联调 | 在独立环境配置有效的 `OGE_APP_KEY`、`OGE_SESSION_TOKEN`，并显式启用 `OGE_JIANGXIA_LIVE_ENABLED=1`。使用 V6 个人服务，需要平台授权和可访问的 OGE HTTPS 端点。不要把凭据填在公用评审包里，也不要在未接入访问控制的公网环境开放实时提交。 |

`OGE_REVIEW_SEED=0` 可启动空库。已有历史记录的评审数据库不会被回填逻辑覆盖。运行中不要重启应用：现有实时 OGE 作业由 FastAPI 进程内任务管理，本首版不支持任务自动恢复。非 OGE 本地模型 Worker 和训练依赖不装入评审镜像，旧本地 Worker 提交接口返回 503，以免留下无人处理的任务。配准等可见界面仍随 Web 打包；如果需要展示团队本地底图、专题成果或配准工作文件，须按业务授权单独提供，不从开发机自动打包。

## OGE 托管镜像

`.tar` 是应用镜像，不是 Compose 文件或源码包。托管时应用端口填 **80**，需要为应用提供可达的 PostGIS（`OGE_DATABASE_URL=postgresql+psycopg://…`），以及具备所需的扩展和表结构的数据库。可以在发布环境先单独运行 `python -m deployment.review.bootstrap`；单实例试部署也可用 `OGE_REVIEW_INIT_DB=1` 在启动前执行迁移，要求数据库角色有相应权限。要导入已验证历史，另设 `OGE_REVIEW_SEED=1`。若平台只接受镜像无法提供上述数据库连接，不能将上传本身视为部署成功。

凭据均由评审或托管环境注入，不嵌进镜像。本地 Compose 验收不等于 OGE 托管验收；线上数据库连接、访问授权和个人服务需在目标环境复核。

## 借鉴的实践

- [FastAPI 全栈模板](https://github.com/fastapi/full-stack-fastapi-template)：参考同源提供静态前端和 API、独立数据库和部署文档，保留本项目 Vue，不复制其前端或账号体系。
- [FastAPI 官方容器指南](https://github.com/fastapi/fastapi/blob/master/docs/en/docs/deployment/docker.md)：从官方 Python 镜像构建，直接运行 Uvicorn，不采用已弃用的 Gunicorn 基础镜像。
- [Docker Compose 启动顺序](https://docs.docker.com/compose/how-tos/startup-order/)：数据库健康后执行一次迁移，成功后才启动应用；部署链路没有用固定 sleep 猜测启动顺序。
- 比赛官方 `rs-fullstack-spectral` 模板：采用多阶段构建、前端相对资源路径、容器 80 端口。对 OGE 的请求仍由本项目后端发起，而不是把凭据交给浏览器。

Node 用 `npm ci` 锁定依赖，Python 使用带哈希的 Linux 依赖锁，运行阶段没有 Node 或训练框架。镜像只复制源码、必要的公开参数与已核验历史，不复制 Git、权重、训练数据、原始 TIF、开发机 `.env` 或缓存。

如需验证既有镜像：

```sh
python3 deployment/review/smoke.py http://127.0.0.1:8080
```

该命令只读，不提交 OGE 任务；预期目标是启用了历史快照的新评审库。
