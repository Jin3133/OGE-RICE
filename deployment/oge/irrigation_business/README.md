# OGE 需水与关注等级服务 V3

当前状态（2026-12-10）：OGE HTTPS 与服务端授权已恢复。V3 个人微服务已发布，460、400 m³/亩两档定额均取得真实云端结果；后台反馈已自动保存第 4 版成果。旧服务与历史成果保留，本轮没有重跑遥感，部署包尚未重建。

## 服务职责

`irrigation_business_v3.py` 是独立的 OGE 脚本，按官方手册的初始化、参数块、算子调用及个人微服务方式组织。整个脚本须由 OGE 执行：引用既有 OGE 像元统计，匹配脚本内固化的江苏定额，进行面积换算、参考需水计算及需水占比分级，最后导出 FeatureCollection。

该服务不读取或下载栅格，不重新执行影像提取。后台只传像元统计、面积来源任务号、定额记录 ID 和分级规则，不在本地生成需水量或等级作为输入。

- 面积：正类像元数乘投影网格像元面积；平方米换算为亩。
- 定额：从当前已整理资源库固化的通南沿江平原区四条整季记录匹配，原单位 m³/hm² 在 OGE 脚本内换算为 m³/亩。
- 需水：面积（亩）乘适用定额（m³/亩），四舍五入到 0.01 m³。
- 分级：沿用 `relative-demand-share-v1`，组内需水占比达到 0.35 为 high，达到 0.20 为 medium，其余为 low；总需水为零时占比为零。
- 单单元占比为 1，因此为 high；它表达组内关注级别，不是缺水风险等级。单单元不能提供内部空间排序，需要以后接入真实管理单元统计。
- 本版保留整季口径，不将现有整季参数改称分阶段定额。

## API 参数

已发布端点：`POST https://openge.org.cn/api/management/gp-service/process/irrigation_business_v3/api`。源码与输出声明已完成读回核对。

请求头按官方手册使用 `Content-Type: application/json`、`Authorization: Bearer <server-token>` 和 `appKey`。真实凭据仅由服务器私有配置提供。

| 参数 | 类型 | 说明 |
| --- | --- | --- |
| unitsJson | String | 分析单元列表的 JSON 字符串，包含正类/有效像元数、像元面积、源 OGE 任务号和定额记录 ID |
| mediumShare | Double | 中关注占比下界，默认 0.20 |
| highShare | Double | 高关注占比下界，默认 0.35 |

输出是一条汇总 Feature，其中 `units_base64` 保存 UTF-8 JSON 经 Base64 编码的各单元结果，避免平台 DAG 对嵌套 JSON 文本的序列化冲突。后台仅解码和校验，不重新计算。其他属性保存计算版本、定额资源版本、分级规则、阈值和总需水。平台会把输入 unitsJson 自动转换成列表，脚本兼容列表与字符串两种运行时形式。

请求样例见 [request.json](../../../examples/oge-irrigation-v1/request.json)；[离线返回样例](../../../examples/oge-irrigation-v1/offline-response-example.json) 明确标记为 SDK 替身执行，不能当作 OGE 实测证据。

## 已完成的发布与验证入口

在仓库根目录、项目 Python 环境中执行。首次发布使用新名称，旧 V5 影像服务保持原样：

```bash
export PYTHONPATH=src
export OGE_YUELAI_LIVE_ENABLED=1
python deployment/oge/yuelai_native/publish_service.py \
  --source deployment/oge/irrigation_business/irrigation_business_v3.py \
  --service irrigation_business_v3 \
  --description 'OGE云端灌溉需水与关注分级，引用既有像元统计，不重跑遥感' \
  --publish
```

发布器沿用已核对的官方发布表单接口与定义序列化方式：分析源码、核验参数、声明 FeatureCollection、发布新服务、读回比对完整源码。发布器不启动计算，且已有同名服务时不覆盖。

随后只验证业务计算：

```bash
python deployment/oge/irrigation_business/verify_once.py submit \
  --record data/catalog/irrigation_business_v3_general_p50_2026-12-10.json
python deployment/oge/irrigation_business/verify_once.py poll \
  --record data/catalog/irrigation_business_v3_general_p50_2026-12-10.json
```

`verify_once.py` 保存提交标记及任务号。已有任务号时重复调用只查询原任务；提交结果不确定时不自动重发。只有真实取到匹配请求的云端结果，才记录 `remote_execution_verified: true`。

已通过后台反馈将同一面积切换到 400 m³/亩，实际得到 44,891,400 m³；460 m³/亩的独立云端结果为 51,625,110 m³。运行后端已切换，原面积任务和旧成果保留。浏览器动态画面尚未专项复核，不能将接口验收表述为浏览器操作验收。

V1、V2 保留作为运行适配的历史版本；业务公式与规则未变，因此输出 calculation_version 仍为 irrigation-business-v1。详细证据见 [2026-12-10 恢复及实测记录](../../../docs/04-development/oge-irrigation-recovery-2026-12-10.md)。

## 依据与迁移记录

- 官方《OGE开发者实战全流程培训手册》第 3–8 页：脚本、参数块、服务发布及鉴权。
- 已成功服务的 [发布接口核对记录](../../../docs/04-development/yuelai-service-publication-reference.md)：官方表单实际请求、空输入定义与 FeatureCollection 输出声明。
- [迁移记录](../../../docs/04-development/oge-irrigation-business-migration-2026-12-05.md)：后台事务、恢复、前端契约与验证范围。
