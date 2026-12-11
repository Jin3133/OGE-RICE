# 空间成果工作台与交互（2026-12-10）

## 实现范围

悦来全局成果页新增空间工作台，读取 `GET /api/v1/spatial-workspace/current` 的真实 OGE 成果。已有任务专属成果和全区反馈版本卡片继续保留；带 draft 参数的任务页沿用其自身成果，不套用全局分区。

- 真实种植掩膜：OpenLayers GeoTIFF/WebGLTile 浏览器渲染；PNG、GeoJSON、XYZ 图层也有对应源适配。
- 分区联动：点击地图或排行选择分析分区，指标详情及地图视野同步。
- 图层控制：卫星底图、分析分区、种植范围开关及掩膜透明度。
- 真实范围选择：分析分区 chips 多选/全选，将 `unit_ids` 与定额引用一起提交给 OGE 业务计算接口。
- 历史版本：可查看已有分区快照，历史状态下收起修改范围和重算操作，返回最新成果后继续操作。
- 导出：CSV 为接口返回的分区统计，GeoJSON 为接口返回的空间成果。
- 动画：分区巡览、视图平移缩放、条形图宽度与指标数值过渡、详情切换；全部基于已有结果，不生成虚构的时序数据。

## GitHub 与官方资料调研

调研并读取 OpenLayers 官方开源示例：

- [地图动画与巡览](https://github.com/openlayers/openlayers/blob/main/examples/animation.js)：参考 `View.animate`、中断动画及按位置依次巡览的方式。实际使用 `View.fit` 的 duration 和 `cancelAnimations`，依次定位本项目的真实分析单元。
- [图层透明度](https://github.com/openlayers/openlayers/blob/main/examples/layer-opacity.js)：参考 `setOpacity` 与原生 range 控件的联动。
- [图层卷帘](https://github.com/openlayers/openlayers/blob/main/examples/layer-swipe.js)：了解 prerender/postrender 裁剪方式；当前 GeoTIFF/WebGL 场景采用更稳定的透明度和图层开关对比。
- [Apache ECharts 可访问性](https://echarts.apache.org/handbook/en/best-practices/aria/)：参考文本描述和辅助区分颜色的原则。当前排行采用原生 DOM 条形图及明确文本标签，可键盘操作，不额外增加完整图表库实例。

示例用于 API 和交互机制参考，项目沿用已有 OpenLayers 依赖。调研源码成功从官方 GitHub raw 地址读取，未引入示例的第三方地图账号配置。

## GeoTIFF 展示约束

平台实际掩膜为 EPSG:32651、10 m、int8，NoData 为 -128。渲染源使用 `normalize: false`，按 API 的 NoData 或文件元数据处理背景；只将 band 1 的正类值显示为绿色，避免归一化把背景错误显示为正类。

设置 `sourceOptions.allowFullFile: true` 兼容 OGE 原接口忽略 Range 的行为。本轮约 2.5 MiB 的掩膜可完整读取；后台仅代理/缓存平台文件，前端只展示，不在浏览器计算业务面积。

项目安装的 OpenLayers 已包含 UTM 转换。已执行实际坐标转换检查：EPSG:32651 的悦来边界点可直接转换为 EPSG:3857，不新增 proj4 依赖。

图层资源仅在 URL/版本等资产信息变化时重建，避免任务轮询时重复加载相同 TIFF。指标更新保持当前地图视野，只有几何范围变化才重新缩放。

## 动画与可访问性

遵守系统 `prefers-reduced-motion`：关闭自动巡览入口，视图 duration 为 0，数字直接显示目标值，停用 CSS 动画与过渡。用户点击分区或切换版本时停止巡览；浏览器页进入后台也停止巡览。

排行为原生按钮，提供选中状态；范围选择、图层开关、透明度、版本选择均可使用键盘。动画只用于呈现已有结果，不改变存储的数值。

## 页面收口

所有导航可达路由均为实际页面，没有 PlaceholderView 路由。清理页面中的“待核实、待导入、待修正、待确认”等占位措辞，真实错误保留清晰原因和重试动作。

江夏旧入口调整为只读历史、版本查询和导出，移除要求用户确认面积的表单及本地定额试算入口。当前任务向导只显示已有真实资源支撑的种植季测算，作物历作为农时参考保留。新建任务默认选择已经接通的悦来区域及已验证时段，保持任务参数可运行。

## 文件

- `web/src/components/SpatialWorkspace.vue`：业务工作台与接口联动。
- `web/src/components/SpatialResultMap.vue`：实际掩膜、分区地图和视图动画。
- `web/src/components/AnimatedMetric.vue`：呈现指标变化。
- `web/src/types/spatialWorkspace.ts`：与后台一致的结构。
- `web/src/services/api.ts`：当前/历史成果查询及云端任务提交。
- `web/src/views/ResultsView.vue`：工作台入口。

本地 TypeScript 检查与 Vite 生产构建已通过。GeoTIFF 地图按需加载为独立约 387 KB chunk，主包约 827 KB。主线程统一进行真实浏览器地图及工作流验收；截图验收不以编译成功代替。

## 手机布局复核

390 px 下发现侧栏装饰伪元素引起页面宽度扩展：移动断点将侧栏设为 static，使绝对定位装饰脱离侧栏定位。改为 relative，保留原有 overflow 裁剪，使装饰仅在侧栏内部绘制。520 px 以下排行改为单列，等级标签不换行并保留最小宽度。桌面结构和业务控件保持不变。

来源详情区分分区统计正规化任务、影像统计任务与需水分级任务。
