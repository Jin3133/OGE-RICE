<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import ReferenceAreaMap from '@/components/ReferenceAreaMap.vue'
import { irrigationMethodName, quotaProvinces, riceSeasonName, sampleAreaId, showNumber } from '@/lib/analysisData'
import { api } from '@/services/api'
import { useTaskDraftStore } from '@/stores/taskDraft'
import type { BusinessResultResponse, IrrigationQuotaRecord, ReferenceAreaFeature, ManagementUnitFeature, ManagementUnitType, ReferenceAreaFeatureCollection } from '@/types/api'
import type { AnalysisAreaSelection } from '@/types/map'

const collection = ref<ReferenceAreaFeatureCollection | null>(null)
const router = useRouter()
const taskDraft = useTaskDraftStore()
const loading = ref(true)
const error = ref('')
const selection = ref<AnalysisAreaSelection | null>(null)
const units = ref<ManagementUnitFeature[]>([])
const businessResults = ref<BusinessResultResponse[]>([])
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
const activeArea = ref(sampleAreaId)
const selectedArea = computed(() => collection.value?.features.find((f) => f.properties.area_id === activeArea.value))
const province = ref('42')
const catalogDate = ref('2025-08-16')
const catalogRows = ref<IrrigationQuotaRecord[]>([])
const catalogError = ref('')
const loadingCatalog = ref(false)
let lookup: AbortController | undefined

async function loadCatalog() {
  lookup?.abort()
  const signal = new AbortController()
  lookup = signal
  catalogRows.value = []
  catalogError.value = ''
  if (!catalogDate.value) { loadingCatalog.value = false; return }
  loadingCatalog.value = true
  try {
    const out = await api.irrigationQuotas({ province_code: province.value, analysis_date: catalogDate.value }, signal.signal)
    if (!signal.signal.aborted) catalogRows.value = out.records
  } catch {
    if (!signal.signal.aborted) catalogError.value = '定额库读取失败'
  } finally {
    if (!signal.signal.aborted) loadingCatalog.value = false
  }
}
watch([province, catalogDate], loadCatalog)

function selectRange(feature: ReferenceAreaFeature, openTask = false) {
  activeArea.value = feature.properties.area_id
  selection.value = { method: 'reference_area', geometry: feature.geometry,
    source_area_id: feature.properties.area_id, area_square_metres: feature.properties.area_square_metres }
  if (openTask) configureTask()
}

const selectionMethod = computed(() => {
  const labels = { reference_area: '采用参考区域', rectangle: '矩形框选', polygon: '多边形绘制' }
  return selection.value ? labels[selection.value.method] : '尚未选择'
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
  router.push('/tasks')
}

function configureUnitTask(unit: ManagementUnitFeature) {
  const unitResult = businessResults.value
    .flatMap((result) => result.units)
    .find((item) => item.unit_id === unit.properties.unit_id)
  taskDraft.setArea({
    method: 'polygon',
    geometry: unit.geometry,
    area_square_metres: unit.properties.area_square_metres,
    source_area_id: null,
    management_unit_id: unit.properties.unit_id,
    management_unit_revision: unit.properties.revision,
    candidate_area_square_metres: unitResult?.candidate_area_m2 ?? null,
  })
  router.push('/tasks')
}

onMounted(async () => {
  void loadCatalog()
  const [areas, managementUnits, results] = await Promise.allSettled([api.referenceAreas(), api.managementUnits(), api.businessResults()])
  if (areas.status === 'fulfilled') {
    collection.value = areas.value
    const sample = areas.value.features.find((f) => f.properties.area_id === sampleAreaId) ?? areas.value.features[0]
    if (sample) selectRange(sample)
  } else error.value = '分析范围读取失败'
  if (managementUnits.status === 'fulfilled') units.value = managementUnits.value.features
  if (results.status === 'fulfilled') businessResults.value = results.value.items
  loading.value = false
})
</script>

<template>
  <section class="reference-area-page">
    <div class="map-intro">
      <div><span class="section-tag">分析资源</span><h2>业务数据</h2><p>这里管理任务用到的分析范围、灌溉定额和灌区边界。</p></div>
    </div>
    <section class="resource-card">
      <div class="resource-title"><h3>分析范围</h3><span>{{ collection?.features.length ?? 0 }} 个可选范围</span></div>
      <div v-if="error" class="map-state is-error">{{ error }}</div>
      <div v-else class="map-layout">
        <div class="map-frame">
          <ReferenceAreaMap :collection="collection" :initial-selection="selection" :preferred-area-id="activeArea" @selection="selection = $event" />
        </div>
        <aside class="area-detail">
          <p v-if="loading">正在读取范围…</p>
          <div v-for="item in collection?.features" :key="item.id" class="range-record">
            <button type="button" class="link-button" @click="selectRange(item)">{{ item.properties.name }}</button>
            <span>{{ item.properties.area_type === 'technical_study_area' ? '分析样区' : '行政边界' }} · {{ showNumber(item.properties.area_square_metres / 1000000) }} km²</span>
            <button type="button" class="link-button" @click="selectRange(item, true)">用于分析</button>
          </div>
          <div v-if="selection" class="selection-summary has-selection">
            <div><span>当前范围</span><strong>{{ selectedArea?.properties.name ?? selectionMethod }}</strong></div>
            <div><span>面积</span><strong>{{ selectionArea }}</strong></div>
            <button type="button" @click="configureTask">配置分析任务</button>
          </div>
        </aside>
      </div>
    </section>

    <section class="resource-card">
      <div class="resource-title"><h3>水稻灌溉定额</h3><span>{{ catalogRows.length }} 条</span></div>
      <div class="resource-filters">
        <label>省份<select v-model="province"><option v-for="[code, name] in quotaProvinces" :key="code" :value="code">{{ name }}</option></select></label>
        <label>适用日期<input v-model="catalogDate" type="date" /></label>
      </div>
      <p v-if="loadingCatalog">正在读取定额…</p>
      <p v-else-if="catalogError" class="submit-error">{{ catalogError }} <button type="button" @click="loadCatalog">重试</button></p>
      <div v-else-if="catalogRows.length" class="quota-table-scroll">
        <table class="quota-table"><thead><tr><th>灌溉分区</th><th>稻季</th><th>灌溉方式</th><th>保证率</th><th>整季定额（m³/亩）</th><th>来源</th></tr></thead><tbody>
          <tr v-for="row in catalogRows" :key="row.id"><td>{{ row.zone_name }}</td><td>{{ riceSeasonName(row.season) }}</td><td>{{ irrigationMethodName(row.method) }}</td><td>P{{ row.assurance_pct }}</td><td><strong>{{ showNumber(row.value_m3_per_mu) }}</strong></td><td><a :href="row.standard.source_url" target="_blank" rel="noopener noreferrer">{{ row.standard.reference }}</a></td></tr>
        </tbody></table>
      </div>
      <p v-else>该省份和日期没有已录入的整季定额。</p>
    </section>
  </section>

  <details class="management-unit-panel">
    <summary><strong>管理边界</strong> · {{ units.length }} 个管理单元</summary>
    <div class="management-unit-grid">
      <div class="unit-list-card">
        <h3>已登记边界</h3>
        <p v-if="!units.length" class="history-empty">导入灌区或灌片边界后，可在这里选择并用于分析。</p>
        <article v-for="unit in units" :key="unit.id" class="unit-list-item">
          <div><strong>{{ unit.properties.name }}</strong><span>{{ unitTypeLabel(unit.properties.unit_type) }} · 第 {{ unit.properties.revision }} 版</span></div>
          <div><em>{{ unit.properties.status === 'active' ? '已启用' : '草稿' }}</em><span>{{ (unit.properties.area_square_metres / 1_000_000).toFixed(2) }} km²</span></div>
          <button type="button" @click="configureUnitTask(unit)">用于分析</button>
        </article>
      </div>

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
        <label class="file-picker"><span>边界文件</span><input type="file" accept=".json,.geojson,application/geo+json,application/json" @change="readGeometry" /><strong>{{ geometryFileName || '尚未选择 GeoJSON' }}</strong></label>
        <label><span>存储状态</span><select v-model="unitForm.status"><option value="draft">草稿（推荐）</option><option value="active">启用</option></select></label>
        <p class="scope-warning">灌片必须直接挂在灌区下；自定义单元可挂在灌区或灌片下，且子级边界不能超出父级范围。</p>
        <button type="submit" :disabled="!canImport || importing">{{ importing ? '正在校验并保存…' : '校验并保存第1版' }}</button>
        <p v-if="importMessage" class="saved-message">{{ importMessage }}</p>
        <p v-if="importError" class="submit-error">{{ importError }}</p>
      </form>
    </div>
  </details>
</template>
