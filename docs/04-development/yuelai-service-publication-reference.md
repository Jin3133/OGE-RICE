# 悦来个人微服务发布契约核对

核对日期：2026-12-03。依据当前 OGE 官方前端公开 JavaScript，只读核对发布流程；本次未调用分析或发布 API，未运行云端任务。下列返回结构是前端代码支持的契约，不冒充本次服务端实测响应。

## 脚本分析

正式端点：`POST https://openge.org.cn/api/management/gp-service/analyzeScript`。

请求体只有脚本全文：

```js
{ sourceCode: sourceCode }
```

前端调用原文：

```js
(0, ae.JG)({sourceCode: t})
```

HTTP 客户端使用 `baseURL: "/api"`。响应拦截器仅在 HTTP 200 且业务 `code === 20000` 时返回响应的 `data`；其他业务码按 `msg` 或 `message` 报错，`40003` 走登录失效处理。因此直接使用 HTTP 客户端时，应先检查完整响应的业务码，再读取 `response.data`，不能把整个响应信封当作分析结果。

分析结果包含以下三个字段，各字段兼容 JSON 字符串或已解析数组；字段缺省时，前端取空数组：

```js
{
  params: /* array or JSON-encoded array */,
  inputDefinition: /* array or JSON-encoded array */,
  outputDefinition: /* array or JSON-encoded array */
}
```

前端依次解析上述字段，随后将每条输出定义的 `description` 设为“计算结果”，并写入弹窗状态。字段对应关系的原始片段为：

```js
S({params:n,inputDefinition:o,outputDefinition:a})
```

不要自行推测参数对象的额外字段或默认值；保留本次分析器实际返回的参数与输入定义。

## 弹窗变量与发布请求

弹窗状态 `k` 的映射是：`N = k.params || []`、`D = k.inputDefinition || []`、`I = k.outputDefinition || []`。脚本全文状态为 `P`。输出表格展示 `description`、`name`、`dataType`，没有单独修改结果类型的表单项。

正式端点：`POST https://openge.org.cn/api/management/gp-service/publish`。

发布请求的字段与序列化方式如下：

```js
{
  serviceName: serviceName.trim(),
  description: description.trim(),
  serviceScope: "personal",
  sourceType: "script",
  sourceCode: P,
  params: JSON.stringify(N),
  inputDefinition: JSON.stringify(D),
  outputDefinition: JSON.stringify(I)
}
```

上述三个定义字段发送为 JSON 字符串。发布请求没有独立的 `resultType` 字段，也没有 `uuid` 或旧服务编号。

对于已使用 `FeatureCollection.createFromFeature` 并导出要素集合的悦来脚本，若分析器仍推断为 `Coverage`，使用新服务名发布时，可保留输出定义的实际 `name`、`description` 等字段，仅将 `dataType` 显式设为 `FeatureCollection`。保留完整原始分析响应与实际发布请求，不能修改日志记录中的原始值。脚本内容、统计方法和历史服务不随此元数据修正而变更。

元数据读回为 `FeatureCollection` 只证明声明已保存。是否真实输出 GeoJSON、正类像元数和面积，仍须以同一个新任务的完成状态与成果内容确认。

## 旧服务详情核对

先查询 `GET /api/management/gp-service/page`，参数包括 `pageNumber`、`pageSize`、`serviceScope: personal` 和 `searchName`。旧江夏服务名为 `jiangxia_candidate_stats_geojson_v6`。

个人服务页面读取列表行后调用 `getDetail(e.uuid, e.serviceName)`，实际详情端点为：

`GET /api/management/gp-service/{uuid}/{serviceName}`

历史记录中的编号 `654` 不应未经核实就代入 `{uuid}`；使用列表行返回的真实 `uuid`。保留旧 V6 服务，悦来使用独立新服务名。

## 官方公开代码来源

- [开发中心当前页面脚本](https://openge.org.cn/_next/static/chunks/pages/develop-bf19c28e22b6e4f2.js)：`PublishServiceModal`、模块 `92362` 的 `analyzeScript` / `publishGpService`，以及模块 `88024` 的 HTTP 客户端和响应解包逻辑。
- [个人微服务当前页面脚本](https://openge.org.cn/_next/static/chunks/pages/personal/gp-service-3e650b368bde426f.js)：`handleDetailClick` 与 `getDetail` 参数顺序。
- [仓库已有江夏实测记录](jiangxia-oge-assessment-workflow.md)：V6 曾显式声明 `FeatureCollection` 并取得同任务 GeoJSON；该历史结果不作为悦来新服务的运行结果。

以上资源哈希对应本次检查版本，平台更新后以新的官方前端与实际响应为准。
