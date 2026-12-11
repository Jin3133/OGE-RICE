<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import ReferenceAreaMap from '@/components/ReferenceAreaMap.vue'
import BusinessResultMap from '@/components/BusinessResultMap.vue'
import { irrigationMethodName, quotaProvinces, riceSeasonName, sampleAreaId, showNumber } from '@/lib/analysisData'
import { api } from '@/services/api'
import { useTaskDraftStore } from '@/stores/taskDraft'
import type { IrrigationQuotaRecord, ManagementUnitFeature, ManagementUnitType, ReferenceAreaFeature, ReferenceAreaFeatureCollection } from '@/types/api'
import type { AnalysisAreaSelection } from '@/types/map'

const collection = ref<ReferenceAreaFeatureCollection | null>(null)
const router = useRouter()
const taskDraft = useTaskDraftStore()
const loading = ref(true)
const referenceError = ref('')
const unitsError = ref('')
const selection = ref<AnalysisAreaSelection | null>(null)
const units = ref<ManagementUnitFeature[]>([])
const unitSearch = ref('')
const unitFilter = ref('')
const satellite = ref(true)
const selectedBoundaryId = ref(sampleAreaId)
type Boundary = ManagementUnitFeature | ReferenceAreaFeature
function isReference(boundary: Boundary): boundary is ReferenceAreaFeature {
  return 'area_id' in boundary.properties
}
function boundaryId(boundary: Boundary) {
  return isReference(boundary) ? boundary.properties.area_id : boundary.properties.unit_id
}
function boundaryLabel(boundary: Boundary) {
  if (!isReference(boundary)) return unitTypeLabel(boundary.properties.unit_type)
  return boundary.properties.area_type === 'technical_study_area' ? '分析样区' : '行政参考范围'
}
function matchesSearch(boundary: Boundary) {
  return boundary.properties.name.toLocaleLowerCase().includes(unitSearch.value.trim().toLocaleLowerCase())
}
const filteredUnits = computed(() => units.value.filter((unit) =>
  (!unitFilter.value || unit.properties.unit_type === unitFilter.value) && matchesSearch(unit),
))
const filteredAreas = computed(() => !unitFilter.value || unitFilter.value === 'reference_area'
  ? (collection.value?.features ?? []).filter(matchesSearch)
  : [],
)
const visibleBoundaries = computed(() => [...filteredAreas.value, ...filteredUnits.value])
const selectedBoundary = computed(() => visibleBoundaries.value.find((boundary) => boundaryId(boundary) === selectedBoundaryId.value)
  ?? visibleBoundaries.value[0],
)
const province = ref('42')
const catalogDate = ref('2025-08-16')
const catalogRows = ref<IrrigationQuotaRecord[]>([])
const catalogError = ref('')
const loadingCatalog = ref(false)
let quotaRequest: AbortController | undefined

async function loadCatalog() {
  quotaRequest?.abort()
  const request = new AbortController()
  quotaRequest = request
  catalogRows.value = []
  catalogError.value = ''
  loadingCatalog.value = Boolean(catalogDate.value)
  if (!loadingCatalog.value) return
  try {
    const catalog = await api.irrigationQuotas(
      { province_code: province.value, analysis_date: catalogDate.value, scope: 'seasonal' },
      request.signal,
    )
    if (!request.signal.aborted) catalogRows.value = catalog.records
  } catch {
    if (!request.signal.aborted) catalogError.value = '定额库读取失败'
  } finally {
    if (!request.signal.aborted) loadingCatalog.value = false
  }
}
watch([province, catalogDate], loadCatalog, { immediate: true })
onBeforeUnmount(() => quotaRequest?.abort())
const importing = ref(false)
const importError = ref('')
const importMessage = ref('')
const geometry = ref<ManagementUnitFeature['geometry'] | null>(null)
const geometryFileName = ref('')
const unitForm = reactive({
  name: '',
  unitType: 'irrigation_district' as ManagementUnitType,
  parentKey: '',
  validStart: '2025-01-01',
  validEnd: '2025-12-31',
  sourceTitle: '',
  sourceUrl: '',
  qualityStatement: '',
  status: 'draft' as 'draft' | 'active',
})
const activeAreaId = computed(() => {
  const boundary = selectedBoundary.value
  return boundary && isReference(boundary) ? boundary.properties.area_id : sampleAreaId
})
const setReferenceArea = (area: ReferenceAreaFeature): AnalysisAreaSelection => ({
  method: 'reference_area',
  geometry: area.geometry,
  source_area_id: area.properties.area_id,
  area_square_metres: area.properties.area_square_metres,
})
const selectionMethod = computed(() => {
  const labels = { reference_area: '采用参考区域', management_unit: '采用管理单元', rectangle: '矩形框选', polygon: '多边形绘制' }
  return selection.value ? labels[selection.value.method] : '选择分析范围'
})
const selectionArea = computed(() => {
  if (!selection.value) return '—'
  const squareKilometres = selection.value.area_square_metres / 1_000_000
  const prefix = selection.value.method === 'reference_area' ? '' : '约 '
  return squareKilometres >= 1
    ? `${prefix}${squareKilometres.toFixed(2)} km²`
    : `${prefix}${(selection.value.area_square_metres / 10_000).toFixed(2)} 公顷`
})
const availableParents = computed(() => units.value.filter((unit) => {
  if (unitForm.unitType === 'management_zone') return unit.properties.unit_type === 'irrigation_district'
  if (unitForm.unitType === 'custom') return ['irrigation_district', 'management_zone'].includes(unit.properties.unit_type)
  return false
}))
const canImport = computed(() => Boolean(
  unitForm.name.trim().length >= 2
  && geometry.value
  && unitForm.sourceTitle.trim().length >= 2
  && unitForm.qualityStatement.trim().length >= 2
  && unitForm.validStart
  && unitForm.validEnd
  && unitForm.validStart <= unitForm.validEnd
  && (unitForm.unitType === 'irrigation_district' || unitForm.parentKey),
))

function unitTypeLabel(value: ManagementUnitType) {
  return { irrigation_district: '灌区', management_zone: '灌片', custom: '自定义单元' }[value]
}

function readGeometry(event: Event) {
  importError.value = ''
  const file = (event.target as HTMLInputElement).files?.[0]
  if (!file) return
  const reader = new FileReader()
  reader.onload = () => {
    try {
      const value = JSON.parse(String(reader.result)) as { type?: string; geometry?: ManagementUnitFeature['geometry']; features?: Array<{ geometry: ManagementUnitFeature['geometry'] }> }
      const candidate = value.type === 'FeatureCollection' ? value.features?.[0]?.geometry : value.type === 'Feature' ? value.geometry : value as ManagementUnitFeature['geometry']
      if (!candidate || !['Polygon', 'MultiPolygon'].includes(candidate.type)) throw new Error('仅支持Polygon或MultiPolygon')
      geometry.value = candidate
      geometryFileName.value = file.name
    } catch (reason) {
      geometry.value = null
      geometryFileName.value = ''
      importError.value = reason instanceof Error ? `GeoJSON无法读取：${reason.message}` : 'GeoJSON无法读取'
    }
  }
  reader.readAsText(file)
}

async function importUnit() {
  if (!canImport.value || !geometry.value) return
  importing.value = true
  importError.value = ''
  importMessage.value = ''
  const parent = units.value.find((unit) => `${unit.properties.unit_id}@${unit.properties.revision}` === unitForm.parentKey)
  try {
    const created = await api.createManagementUnit({
      name: unitForm.name.trim(),
      unit_type: unitForm.unitType,
      valid_start: unitForm.validStart,
      valid_end: unitForm.validEnd,
      parent: parent ? { unit_id: parent.properties.unit_id, revision: parent.properties.revision } : null,
      geometry: geometry.value,
      source_title: unitForm.sourceTitle.trim(),
      source_url: unitForm.sourceUrl.trim() || null,
      quality_status: 'unverified',
      quality_statement: unitForm.qualityStatement.trim(),
      status: unitForm.status,
      changed_by: 'local.operator',
    }, crypto.randomUUID())
    units.value = [created, ...units.value]
    importMessage.value = `${created.properties.name}已保存为第1版`
    unitForm.name = ''
    unitForm.parentKey = ''
    unitForm.sourceTitle = ''
    unitForm.sourceUrl = ''
    unitForm.qualityStatement = ''
    geometry.value = null
    geometryFileName.value = ''
  } catch (reason) {
    importError.value = reason instanceof Error ? reason.message : '管理单元导入失败'
  } finally {
    importing.value = false
  }
}

function configureTask() {
  if (!selection.value) return
  taskDraft.setArea(selection.value)
  router.push({ path: '/tasks', query: { scope: 'selected' } })
}

function configureBoundaryTask(boundary: Boundary) {
  if (isReference(boundary)) {
    selection.value = setReferenceArea(boundary)
  } else {
    if (boundary.properties.status !== 'active') return
    selection.value = {
      method: 'management_unit',
      geometry: boundary.geometry,
      area_square_metres: boundary.properties.area_square_metres,
      source_area_id: null,
      management_unit_id: boundary.properties.unit_id,
      management_unit_revision: boundary.properties.revision,
    }
  }
  configureTask()
}

onMounted(async () => {
  const [areas, managementUnits] = await Promise.allSettled([api.referenceAreas(), api.managementUnits()])
  if (areas.status === 'fulfilled') collection.value = areas.value
  else referenceError.value = '参考范围读取失败。'
  if (managementUnits.status === 'fulfilled') units.value = managementUnits.value.features
  else unitsError.value = '管理单元读取失败。'
  loading.value = false
})
</script>

<template>
  <section class="screen spatial-screen">
    <header class="screen-heading"><div><h1>空间数据</h1><p>查询分析范围、灌区边界和水稻灌溉定额</p></div></header>
    <div class="list-toolbar">
      <div class="filter-pills" aria-label="空间数据类型">
        <button :aria-pressed="!unitFilter" @click="unitFilter = ''">全部</button>
        <button :aria-pressed="unitFilter === 'reference_area'" @click="unitFilter = 'reference_area'">参考范围</button>
        <button :aria-pressed="unitFilter === 'irrigation_district'" @click="unitFilter = 'irrigation_district'">灌区</button>
        <button :aria-pressed="unitFilter === 'management_zone'" @click="unitFilter = 'management_zone'">灌片</button>
        <button :aria-pressed="unitFilter === 'custom'" @click="unitFilter = 'custom'">自定义</button>
      </div>
      <input v-model="unitSearch" type="search" aria-label="搜索范围和管理单元" placeholder="搜索样区、灌区或灌片" />
    </div>
    <div class="spatial-browser">
      <section class="spatial-unit-list" aria-label="范围与管理单元列表">
        <h2>范围与管理单元</h2>
        <p v-if="loading" role="status">正在读取边界…</p>
        <p v-if="referenceError" role="alert">{{ referenceError }}</p>
        <p v-if="unitsError" role="alert">{{ unitsError }}</p>
        <p v-if="!loading && !visibleBoundaries.length">{{ unitSearch || unitFilter ? '没有符合筛选条件的边界。' : '导入边界后可在这里查看。' }}</p>
        <button v-for="boundary in visibleBoundaries" :key="boundary.id" type="button" class="result-unit-row" :aria-pressed="selectedBoundary?.id === boundary.id" @click="selectedBoundaryId = boundaryId(boundary)">
          <span><strong>{{ boundary.properties.name }}</strong><small>{{ boundaryLabel(boundary) }} · 第 {{ boundary.properties.revision }} 版</small></span>
          <span aria-hidden="true">›</span>
        </button>
      </section>
      <div class="result-map-workspace">
        <BusinessResultMap :units="filteredUnits" :references="filteredAreas" :selected-id="selectedBoundary && boundaryId(selectedBoundary)" :satellite="satellite" @select="selectedBoundaryId = $event" />
        <div class="result-map-controls"><label><input v-model="satellite" type="checkbox" />卫星影像</label></div>
      </div>
    </div>
    <section v-if="selectedBoundary" class="scope-strip spatial-selected" aria-label="边界详情">
      <div>
        <strong>{{ selectedBoundary.properties.name }}</strong>
        <p>{{ selectedBoundary.properties.source_title }} · 第 {{ selectedBoundary.properties.revision }} 版 · {{ showNumber(selectedBoundary.properties.area_square_metres / 1_000_000) }} km²
          <span v-if="!isReference(selectedBoundary)"> · {{ selectedBoundary.properties.valid_start }} 至 {{ selectedBoundary.properties.valid_end }}</span>
        </p>
      </div>
      <button v-if="isReference(selectedBoundary) || selectedBoundary.properties.status === 'active'" class="save-draft" type="button" @click="configureBoundaryTask(selectedBoundary)">用于新建任务</button>
    </section>
  </section>
  <section class="screen spatial-secondary quota-catalog">
    <header class="inline-heading"><h2>水稻灌溉定额</h2><span>{{ catalogRows.length }} 条记录</span></header>
    <div class="resource-filters">
      <label>省份 <select v-model="province"><option v-for="[code, name] in quotaProvinces" :key="code" :value="code">{{ name }}</option></select></label>
      <label>适用日期 <input v-model="catalogDate" type="date" /></label>
    </div>
    <p v-if="loadingCatalog" role="status">正在读取定额…</p>
    <p v-else-if="catalogError" class="screen-notice" role="alert">{{ catalogError }} <button type="button" class="text-action" @click="loadCatalog">重试</button></p>
    <p v-else-if="!catalogRows.length">{{ catalogDate ? '未查到该日期适用的整季定额。' : '选择日期以查询定额。' }}</p>
    <div v-else class="table-scroll quota-table-scroll">
      <table class="line-table quota-table">
        <thead><tr><th>灌溉分区</th><th>稻季</th><th>灌溉方式</th><th>保证率</th><th>整季定额（m³/亩）</th><th>来源</th></tr></thead>
        <tbody>
          <tr v-for="row in catalogRows" :key="row.id">
            <td>{{ row.zone_name }}</td><td>{{ riceSeasonName(row.season) }}</td><td>{{ irrigationMethodName(row.method) }}</td><td>P{{ row.assurance_pct }}</td><td><strong>{{ showNumber(row.value_m3_per_mu) }}</strong></td>
            <td><a :href="row.standard.source_url" target="_blank" rel="noopener noreferrer">{{ row.standard.reference }}</a></td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
  <details class="screen spatial-secondary">
    <summary>手绘分析范围</summary>
    <div class="map-layout">
      <div class="map-frame">
        <ReferenceAreaMap :collection="collection" :initial-selection="selection" :preferred-area-id="activeAreaId" @selection="selection = $event" />
      </div>
      <aside class="area-detail">
        <div class="selection-summary" :class="{ 'has-selection': selection }">
          <div><span>任务分析范围</span><strong>{{ selectionMethod }}</strong></div>
          <div><span>范围面积</span><strong>{{ selectionArea }}</strong></div>
          <p v-if="!selection">在地图上采用参考范围，或绘制自己的分析区。</p>
          <button type="button" :disabled="!selection" @click="configureTask">配置分析任务</button>
        </div>
      </aside>
    </div>
  </details>
  <details class="screen spatial-secondary">
    <summary>导入管理单元</summary>
      <form class="unit-import-card" @submit.prevent="importUnit">
        <h3>导入 GeoJSON 边界</h3>
        <label><span>单元名称</span><input v-model.trim="unitForm.name" placeholder="例如：某灌区" /></label>
        <div class="form-grid">
          <label><span>单元类型</span><select v-model="unitForm.unitType" @change="unitForm.parentKey = ''"><option value="irrigation_district">灌区（根节点）</option><option value="management_zone">灌片</option><option value="custom">自定义单元</option></select></label>
          <label v-if="unitForm.unitType !== 'irrigation_district'"><span>父级单元</span><select v-model="unitForm.parentKey"><option value="">请选择</option><option v-for="parent in availableParents" :key="parent.id" :value="`${parent.properties.unit_id}@${parent.properties.revision}`">{{ parent.properties.name }} · v{{ parent.properties.revision }}</option></select></label>
        </div>
        <div class="form-grid"><label><span>有效期开始</span><input v-model="unitForm.validStart" type="date" /></label><label><span>有效期结束</span><input v-model="unitForm.validEnd" type="date" /></label></div>
        <label><span>数据来源</span><input v-model.trim="unitForm.sourceTitle" placeholder="提供单位、文件名或公开来源" /></label>
        <label><span>来源链接（可选）</span><input v-model.trim="unitForm.sourceUrl" placeholder="https://" /></label>
        <label><span>质量说明</span><textarea v-model.trim="unitForm.qualityStatement" rows="3" placeholder="边界年份、精度、是否核验及已知限制" /></label>
        <label class="file-picker"><span>边界文件</span><input type="file" accept=".json,.geojson,application/geo+json,application/json" @change="readGeometry" /><strong>{{ geometryFileName || '选择 GeoJSON 文件' }}</strong></label>
        <label><span>存储状态</span><select v-model="unitForm.status"><option value="draft">草稿（推荐）</option><option value="active">启用</option></select></label>
        <p class="scope-warning">灌片必须直接挂在灌区下；自定义单元可挂在灌区或灌片下，且子级边界不能超出父级范围。</p>
        <button type="submit" :disabled="!canImport || importing">{{ importing ? '正在校验并保存…' : '校验并保存第1版' }}</button>
        <p v-if="importMessage" class="saved-message">{{ importMessage }}</p>
        <p v-if="importError" class="submit-error">{{ importError }}</p>
      </form>
  </details>
</template>

<style scoped>
.quota-catalog { padding: 12px 0 16px; }
.quota-catalog .inline-heading > span { font-size: 13px; color: var(--muted); }
</style>
