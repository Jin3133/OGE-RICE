# 禾灌智析 · 评审部署

当前源码版本为 `0.2.0-workspace`，新增真实分区统计、平台掩膜展示、云端需水和分区巡览。历史 `0.1.0-review.7` 离线包仍是旧版本，不能用于查看本次新增功能。本次提供对应的完整离线镜像包，也可按下方命令从源码构建。已有真实分区快照和原始掩膜随源码保存，运行新的业务计算由部署者配置服务端授权。

这是 Vue 3 + FastAPI + PostGIS 的比赛评审部署配置，不是本地训练环境。应用容器对内监听 **80**，默认在本机仅通过 **127.0.0.1:8080** 访问；数据库容器不映射宿主端口。镜像目标为 **Linux/amd64**，Apple Silicon 验证通过 Docker Desktop 的跨架构支持运行。

## 本机一键启动

完整解压本次提供的 `0.2.0-workspace` 跨平台部署包，先启动 Docker Desktop/Engine，再双击 `start-review.cmd`（Windows）或运行 `sh start-review.sh`（macOS/Linux）。发布包自带应用和数据库镜像，不需要现场构建或拉取镜像；首次会加载镜像，后续校验后复用。Apple Silicon 使用 linux/amd64 模拟运行。包内 `release-info.json` 和应用镜像标签记录同一源码提交，避免沿用旧镜像。

默认地址 `http://127.0.0.1:8080`。如已被旧平台占用，先修改 `.env.review` 中的 `OGE_REVIEW_PORT`（例如 18085）再启动。启动失败会保留错误信息，不会把未就绪当成成功。地图底图仍需要联网。

停止发布包：在解压目录执行 `docker compose --env-file .env.review -p oge-rice-review-current -f compose.review.yml -f compose.bundle.yml down`。保留 `.env.review` 和数据库卷可保留同一环境的数据。换电脑时默认初始化已核验历史，并不包含本机私人任务数据库。源码版启动方式如下。

源码开发时先启动此评审服务，再在 `web` 目录执行 `npm ci` 和 `npm run dev`。Vite 默认代理到 `http://127.0.0.1:8080`。如果部署端口改成了 18085，启动前在 PowerShell 设置 `$env:OGE_WEB_API_TARGET='http://127.0.0.1:18085'`，随后重新启动 Vite。环境变量会覆盖默认地址。

Windows 检出与源码 ZIP 中的 `.sh` 脚本统一使用 LF 换行，镜像构建还会再次归一化入口脚本。依赖下载保留版本和哈希校验，设置 60 秒超时及 5 次重试。

前端开发服务与 Docker 中的静态页面分别使用各自的源码版本。已发布的历史离线包为 `0.1.0-review.7`，包含悦来业务、重启恢复及已通过真实验证的服务端授权续期。完整包的 `release-info.json` 记录源码提交、镜像 ID 和归档摘要；更新本地源码后需要重建应用镜像才能更新 Docker 页面。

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
docker load -i images/app.tar
docker compose --env-file .env.review -f compose.review.yml up --no-build -d --wait
python3 deployment/review/smoke.py
```

首次部署仍需要官方 PostGIS 镜像（已缓存时不需要下载）。应用镜像不包含数据库镜像。

## 两种运行方式

| 方式 | 表现 |
| --- | --- |
| 默认评审 | 新库先迁移，导入江夏第 1–4 版与悦来第 1–3 版已完成成果，并登记悦来分析边界。悦来当前为 112,228.5 亩、460 m³/亩、51,625,110 m³，第 2 版保留 400 定额的对照结果。可查看原始掩膜、四分区指标和最新空间成果快照；在线调整定额并保存新版本需要下述部署者授权。初始化不创建 OGE 任务，不覆盖已有成果。 |
| 部署者统一授权 | 由部署维护人员将已核验的服务器授权配置到 `.env.review` 并启用悦来服务。后台以部署者账号统一调用 `yuelai_candidate_stats_v5` 并自动续期；普通用户直接访问部署好的网页，不需要 OGE 账号。江夏原服务仍可单独通过 `OGE_JIANGXIA_LIVE_ENABLED=1` 启用。 |

2026-12-04 已用部署者账号通过真实刷新及身份查询，访问令牌、刷新令牌均有轮换。OGE 当前刷新接口需要部署者字段，这些凭据只保存在服务器私有配置中；通过 `server_auth export-env` 导出配置，私有 `auth_cache` 卷保留最新轮换令牌。安装包不附带部署者凭据，配置由服务器维护人员完成，业务用户不操作授权工具。详见 `docs/04-development/oge-server-authentication.md`。

`OGE_REVIEW_SEED=0` 可启动空库。已有成果不会被回填逻辑覆盖；重复启动保留接收方数据库中的任务和修改记录。本包包含已核验的共享历史，不复制开发机私人任务数据库。

启用悦来实时服务时，后台重启会自动扫描未完成记录，按原 OGE 任务号继续查询；网页遇到短时断开会自动重连，完成后加载新成果。若提交已开始但未保存任务号，则保留待核对记录，不重复提交。更新 Compose 中的鉴权后重新运行启动脚本即可续查原任务。江夏旧服务仍采用原执行方式，该恢复机制目前针对悦来任务。

当前悦来成果地图显示 OGE 原始提取掩膜、分析边界与四个分析网格，支持地图/清单联动、巡览、历史版本及导出。四个网格不是实际灌片。面积、需水及关注分级均来自 OGE。尚未接入分阶段定额及同期气象，完整进度见 `docs/04-development/workspace-completion-2026-12-10.md` 和 `docs/04-development/team-release-2026-12-11.md`。

非 OGE 本地模型 Worker 和训练依赖不装入评审镜像，旧本地 Worker 提交接口返回 503。配准界面随 Web 打包；本地影像、权重和私人配准工作文件不从开发机自动打包。

## OGE 托管镜像

`.tar` 是应用镜像，不是 Compose 文件或源码包。托管时应用端口填 **80**，需要为应用提供可达的 PostGIS（`OGE_DATABASE_URL=postgresql+psycopg://…`），以及具备所需的扩展和表结构的数据库。可以在发布环境先单独运行 `python -m deployment.review.bootstrap`；单实例试部署也可用 `OGE_REVIEW_INIT_DB=1` 在启动前执行迁移，要求数据库角色有相应权限。要导入已验证历史，另设 `OGE_REVIEW_SEED=1`。若平台只接受镜像无法提供上述数据库连接，不能将上传本身视为部署成功。

凭据均由评审或托管环境注入，不嵌进镜像。本地 Compose 验收不等于 OGE 托管验收；线上数据库连接、访问授权和个人服务需在目标环境复核。

## 借鉴的实践

- [FastAPI 全栈模板](https://github.com/fastapi/full-stack-fastapi-template)：参考同源提供静态前端和 API、独立数据库和部署文档，保留本项目 Vue，不复制其前端或账号体系。
- [FastAPI 官方容器指南](https://github.com/fastapi/fastapi/blob/master/docs/en/docs/deployment/docker.md)：从官方 Python 镜像构建，直接运行 Uvicorn，不采用已弃用的 Gunicorn 基础镜像。
- [Docker Compose 启动顺序](https://docs.docker.com/compose/how-tos/startup-order/)：数据库健康后执行一次迁移，成功后才启动应用；部署链路没有用固定 sleep 猜测启动顺序。
- 比赛官方 `rs-fullstack-spectral` 模板：采用多阶段构建、前端相对资源路径、容器 80 端口。对 OGE 的请求仍由本项目后端发起，而不是把凭据交给浏览器。

Node 用 `npm ci` 锁定依赖，Python 使用带哈希的 Linux 依赖锁，运行阶段没有 Node 或训练框架。镜像只复制源码、必要的公开参数与已核验历史，不复制 Git、权重、训练数据、训练影像、开发机 `.env` 或私人缓存；随包保留 OGE 生成且用于成果展示的原始掩膜 TIF。

重新制作离线发布包时，先提交源码，再以 `docker build --platform linux/amd64 --build-arg OGE_SOURCE_REVISION=$(git rev-parse HEAD) --build-arg OGE_APP_VERSION=0.2.0-workspace -t oge-rice-review:0.2.0-workspace .` 构建。`package_offline.py` 检查镜像 revision 与当前源码 HEAD 一致后才打包；普通安装和启动不需要重新构建。

如需验证既有镜像：

```sh
python3 deployment/review/smoke.py http://127.0.0.1:8080
```

该命令只读，不提交 OGE 任务；预期目标是启用了历史快照的新评审库。

## 空间成果持久化

`workspace_cache` 卷保存已核验的分区成果及 OGE 原始掩膜，`review_db` 保存任务和版本，`auth_cache` 保存私有轮换授权。应用根文件系统保持只读，空间缓存通过独立卷写入。全新实例可查看交付的真实快照和掩膜；新计算须由部署者启用。
