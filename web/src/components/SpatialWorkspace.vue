<script setup lang="ts">
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import AnimatedMetric from '@/components/AnimatedMetric.vue'
const SpatialResultMap = defineAsyncComponent(() => import('@/components/SpatialResultMap.vue'))
import { api } from '@/services/api'
import { dateTime } from '@/services/taskLabels'
import { showNumber } from '@/lib/analysisData'
import type { ReferenceAreaFeature } from '@/types/api'
import type { SpatialUnitFeature, SpatialWorkspaceResponse } from '@/types/spatialWorkspace'

const props = defineProps<{ boundary?: ReferenceAreaFeature; revision?: number }>()
const workspace = ref<SpatialWorkspaceResponse | null>(null)
const loading = ref(true)
const submitting = ref(false)
const error = ref('')
const maskError = ref('')
const selectedId = ref<string | null>(null)
const satellite = ref(true)
const partitions = ref(true)
const crop = ref(true)
const opacity = ref(.72)
const touring = ref(false)
const quotaId = ref('')
const selectedRevision = ref<number | null>(null)
const viewingHistory = computed(() => selectedRevision.value !== null)
const selectedUnits = ref<string[]>([])
let scopeEdited = false
const map = ref<{ fitAll: () => void }>()
let timer: ReturnType<typeof setTimeout> | undefined
let tourTimer: ReturnType<typeof setInterval> | undefined
let submissionKey = crypto.randomUUID()
let disposed = false
let queryNumber = 0
const reducedMotion = ref(false)
let motionPreference: MediaQueryList | undefined
const selectable = computed(() => workspace.value?.available_units?.features ?? workspace.value?.units.features ?? [])
const features = computed(() => workspace.value?.units.features ?? [])
const hasDemand = computed(() => !!features.value.length && features.value.every((unit) => unit.properties.reference_demand_m3 != null))
const ranked = computed(() => [...features.value].sort((a, b) => hasDemand.value
  ? (b.properties.reference_demand_m3 ?? 0) - (a.properties.reference_demand_m3 ?? 0)
  : b.properties.candidate_area_mu - a.properties.candidate_area_mu))
const selected = computed(() => features.value.find((unit) => unit.properties.unit_id === selectedId.value))
const pending = computed(() => !viewingHistory.value && (workspace.value?.status === 'processing' || ['queued', 'running'].includes(workspace.value?.current_operation?.status ?? '')))
const maxValue = computed(() => Math.max(1, ...ranked.value.map((unit) => hasDemand.value ? unit.properties.reference_demand_m3 ?? 0 : unit.properties.candidate_area_mu)))
const tourIndex = computed(() => Math.max(0, ranked.value.findIndex((unit) => unit.properties.unit_id === selectedId.value)) + 1)
const selectedQuota = computed(() => workspace.value?.quota_options.find((quota) => quota.record_id === (workspace.value?.quota_record_id ?? quotaId.value)))
const badge = (value?: string | null) => ({ high: '高关注', medium: '中关注', low: '常规关注' })[value ?? ''] ?? ''
const amount = (unit: SpatialUnitFeature) => hasDemand.value ? (unit.properties.reference_demand_m3 ?? 0) / 10000 : unit.properties.candidate_area_mu
const width = (unit: SpatialUnitFeature) => `${Math.max(0, (hasDemand.value ? unit.properties.reference_demand_m3 ?? 0 : unit.properties.candidate_area_mu) / maxValue.value * 100)}%`

async function load() {
  const request = ++queryNumber
  clearTimeout(timer)
  try {
    const value = await api.spatialWorkspace(selectedRevision.value ?? undefined)
    if (disposed || request !== queryNumber) return
    workspace.value = value
    error.value = ''
    if (!quotaId.value || !value.quota_options.some((item) => item.record_id === quotaId.value)) quotaId.value = value.quota_record_id ?? value.quota_options[0]?.record_id ?? ''
    if (!scopeEdited) selectedUnits.value = value.selected_unit_ids?.length ? [...value.selected_unit_ids] : selectable.value.map((unit) => unit.properties.unit_id)
    if (!value.units.features.some((unit) => unit.properties.unit_id === selectedId.value)) selectedId.value = ranked.value[0]?.properties.unit_id ?? null
  } catch (reason) {
    if (!disposed && request === queryNumber) error.value = reason instanceof Error ? reason.message : '分区成果读取失败，请刷新重试。'
  } finally {
    if (!disposed && request === queryNumber) {
      loading.value = false
      if (pending.value) timer = setTimeout(load, error.value ? 8000 : 4000)
    }
  }
}
async function recalculate() {
  if (!quotaId.value || !selectedUnits.value.length || submitting.value || pending.value || viewingHistory.value || workspace.value?.can_run === false) return
  submitting.value = true
  error.value = ''
  stopTour()
  try {
    await api.runSpatialWorkspace(quotaId.value, submissionKey, selectedUnits.value)
    submissionKey = crypto.randomUUID()
    scopeEdited = false
    await load()
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '分区需水计算未提交，请重试。' }
  finally { submitting.value = false }
}
function toggleScope(id: string) {
  scopeEdited = true
  selectedUnits.value = selectedUnits.value.includes(id) ? selectedUnits.value.filter((item) => item !== id) : [...selectedUnits.value, id]
}
function selectAllScope() { scopeEdited = true; selectedUnits.value = selectable.value.map((unit) => unit.properties.unit_id) }
function switchVersion() { scopeEdited = false; stopTour(); void load() }
function stopTour() { clearInterval(tourTimer); tourTimer = undefined; touring.value = false }
function choose(id: string) { stopTour(); selectedId.value = id }
function toggleTour() {
  if (touring.value) { stopTour(); return }
  if (!ranked.value.length) return
  touring.value = true
  selectedId.value = ranked.value[0]!.properties.unit_id
  tourTimer = setInterval(() => {
    if (document.hidden) { stopTour(); return }
    const index = ranked.value.findIndex((unit) => unit.properties.unit_id === selectedId.value)
    selectedId.value = ranked.value[(index + 1) % ranked.value.length]!.properties.unit_id
  }, 4800)
}
function resetView() { stopTour(); selectedId.value = null; map.value?.fitAll() }
function download(format: 'csv' | 'geojson') {
  if (!workspace.value) return
  let content = ''
  if (format === 'geojson') content = JSON.stringify(workspace.value.units, null, 2)
  else {
    const fields = [['分析分区', '种植面积（亩）', '参考需水（m³）', '需水占比', '关注等级'], ...ranked.value.map(({ properties: unit }) => [unit.name, unit.candidate_area_mu, unit.reference_demand_m3 ?? '', unit.demand_share ?? '', badge(unit.attention_level)])]
    content = '\ufeff' + fields.map((row) => row.map((value) => `"${String(value).replaceAll('"', '""')}"`).join(',')).join('\r\n')
  }
  const href = URL.createObjectURL(new Blob([content], { type: format === 'csv' ? 'text/csv;charset=utf-8' : 'application/geo+json' }))
  const a = document.createElement('a'); a.href = href; a.download = `悦来分析分区-${workspace.value.source?.analysis_date ?? '成果'}.${format}`; a.click()
  setTimeout(() => URL.revokeObjectURL(href), 1000)
}
function updateMotion() { reducedMotion.value = motionPreference?.matches ?? false; if (reducedMotion.value) stopTour() }
watch(() => props.revision, () => { void load() })
onMounted(() => {
  motionPreference = window.matchMedia('(prefers-reduced-motion: reduce)')
  updateMotion(); motionPreference.addEventListener('change', updateMotion)
  void load()
})
onBeforeUnmount(() => { disposed = true; clearTimeout(timer); stopTour(); motionPreference?.removeEventListener('change', updateMotion) })
</script>

<template>
  <section class="spatial-workspace" aria-label="悦来空间成果工作台">
    <header class="spatial-heading">
      <div><span class="section-tag">SPATIAL INSIGHT · OGE</span><h2>看见种植分布，定位需水重点</h2><p>悦来灌区<span v-if="workspace?.source?.analysis_date"> · {{ workspace.source.analysis_date }}</span><span v-if="features.length"> · 本次成果 {{ features.length }} 个分析分区</span><span v-if="workspace?.source?.coverage_id"> · {{ workspace.source.coverage_id }}</span></p></div>
      <div class="spatial-actions"><label v-if="workspace?.versions?.length" class="spatial-version">成果版本<select v-model="selectedRevision" :disabled="loading || pending" aria-label="分区成果版本" @change="switchVersion"><option :value="null">最新成果</option><option v-for="version in workspace.versions" :key="version.revision" :value="version.revision">第 {{ version.revision }} 版</option></select></label><button type="button" class="save-local" :disabled="loading" @click="load">{{ loading ? '正在读取…' : '刷新成果' }}</button><button v-if="features.length" type="button" class="save-local" @click="download('csv')">导出分区表</button></div>
    </header>
    <p v-if="error" class="spatial-message is-error" role="alert">{{ error }}</p>
    <p v-if="pending" class="spatial-message is-running" role="status"><span class="spatial-pulse" />OGE 正在计算分区需水，完成后自动更新。<span v-if="workspace?.current_operation?.process_id" class="job-reference">{{ workspace.current_operation.process_id }}</span></p>
    <p v-if="workspace?.current_operation?.status === 'failed'" class="spatial-message is-error" role="alert">{{ workspace.current_operation.error_message || '本次计算未完成，可重新提交。' }}</p>
    <div v-if="features.length" class="spatial-metrics">
      <article><span>分析分区</span><strong><AnimatedMetric :value="workspace!.metrics.unit_count" :precision="0" /><small>个</small></strong><p>点击地图或列表查看详情</p></article>
      <article><span>本次范围种植面积</span><strong><AnimatedMetric :value="workspace!.metrics.candidate_area_mu" /><small>亩</small></strong><p>OGE 空间统计</p></article>
      <article v-if="hasDemand" class="metric-feature"><span>本次范围参考需水</span><strong><AnimatedMetric :value="workspace!.metrics.reference_demand_m3 / 10000" /><small>万 m³</small></strong><p>{{ selectedQuota?.value_m3_per_mu }} m³/亩 · 种植季定额</p></article>
      <article v-if="hasDemand"><span>重点关注分区</span><strong><AnimatedMetric :value="workspace!.metrics.high_count" :precision="0" /><small>个</small></strong><p>按本次分区需水占比分级</p></article>
    </div>
    <div class="spatial-layout">
      <div class="spatial-map-frame">
        <SpatialResultMap ref="map" :units="features" :boundary="boundary" :selected-id="selectedId" :mask="workspace?.mask" :show-mask="crop" :mask-opacity="opacity" :satellite="satellite" :show-units="partitions" @select="choose" @mask-error="maskError = $event" />
        <div class="spatial-map-toolbar" aria-label="空间图层控制">
          <label><input v-model="satellite" type="checkbox" />卫星底图</label>
          <label v-if="features.length"><input v-model="partitions" type="checkbox" />分析分区</label>
          <label v-if="workspace?.mask.available"><input v-model="crop" type="checkbox" />种植范围</label>
          <label v-if="workspace?.mask.available && crop" class="opacity-control">透明度<input v-model.number="opacity" type="range" min="0.15" max="1" step="0.05" aria-label="种植范围不透明度" /></label>
        </div>
        <div class="spatial-map-bottom">
          <span v-if="workspace?.mask.available" class="crop-legend"><i />OGE 提取种植范围</span>
          <button type="button" @click="resetView">全区视野</button>
        </div>
        <p v-if="maskError" class="mask-error" role="alert">{{ maskError }}</p>
        <div v-if="touring" class="tour-caption" role="status"><span class="tour-progress" />分区巡览 {{ tourIndex }} / {{ ranked.length }}<strong>{{ selected?.properties.name }}</strong></div>
      </div>
      <aside class="spatial-inspector">
        <header><div><span class="section-tag">REGIONAL COMPARISON</span><h3>{{ hasDemand ? '需水关注清单' : '种植面积分布' }}</h3></div><button v-if="ranked.length > 1 && !reducedMotion" type="button" class="tour-toggle" :class="{ active: touring }" @click="toggleTour">{{ touring ? 'Ⅱ 暂停' : '▶ 巡览' }}</button></header>
        <div v-if="ranked.length" class="spatial-ranking" aria-label="分析分区排行">
          <button v-for="(unit, index) in ranked" :key="unit.properties.unit_id" type="button" class="rank-unit" :class="{ selected: selectedId === unit.properties.unit_id }" :aria-pressed="selectedId === unit.properties.unit_id" @click="choose(unit.properties.unit_id)">
            <span class="rank-index">{{ String(index + 1).padStart(2, '0') }}</span><span class="rank-content"><span class="rank-label"><strong>{{ unit.properties.name }}</strong><small v-if="unit.properties.attention_level" :class="unit.properties.attention_level">{{ badge(unit.properties.attention_level) }}</small></span><span class="rank-value">{{ showNumber(amount(unit)) }} <small>{{ hasDemand ? '万 m³' : '亩' }}</small><em v-if="unit.properties.demand_share != null">{{ showNumber(unit.properties.demand_share * 100) }}%</em></span><span class="rank-track"><span :style="{ width: width(unit) }" /></span></span>
          </button>
        </div>
        <div v-else class="spatial-region-summary"><span class="summary-icon">◎</span><h4>悦来灌区</h4><p>在地图中查看分析范围，使用上方成果卡片管理需水结果和历史版本。</p></div>
        <Transition name="region-detail" mode="out-in"><section v-if="selected" :key="selected.properties.unit_id" class="spatial-unit-detail" aria-label="所选分区指标"><div class="detail-title"><span class="section-tag">当前选中</span><h4>{{ selected.properties.name }}</h4></div><dl><div><dt>种植面积</dt><dd>{{ showNumber(selected.properties.candidate_area_mu) }} <small>亩</small></dd></div><div v-if="selected.properties.reference_demand_m3 != null"><dt>参考需水</dt><dd>{{ showNumber(selected.properties.reference_demand_m3 / 10000) }} <small>万 m³</small></dd></div><div><dt>正类像元</dt><dd>{{ showNumber(selected.properties.positive_pixels) }}</dd></div><div><dt>有效观测</dt><dd>{{ showNumber(selected.properties.observed_pixels) }}</dd></div></dl></section></Transition>
      </aside>
    </div>
    <div v-if="selectable.length && !viewingHistory && workspace?.can_run !== false" class="spatial-scope"><div><strong>选择测算范围</strong><button class="text-action" type="button" :disabled="pending" @click="selectAllScope">选择全部</button></div><div class="spatial-scope-chips"><button v-for="unit in selectable" :key="unit.properties.unit_id" type="button" :class="{ active: selectedUnits.includes(unit.properties.unit_id) }" :aria-pressed="selectedUnits.includes(unit.properties.unit_id)" :disabled="pending" @click="toggleScope(unit.properties.unit_id)"><span>{{ selectedUnits.includes(unit.properties.unit_id) ? '✓' : '＋' }}</span>{{ unit.properties.name }}</button></div></div>
    <footer v-if="selectable.length && !viewingHistory && workspace?.can_run !== false" class="spatial-footer"><div class="spatial-quota-picker"><label>分区灌溉定额<select v-model="quotaId" aria-label="分区计算适用定额" :disabled="pending || submitting"><option v-for="quota in workspace?.quota_options" :key="quota.record_id" :value="quota.record_id">{{ quota.label }} · {{ quota.value_m3_per_mu }} m³/亩</option></select></label><button type="button" class="save-draft" :disabled="!quotaId || !selectedUnits.length || pending || submitting" @click="recalculate">{{ submitting ? '正在提交…' : pending ? '云端计算中' : '按所选范围测算' }}</button></div><button type="button" class="text-action" @click="download('geojson')">导出空间数据</button></footer>
    <p v-if="viewingHistory" class="spatial-history-caption">第 {{ workspace?.revision }} 版 · {{ dateTime(workspace?.updated_at) }}<button type="button" class="text-action" @click="selectedRevision = null; switchVersion()">返回最新成果</button></p>
    <details v-if="workspace?.source?.process_id" class="spatial-lineage"><summary>数据与计算记录</summary><dl><div><dt>分区统计任务</dt><dd>{{ workspace.source.process_id }}</dd></div><div v-if="workspace.source.service_name"><dt>统计服务</dt><dd>{{ workspace.source.service_name }}</dd></div><div v-if="workspace.source.raster_source_process_id"><dt>影像统计任务</dt><dd>{{ workspace.source.raster_source_process_id }}</dd></div><div v-if="workspace.current_operation?.process_id"><dt>需水分级任务</dt><dd>{{ workspace.current_operation.process_id }}</dd></div><div v-if="workspace.manifest_version"><dt>空间成果版本</dt><dd>{{ workspace.manifest_version }}</dd></div></dl></details>
  </section>
</template>

<style scoped>
.spatial-workspace { margin: 22px 0; border: 1px solid #dce5da; border-radius: 18px; overflow: hidden; background: #fff; box-shadow: 0 12px 35px rgba(27,69,47,.055); }
.spatial-heading { display: flex; align-items: center; justify-content: space-between; gap: 20px; padding: 26px 28px 22px; background: linear-gradient(115deg,#f6f8ef,#fff); }
.spatial-heading > div:first-child { min-width: 0; }
.spatial-heading h2 { margin: 8px 0; color: #173d2c; font: 600 25px/1.4 'Songti SC',STSong,serif; }
.spatial-heading p { overflow-wrap: anywhere; margin: 0; color: #77867d; font-size: 11px; }
.spatial-version { display: flex; align-items: center; gap: 7px; color: #77866c; font-size: 10px; }
.spatial-version select { padding: 7px; border: 1px solid #d2dec9; border-radius: 7px; background: #fff; color: #42623b; font-size: 11px; }
.spatial-history-caption { margin: 0; padding: 15px 24px; display: flex; align-items: center; gap: 18px; color: #718268; font-size: 11px; border-top: 1px solid #e4eadf; }
.spatial-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.spatial-metrics { display: grid; grid-template-columns: repeat(4,1fr); gap: 1px; background: #e3e9df; border-block: 1px solid #e3e9df; }
.spatial-metrics article { padding: 21px 26px; background: #fff; }
.spatial-metrics span { color: #6c8072; font-size: 11px; }
.spatial-metrics strong { display: block; margin: 9px 0; font-size: 29px; font-weight: 600; font-variant-numeric: tabular-nums; color: #1e4f38; }
.spatial-metrics strong :deep(span) { font-size: inherit; color: inherit; }
.spatial-metrics small { margin-left: 5px; font-size: 11px; font-weight: 400; }
.spatial-metrics p { margin: 0; color: #8a978c; font-size: 10px; }
.spatial-metrics article.metric-feature { background: #edf5ec; }
.spatial-layout { display: grid; grid-template-columns: minmax(0,1fr) 330px; }
.spatial-map-frame { position: relative; min-width: 0; overflow: hidden; }
.spatial-map-toolbar { position: absolute; z-index: 2; top: 16px; left: 60px; right: 16px; display: flex; align-items: center; justify-content: flex-end; flex-wrap: wrap; gap: 10px; pointer-events: none; }
.spatial-map-toolbar label { pointer-events: auto; display: flex; align-items: center; gap: 5px; padding: 8px 10px; border-radius: 8px; color: #244a34; background: rgba(255,255,255,.95); box-shadow: 0 3px 12px #173d2c16; font-size: 11px; }
.spatial-map-toolbar input[type=checkbox] { accent-color: #28704a; }
.opacity-control input { width: 70px; accent-color: #28704a; }
.spatial-map-bottom { position: absolute; bottom: 32px; left: 18px; right: 18px; display: flex; justify-content: space-between; align-items: center; gap: 10px; pointer-events: none; }
.spatial-map-bottom button { pointer-events: auto; border: 1px solid #d7e3d6; padding: 8px 12px; border-radius: 7px; background: #fff; color: #234c35; font-size: 11px; cursor: pointer; }
.crop-legend { display: flex; align-items: center; gap: 7px; background: #143b2be3; padding: 9px 11px; border-radius: 7px; color: #fff; font-size: 10px; }
.crop-legend i { width: 9px; height: 9px; background: #3ee296; border-radius: 2px; }
.spatial-inspector { border-left: 1px solid #e2e8de; background: #fcfdf9; }
.spatial-inspector > header { padding: 24px 21px 16px; display: flex; justify-content: space-between; align-items: center; }
.spatial-inspector h3 { margin: 6px 0 0; color: #244731; font-size: 17px; }
.spatial-inspector .section-tag { font-size: 9px; letter-spacing: .08em; }
.tour-toggle { border: 1px solid #cbdac8; border-radius: 7px; background: #f0f5e9; color: #39633c; font-size: 10px; padding: 7px 9px; cursor: pointer; }
.tour-toggle.active { color: #fff; border-color: #276146; background: #276146; }
.spatial-ranking { padding: 0 10px 10px; }
.rank-unit { width: 100%; display: flex; gap: 10px; padding: 13px 12px; border: 1px solid transparent; border-radius: 10px; background: transparent; text-align: left; color: #244731; cursor: pointer; transition: background .2s,border-color .2s; }
.rank-unit:hover { background: #f0f4e9; }
.rank-unit.selected { background: #eaf2df; border-color: #d3dfc1; }
.rank-index { font-size: 11px; font-variant-numeric: tabular-nums; color: #8d9e80; padding-top: 2px; }
.rank-content { flex: 1; min-width: 0; }
.rank-label { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.rank-label strong { font-size: 12px; }
.rank-label small { flex-shrink: 0; white-space: nowrap; min-width: 48px; text-align: center; font-size: 9px; padding: 3px 5px; border-radius: 4px; background: #e6eee5; color: #426847; }
.rank-label small.high { background: #f7e8c8; color: #936d26; }
.rank-label small.medium { background: #deeddf; color: #347147; }
.rank-value { display: block; margin: 8px 0; font-size: 17px; font-variant-numeric: tabular-nums; }
.rank-value small { font-size: 9px; color: #85937c; }
.rank-value em { float: right; color: #849579; font-size: 10px; font-style: normal; }
.rank-track { height: 4px; background: #e1e9da; display: block; border-radius: 3px; overflow: hidden; }
.rank-track > span { height: 100%; display: block; border-radius: 3px; background: linear-gradient(90deg,#8fb35e,#286747); transition: width .7s cubic-bezier(.22,1,.36,1); }
.spatial-unit-detail { margin: 5px 20px 20px; border-top: 1px solid #e1e8db; padding-top: 19px; }
.detail-title h4 { margin: 6px 0 14px; color: #254f38; font-size: 17px; }
.spatial-unit-detail dl { margin: 0; }
.spatial-unit-detail dl div { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 8px 0; font-size: 11px; }
.spatial-unit-detail dt { color: #88967e; }
.spatial-unit-detail dd { margin: 0; color: #345439; font-variant-numeric: tabular-nums; }
.spatial-unit-detail small { color: #8d9b83; font-size: 9px; }
.spatial-region-summary { padding: 50px 28px; text-align: center; }
.summary-icon { color: #a9b99a; font-size: 40px; }
.spatial-region-summary h4 { margin: 12px 0; color: #345c3d; font-size: 18px; }
.spatial-region-summary p { margin: 0; color: #87947f; font-size: 12px; line-height: 1.8; }
.spatial-scope { padding: 18px 24px; border-top: 1px solid #e0e7db; background: #fafcf6; }
.spatial-scope > div:first-child { display: flex; align-items: center; gap: 16px; margin-bottom: 10px; font-size: 11px; color: #49663c; }
.spatial-scope-chips { display: flex; flex-wrap: wrap; gap: 8px; }
.spatial-scope-chips button { display: flex; gap: 7px; padding: 8px 12px; border: 1px solid #dce5d5; border-radius: 7px; background: #fff; color: #6d7d60; font-size: 11px; cursor: pointer; }
.spatial-scope-chips button.active { background: #eaf3df; border-color: #aec695; color: #345b34; }
.spatial-scope-chips button:disabled { cursor: progress; opacity: .7; }
.spatial-footer { padding: 18px 24px; border-top: 1px solid #e0e7db; display: flex; justify-content: space-between; align-items: center; gap: 12px; }
.spatial-quota-picker { display: flex; align-items: flex-end; flex-wrap: wrap; gap: 12px; }
.spatial-quota-picker label { display: grid; gap: 6px; font-size: 10px; color: #78896c; }
.spatial-quota-picker select { max-width: 440px; border: 1px solid #d1ddc8; padding: 9px 10px; border-radius: 7px; background: #fff; color: #315237; font-size: 11px; }
.spatial-message { margin: 14px 24px; padding: 11px 14px; border-radius: 8px; font-size: 12px; }
.spatial-message.is-error { background: #fff2ed; color: #a4513d; }
.spatial-message.is-running { background: #eef5e8; color: #486d39; }
.spatial-pulse { display: inline-block; width: 6px; height: 6px; margin-right: 7px; border-radius: 50%; background: #6c9b48; animation: pulse 1.5s ease-in-out infinite; }
.job-reference { display: block; margin: 5px 0 0 16px; font: 10px monospace; opacity: .7; }
.spatial-lineage { margin: 0; padding: 14px 24px; border-top: 1px solid #edf0e9; color: #85917e; font-size: 10px; }
.spatial-lineage summary { cursor: pointer; }
.spatial-lineage dl { margin: 10px 0 0; }
.spatial-lineage dl div { display: grid; grid-template-columns: 100px minmax(0,1fr); margin-top: 6px; }
.spatial-lineage dd { margin: 0; overflow-wrap: anywhere; }
.mask-error { position: absolute; left: 18px; bottom: 75px; margin: 0; background: #fff3e8; color: #9b6636; font-size: 10px; padding: 8px 10px; border-radius: 7px; }
.tour-caption { position: absolute; left: 18px; top: 18px; z-index: 3; padding: 13px 18px 14px; border-radius: 9px; color: #dcefd9; background: #153f2eeb; box-shadow: 0 6px 18px #153f2e33; font-size: 10px; overflow: hidden; }
.tour-caption strong { display: block; color: #fff; font-size: 17px; margin-top: 6px; }
.tour-progress { position: absolute; height: 2px; bottom: 0; left: 0; background: #d2b86c; width: 100%; transform-origin: left; animation: tour 4.8s linear infinite; }
.region-detail-enter-active,.region-detail-leave-active { transition: opacity .16s, transform .16s; }
.region-detail-enter-from,.region-detail-leave-to { opacity: 0; transform: translateY(5px); }
@keyframes pulse { 50% { opacity: .35; } }
@keyframes tour { from { transform: scaleX(0); } to { transform: scaleX(1); } }
@media (max-width: 1000px) { .spatial-layout { grid-template-columns: minmax(0,1fr) 280px; } .spatial-heading h2 { font-size: 22px; } .spatial-metrics article { padding: 18px; } .spatial-metrics strong { font-size: 25px; } }
@media (max-width: 760px) { .spatial-heading { align-items: flex-start; padding: 21px 18px; } .spatial-heading h2 { font-size: 19px; } .spatial-heading .section-tag { font-size: 9px; } .spatial-metrics { grid-template-columns: repeat(2,1fr); } .spatial-layout { grid-template-columns: 1fr; } .spatial-inspector { border-left: 0; border-top: 1px solid #e2e8de; } .spatial-ranking { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); } .spatial-unit-detail { margin-top: 15px; } .spatial-footer { align-items: flex-start; flex-direction: column; } .spatial-quota-picker select { max-width: min(440px,75vw); } }
@media (max-width: 520px) { .spatial-ranking { grid-template-columns: minmax(0,1fr); } .rank-unit { padding-block: 15px; } .rank-label strong { font-size: 13px; } }
@media (prefers-reduced-motion: reduce) { *,*::before,*::after { animation: none !important; transition: none !important; scroll-behavior: auto !important; } }
</style>
