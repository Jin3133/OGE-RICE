# 服务端统一 OGE 授权与令牌续期

## 使用方式

业务用户只访问禾灌智析网页，不需要 OGE 账号，也不需要配置 AppKey、Authorization 或 refreshToken。网页向本系统的业务 API 提交任务；业务后台以部署者统一配置的 OGE 身份调用个人服务，使用该身份对应的权限与算力。

账号凭据只由部署维护人员在服务器上配置。它们不写入前端构建、任务参数、成果快照、源码包或应用镜像。业务用户看不到 OGE 登录或令牌配置页面。

## 官方依据及实际核对

1. `比赛在线培训录屏/赛道一/OGE开发者实战全流程培训手册.pdf` 第 8 页规定个人服务同时携带 `Authorization: Bearer <Token>` 和 `appKey`；第 10 页提供账号密码换取 Token 的示例。该示例中的客户端参数为占位符，URL 写作 `/oauth/token`。
2. 官方提供的 `rs-fullstack-spectral-source/frontend/src/utils/auth.js` 第 150 行起采用 `openge/api/oauth/token`，`grant_type=password`，账号密码以表单提交；其演示客户端参数是 `test`、`123456`。培训逐字稿 00:34:36–00:35:29 也说明替换开发者账号、密码和 AppKey 后调用授权工具。
3. 2026-12-03 对当前平台做公开资源核对：`https://openge.org.cn/oauth/token` 返回 404；`https://openge.org.cn/api/oauth/token` 为实际 OAuth 端点。当前官方网页登录模块 `/_next/static/chunks/pages/_app-2d3a1cf07fdb077c.js` 采用 `web` 客户端、Basic 客户端认证和表单密码授权。应用代码使用当前平台参数，支持通过服务端配置替换客户端 ID/secret，不把模板演示值当作部署者 AppKey。
4. 当前平台响应结构包含 `token`、`refreshToken`；同一端点能识别 `grant_type=refresh_token`。不带刷新参数的协议核对返回“refresh_token parameter not provided”。这证明该授权类型被识别，**不等于已完成部署者账号的真实换签**。
5. 已使用部署者提供的凭据做一次真实密码授权，平台返回 50000，错误类别明确为需要验证码。这确认当前账号不能靠无交互密码重登完成续期。采用部署者手动完成一次正常验证码授权；不自动识别或绕过验证码。验证码入口 `/api/user/captcha/image` 及 `captchaId`、`captchaCode` 字段均来自当前官方登录模块。
6. 2026-12-04 部署者完成初始授权，真实身份 GET 检查通过；仅携带 refresh_token 的真实刷新请求返回 50000，消息为“账号和密码不能为空”。URL 编码表单、multipart 表单及模板客户端鉴权参数方式结果一致。因此修正此前“初始授权后删除账号密码”的过早假设，服务器私有配置保留部署者字段，并在刷新请求的 HTTPS body 中携带。
7. 补充服务器私有凭据后，真实 `refresh_token` 请求返回 HTTP 200、业务码 20000。新的访问令牌与刷新令牌均已轮换，随后平台身份 GET 验证通过；缓存记录的续期方式为 refresh_token，新的访问令牌约有 12 小时有效期。本次未创建遥感任务。此结果确认本次部署所需的实际刷新请求格式。

公开源码仅用于确认接口结构，没有读取浏览器密码。后台请求使用 HTTPS，不关闭证书验证，不跟随授权重定向。官方登录模块地址是本次观察的版本，后续平台更新时应重新核对。

## 服务器处理逻辑

- 优先复用有效的服务端缓存。请求到来时，距离到期约 60 秒以内（短有效期令牌按比例提前）尝试续签。
- 缓存存在 refreshToken 时优先使用刷新授权；成功后原子保存新的 access token、refreshToken、到期及刷新时间。
- 刷新授权被明确拒绝且已配置部署者账号密码时，尝试密码授权重新签发一次。不会在网络错误或平台内部错误时轮流尝试账号登录。
- 平台明确要求验证码时，停止无交互密码重试，等待部署维护人员完成初始授权。部署者凭据、刷新令牌和访问令牌缓存仅在服务器私有配置中保存，普通用户不接触这些配置。
- 使用线程锁和缓存文件锁协调多个进程，防止同时续签同一刷新令牌。后台重启继续读取已有私有缓存，避免无谓登录。
- 网络失败有 30 秒退避，明确的授权拒绝有 300 秒退避。提前续签遇到临时错误时可在原 token 尚有效期间继续使用，真正到期后等待服务恢复。
- 云端明确拒绝旧 Token 时，使当前缓存失效；下一轮原任务查询重新获取授权。鉴权处理不自动重发遥感任务 POST，保留原有防重复提交机制。
- 旧静态 `OGE_SESSION_TOKEN` 方式仍可读取，但它自身不能自动续期。配置部署者账号或初始 refreshToken 后才启用托管续期。

续期属于服务端内部流程，没有把账号密码返回浏览器的 API。故障消息只说明服务恢复状态，不要求业务用户登录 OGE；维护人员通过本机工具检查授权。

## 本机部署者一次配置

在 `/Users/j/Documents/科研/oge/oge-main-merge` 运行：

```sh
PYTHONPATH=src ../oge-main/.venv/bin/python -m deployment.review.server_auth configure
```

复用已有私有 AppKey，输入部署者账号与隐藏输入的密码，写入仓库外的 `~/.config/oge-main/server-auth.json`（0600）。使用其他运行环境时，将上述 Python 路径替换为该环境的解释器。

随后完成一次正常的验证码授权：

```sh
PYTHONPATH=src ../oge-main/.venv/bin/python -m deployment.review.server_auth authorize
```

命令获取官方验证码图片并打开图片，由部署者在本机终端手动输入验证码。只提交这一次手动授权，不进行验证码识别、自动破解或循环尝试。成功后私有保存部署者授权和令牌缓存，验证码图片随后删除。正常运行不调用此交互命令，需要重新授权时才由维护人员操作。

此前版本在初始授权后移除了账号密码。受影响的现有环境可再次运行 `configure`，补充服务器私有凭据；新配置工具保留现有刷新令牌和有效访问令牌，不要求重复验证码。重复保存同一配置不会重复获取同一文件锁，也不清空已有缓存。

若采用初始刷新令牌方式：

```sh
PYTHONPATH=src ../oge-main/.venv/bin/python -m deployment.review.server_auth configure --refresh-token
```

这里需要正常登录后获得的 `refreshToken`，与 `token`/Authorization 不同。该方式用于允许单独刷新令牌的接口；当前 OGE 真实刷新已报告需要部署者字段，因此本次部署需补充服务器私有凭据，不能只配置刷新令牌。业务用户仍无需 OGE 账号。

验证配置及强制续签一次：

```sh
PYTHONPATH=src ../oge-main/.venv/bin/python -m deployment.review.server_auth check
PYTHONPATH=src ../oge-main/.venv/bin/python -m deployment.review.server_auth check --renew
```

这两个命令只进行授权交换和平台身份 GET 检查，不创建遥感任务，不输出账号密码、access token 或 refreshToken。只有实际验证通过后，才能把部署者的自动续期记录为已验收。

## Docker 部署

部署维护人员完成上述初始授权后，将当前最新刷新授权导出到部署目录的私有环境文件：

```sh
PYTHONPATH=src ../oge-main/.venv/bin/python -m deployment.review.server_auth export-env --env-file .env.review
```

该命令保留数据库密码和端口等已有配置，写入当前刷新授权及需要的服务器私有凭据，清空旧静态 token，启用悦来服务；随后重新运行启动脚本。服务器读取 `OGE_APP_KEY`、`OGE_REFRESH_TOKEN`、`OGE_ACCOUNT_USERNAME` 和 `OGE_ACCOUNT_PASSWORD`，客户端参数可通过 `OGE_OAUTH_CLIENT_ID`、`OGE_OAUTH_CLIENT_SECRET` 调整。凭据仅由部署维护人员配置一次，不进入业务用户的浏览器。

Compose 中的 `auth_cache` 私有卷挂载至 `/var/lib/oge-auth`，由容器用户 10001 持有，保存轮换后的令牌。重建应用保留该卷，不能依赖只读镜像根目录写缓存。宿主机配置文件不打包给业务用户。

`0.1.0-review.7` 纳入本次鉴权与续期改动。旧 `0.1.0-review.6-eec29be` ZIP 保留供追溯，不包含此模块。新包不嵌入部署者私有配置；由服务器维护人员配置后，普通业务用户通过网页使用统一授权。

## 验证记录

使用模拟授权响应验证账号首签、缓存复用、轮换刷新令牌、刷新失效后的重新签发、网络退避、拒绝信息脱敏、多个线程及两个独立进程只交换一次令牌，以及密码中特殊字符进入 Compose 容器后的完整性。增加人工初始授权后私有保留部署者字段、停止验证码要求下的自动重试、导出最新刷新令牌及重配保留授权和缓存检查。结合原有提交、成果和任务重启续查检查，共 44 项通过；不新增 OGE 遥感计算。

真实初始授权、真实刷新及身份 GET 检查均已通过。实测结果见 `data/catalog/oge_server_auth_refresh_success_2026-12-04.json`；记录仅含成功状态、轮换布尔值及有效期等信息，不包含凭据。开发库仍为两个原有悦来操作、零未完成操作，原全局与保存任务成果均为第 3 版。

刷新令牌被拒绝的分类参考 OAuth 的明确 `invalid_grant`，以及 [Spring OAuth token service](https://github.com/spring-attic/spring-security-oauth/blob/main/spring-security-oauth2/src/main/java/org/springframework/security/oauth2/provider/token/DefaultTokenServices.java) 中的无效刷新令牌错误语义；未据此假定 OGE 使用该具体实现。平台通用内部错误保持退避，不触发账号登录。
