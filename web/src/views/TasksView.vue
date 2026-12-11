<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import GeoJSON from 'ol/format/GeoJSON'
import { getArea } from 'ol/sphere'

import ReferenceAreaMap from '@/components/ReferenceAreaMap.vue'
import ModelOperationStatus from '@/components/ModelOperationStatus.vue'
import YuelaiAssessmentPanel from '@/components/YuelaiAssessmentPanel.vue'
import { irrigationMethodName, quotaProvinces, riceSeasonName, riceSeasons, sampleAreaId, showNumber, yuelaiAreaId } from '@/lib/analysisData'
import TaskLoopPreview from '@/components/TaskLoopPreview.vue'
import { ApiRequestError, api } from '@/services/api'
import { dateTime, operationLabels, stageLabel, stages } from '@/services/taskLabels'
import { useTaskDraftStore, type TaskConfiguration } from '@/stores/taskDraft'
import type { AnalysisTaskDraftResponse, IrrigationQuotaRecord, ManagementUnitFeature, ModelPipelineCreate, ModelPipelineOperationResponse, OgeAssessment, OgeLiveOperation, ReferenceAreaFeature, ReferenceAreaFeatureCollection, TaskScopeRecommendation, YuelaiAssessment } from '@/types/api'
import type { AnalysisAreaSelection } from '@/types/map'

const taskDraft = useTaskDraftStore()
const route = useRoute()
const router = useRouter()
const step = ref(0)
const stepLabels = ['确认范围', '配置参数', '核对提交']
const draftTab = ref<'local' | 'server'>('local')
const operations = ref<ModelPipelineOperationResponse[]>([])
const operationsLoading = ref(true)
const operationsError = ref('')
const localPipelineEnabled = ref(false)
const spatial = ref<import('@/types/spatialWorkspace').SpatialWorkspaceResponse | null>(null)
const spatialStatus = computed(() => spatial.value?.current_operation?.status ?? 'succeeded')
const statusFilter = ref('')
const search = ref('')
const operationId = computed(() => typeof route.query.operation === 'string' ? route.query.operation : '')
const showActionPreview = computed(() => import.meta.env.DEV && route.query.preview === 'task-actions')
const actionPreviewRows = [
  { name: '中稻参数草稿', status: 'draft', label: '草稿', action: '继续编辑' },
  { name: '中稻整季分析', status: 'ready', label: '已保存', action: '运行分析' },
  { name: '江夏影像统计', status: 'running', label: '运行中', action: '查看进度' },
  { name: '江夏整季测算', status: 'succeeded', label: '已完成', action: '查看本次成果' },
  { name: '江夏补充分析', status: 'failed', label: '失败', action: '查看失败原因' },
]
const loopTask = computed(() => {
  if (!import.meta.env.DEV) return null
  const { loop, revision } = route.query
  if (typeof loop !== 'string' || typeof revision !== 'string' || !/^[1-9]\d*$/.test(revision)) return null
  return { id: loop, revision: Number(revision) }
})
const manifest = ref<ModelPipelineCreate | null>(null)
const manifestName = ref('')
const manifestError = ref('')
let runKey = crypto.randomUUID()
const collection = ref<ReferenceAreaFeatureCollection | null>(null)
const loadError = ref('')
const historyError = ref('')
const loadingHistory = ref(false)
const draftPicker = ref<HTMLDialogElement | null>(null)
const editing = ref(false)
const editorKey = ref(0)
const savedEditorState = ref('')
const backendDrafts = ref<AnalysisTaskDraftResponse[]>([])
const managementUnits = ref<ManagementUnitFeature[]>([])
const unitsLoading = ref(false)
const unitsError = ref('')
const savedMessage = ref('')
const submitError = ref('')
const submitting = ref(false)
const changeReason = ref('')
const restoring = ref(false)
const scopeRecommendation = ref<TaskScopeRecommendation | null>(null)
const scopeLoading = ref(false)
const scopeError = ref('')
const editingBoundary = ref(false)
const boundaryImportError = ref('')
let scopeRequest: AbortController | undefined
const form = reactive<TaskConfiguration>({ ...taskDraft.configuration })
const assessment = ref<OgeAssessment | null>(null)
const yuelaiAssessment = ref<YuelaiAssessment | null>(null)
const yuelaiOperation = ref<OgeLiveOperation | null>(null)
const quotaRows = ref<IrrigationQuotaRecord[]>([])
const seasonalZoneRows = ref<IrrigationQuotaRecord[]>([])
const loadingQuota = ref(false)
const quotaError = ref('')
const manualQuota = ref(!form.quotaRecordId && form.quotaM3PerMu !== null)
let quotaRequest: AbortController | undefined
const editorState = computed(() => JSON.stringify([form, taskDraft.area, manualQuota.value]))
const editableDrafts = computed(() => backendDrafts.value.filter((draft) => draft.status === 'draft'))
const previewQuotaId = 'hubei-db42-1528-1-2019.jianghan_plain.middle_rice.flooding.p50'
function isLoopSample(draft: AnalysisTaskDraftResponse) {
  return import.meta.env.DEV && draft.area.method === 'reference_area' && draft.area.source_area_id === sampleAreaId &&
    draft.analysis_year === 2025 && draft.analysis_start === '2025-08-16' && draft.analysis_end === '2025-10-05' &&
    draft.season === 'middle_rice' && draft.quota_scope === 'seasonal' && draft.quota_record_id === previewQuotaId
}
const registeredSample = computed(() => editableDrafts.value.find((draft) =>
  draft.draft_id === taskDraft.registered?.draftId && draft.revision === taskDraft.registered?.revision && isLoopSample(draft),
))
const unitGroups = [
  { type: 'irrigation_district', label: '灌区' },
  { type: 'management_zone', label: '灌片' },
  { type: 'custom', label: '自定义管理单元' },
] as const
const selectedUnit = computed(() => managementUnits.value.find((unit) =>
  unit.properties.unit_id === taskDraft.area?.management_unit_id &&
  unit.properties.revision === taskDraft.area?.management_unit_revision,
))
const selectedReference = computed(() => collection.value?.features.find(
  (area) => area.properties.area_id === taskDraft.area?.source_area_id,
))
const sampleSelected = computed(() => selectedReference.value?.properties.area_id === sampleAreaId)
const reviewRunEligibility = computed(() => {
  if (selectedReference.value?.properties.area_id === yuelaiAreaId && taskDraft.area?.method === 'reference_area') {
    return '保存后可运行本任务，系统将采用任务选择的整季定额生成对应成果。'
  }
  if (!sampleSelected.value || taskDraft.area?.method !== 'reference_area') {
    return '当前范围可以保存；已接入的云端样区为悦来灌区和江夏 1 公里样区。'
  }
  if (form.periodStart !== '2025-08-16' || form.periodEnd !== '2025-10-05') {
    return '首轮验收使用 2025-08-16 至 2025-10-05 两景影像。其他日期可以保存。'
  }
  if (form.season !== 'middle_rice' || form.quotaScope !== 'seasonal' || !form.quotaRecordId) {
    return '首轮验收需选择中稻整季，并采用定额库中适用的正式定额。'
  }
  return '已匹配江夏中稻整季验收条件。'
})
const knownArea = computed(() => form.analysisYear !== 2025 ? undefined
  : selectedReference.value?.properties.area_id === yuelaiAreaId ? yuelaiAssessment.value?.source.candidate_area_m2
    : sampleSelected.value ? assessment.value?.source.candidate_area_m2 : undefined)
const quotaZones = computed(() => {
  const zones = new Map([...seasonalZoneRows.value, ...quotaRows.value].map((record) => [record.zone_code, record.zone_name]))
  if (form.quotaZone && !zones.has(form.quotaZone)) {
    const suggested = scopeRecommendation.value
    const reference = selectedReference.value?.properties
    zones.set(form.quotaZone, suggested?.zone_code === form.quotaZone && suggested.zone_name
      ? suggested.zone_name : reference?.quota_zone_code === form.quotaZone && reference.quota_zone_name
        ? reference.quota_zone_name : form.quotaZone)
  }
  return [...zones]
})
const selectableProvinces = computed(() => {
  const regions = new Map<string, string>(quotaProvinces)
  const suggested = scopeRecommendation.value
  if (suggested?.province_code && suggested.province_name) regions.set(suggested.province_code, suggested.province_name)
  if (form.quotaProvince && !regions.has(form.quotaProvince)) regions.set(form.quotaProvince, form.quotaProvince)
  return [...regions]
})
const quotas = computed(() => quotaRows.value.filter((record) =>
  (!form.quotaZone || record.zone_code === form.quotaZone)
  && (record.season === form.season || (record.season === 'unspecified' && form.season === 'single_season_rice'))
  && (!record.standard.effective_to || form.periodEnd <= record.standard.effective_to),
))
const recommendedQuota = computed(() => form.quotaZone && form.quotaScope === 'seasonal'
  ? quotas.value.find((record) => record.assurance_pct === 50 && ['flooding', 'general'].includes(record.method))
  : undefined)
const selectedQuota = computed(() => quotas.value.find((record) => record.id === form.quotaRecordId))
const quotaValue = computed(() => manualQuota.value ? form.quotaM3PerMu : selectedQuota.value?.value_m3_per_mu ?? null)
const quotaSource = computed(() => {
  if (manualQuota.value) return form.quotaSource
  const record = selectedQuota.value
  return record ? `${record.standard.reference} · ${record.source_locator}` : ''
})
const quotaVersion = computed(() => manualQuota.value ? form.quotaVersion?.trim() : selectedQuota.value?.id)
const demand = computed(() => knownArea.value == null || quotaValue.value == null
  ? null : knownArea.value * 0.0015 * quotaValue.value)
const stageCode = computed(() => form.quotaScope === 'seasonal' ? 'full_season' : form.growthStage)
const stageName = computed(() => form.quotaScope === 'seasonal' ? '整季' : stageLabel(form.growthStage))
const isCustomArea = computed(() => ['rectangle', 'polygon'].includes(taskDraft.area?.method ?? ''))
const selectionName = computed(() => {
  const area = taskDraft.area
  if (!area) return null
  if (area.display_name) return area.display_name
  if (area.method === 'management_unit') return selectedUnit.value?.properties.name ?? '已登记管理单元'
  if (area.method === 'reference_area') return selectedReference.value?.properties.name ?? '已登记分析范围'
  return scopeRecommendation.value?.region_name
    ? `${scopeRecommendation.value.region_name} · 自定义分析区` : '自定义分析区'
})
const scopeSelection = computed(() => selectedReference.value ? `ref:${selectedReference.value.properties.area_id}`
  : selectedUnit.value ? `unit:${selectedUnit.value.id}` : '')
const stageSuggestion = computed(() => scopeRecommendation.value?.recommended_stage)
const quotaGeo = computed(() => {
  const suggested = scopeRecommendation.value
  const reference = selectedReference.value?.properties
  return {
    province: suggested?.province_code ?? reference?.administrative_code?.slice(0, 2) ?? '',
    zone: suggested?.zone_code ?? reference?.quota_zone_code ?? '',
  }
})
const regionCaption = computed(() => scopeRecommendation.value?.region_name
  ?? (selectedReference.value?.properties.administrative_code ? selectedReference.value.properties.name : ''))

function operationRegion(task: ModelPipelineOperationResponse) {
  return task.unit_ids?.map((id) => managementUnits.value.find((unit) => unit.properties.unit_id === id)?.properties.name ?? id).join('、') || '—'
}

const filteredOperations = computed(() => operations.value.filter((task) =>
  (!statusFilter.value || task.status === statusFilter.value) &&
  [task.task_name, task.scene_id, task.operation_id, operationRegion(task)].join(' ').toLowerCase().includes(search.value.trim().toLowerCase()),
))
const showSample = computed(() => !!assessment.value && (!statusFilter.value || statusFilter.value === 'succeeded')
  && '江夏 1 公里样区 中稻用水'.includes(search.value.trim()))
const yuelaiStatus = computed(() => yuelaiOperation.value?.status ?? 'succeeded')
const showYuelai = computed(() => !!(yuelaiAssessment.value || yuelaiOperation.value)
  && (!statusFilter.value || statusFilter.value === yuelaiStatus.value)
  && '悦来灌区 2025 单季稻 海门 江苏'.includes(search.value.trim()))
const savedRuns = ref<OgeLiveOperation[]>([])
const savedRunError = ref('')
const savedStatusError = ref('')
const runningDraft = ref('')
const savedRunKeys = new Map<string, string>()
let savedRunTimer: ReturnType<typeof setTimeout> | undefined
let tasksDisposed = false
const draftRun = (draft: AnalysisTaskDraftResponse) => savedRuns.value.find((run) => run.task?.draft_id === draft.draft_id)
const draftStatus = (draft: AnalysisTaskDraftResponse) => {
  const run = draftRun(draft)
  return run?.task?.revision === draft.revision ? run.status : 'draft'
}
const draftResultRoute = (draftId: string) => ({ path: '/results', query: { task: yuelaiAreaId, draft: draftId } })
function isYuelaiDraft(draft: AnalysisTaskDraftResponse) {
  return draft.area.method === 'reference_area' && draft.area.source_area_id === yuelaiAreaId &&
    draft.analysis_year === 2025 && draft.season === 'single_season_rice' && draft.quota_scope === 'seasonal' &&
    !!draft.quota_record_id && draft.analysis_start <= '2025-08-25' && draft.analysis_end >= '2025-08-25'
}
async function loadSavedRuns() {
  clearTimeout(savedRunTimer)
  let retry = false
  try {
    const rows = await api.yuelaiTaskRuns()
    if (tasksDisposed) return
    savedRuns.value = rows
    const reconnected = !!savedStatusError.value
    savedStatusError.value = ''
    if (reconnected) {
      if (historyError.value) void refreshDrafts()
      if (operationsError.value) void loadOperations()
    }
    retry = rows.some((run) => ['queued', 'running'].includes(run.status))
  } catch {
    retry = true
    if (!tasksDisposed) savedStatusError.value = '运行状态正在重新连接，已有记录已保留。'
  } finally {
    if (!tasksDisposed && retry) savedRunTimer = setTimeout(loadSavedRuns, 4000)
  }
}
async function runSavedTask(draft: AnalysisTaskDraftResponse) {
  if (runningDraft.value) return
  runningDraft.value = draft.draft_id
  savedRunError.value = ''
  const keyId = `${draft.draft_id}:${draft.revision}`
  if (!savedRunKeys.has(keyId)) savedRunKeys.set(keyId, crypto.randomUUID())
  try {
    await api.launchYuelaiLiveRun(savedRunKeys.get(keyId)!, { draft_id: draft.draft_id, expected_revision: draft.revision })
    await router.push(draftResultRoute(draft.draft_id))
  } catch (reason) {
    savedRunError.value = reason instanceof Error ? reason.message : '运行提交失败'
  } finally { runningDraft.value = '' }
}
const registeredYuelai = computed(() => editableDrafts.value.find((draft) =>
  draft.draft_id === taskDraft.registered?.draftId && draft.revision === taskDraft.registered?.revision && isYuelaiDraft(draft),
))
const filteredDrafts = computed(() => editableDrafts.value.filter((draft) =>
  (!statusFilter.value || statusFilter.value === draftStatus(draft)) &&
  [draft.name, draft.draft_id, draftRegion(draft)].join(' ').toLowerCase().includes(search.value.trim().toLowerCase()),
))

function draftRegion(draft: AnalysisTaskDraftResponse) {
  if (draft.area.display_name) return draft.area.display_name
  if (draft.area.method === 'management_unit') {
    return managementUnits.value.find((unit) => unit.properties.unit_id === draft.area.management_unit_id)?.properties.name
      ?? draft.area.management_unit_id
  }
  if (draft.area.method === 'reference_area') {
    return collection.value?.features.find((area) => area.properties.area_id === draft.area.source_area_id)?.properties.name
      ?? draft.area.source_area_id
  }
  return '自定义分析区'
}

async function loadOperations() {
  operationsLoading.value = true
  operationsError.value = ''
  try {
    const response = await api.modelPipelineOperations()
    operations.value = response.items
    localPipelineEnabled.value = response.enabled !== false
  } catch (reason) {
    operationsError.value = reason instanceof ApiRequestError && [404, 405].includes(reason.status)
      ? '当前服务没有提供本地模型运行记录。'
      : '本地模型运行记录读取失败。'
  } finally {
    operationsLoading.value = false
  }
}

const validation = computed(() => ({
  area: taskDraft.area !== null,
  name: form.name.trim().length >= 2 && form.name.trim().length <= 80,
  year: form.analysisYear >= 2020 && form.analysisYear <= 2100,
  period: Boolean(form.periodStart && form.periodEnd && form.periodStart <= form.periodEnd
    && Number(form.periodStart.slice(0, 4)) === form.analysisYear),
  quota: quotaValue.value != null && quotaValue.value > 0,
  source: quotaSource.value.trim().length >= 2,
  stage: form.quotaScope === 'seasonal' || stages.some(([code]) => code === form.growthStage),
}))
const valid = computed(() => Object.values(validation.value).every(Boolean))
const validForRegistration = computed(() => valid.value && (!taskDraft.base || changeReason.value.trim().length >= 2))
const readyForReview = computed(() => {
  const { area, name, year, period, stage } = validation.value
  return area && name && year && period && stage
})
const matchingConfig = computed(() => manifest.value?.units.find((unit) =>
  unit.unit_id === taskDraft.area?.management_unit_id && unit.unit_revision === taskDraft.area?.management_unit_revision,
))
const canUseLocalPipeline = computed(() => localPipelineEnabled.value && !!taskDraft.area?.management_unit_id)
const runBlock = computed(() => {
  if (!canUseLocalPipeline.value) return ''
  if (!manifest.value) return '请在配置参数中导入包含影像、配准结果、模型权重和观测掩膜的本地模型输入配置。'
  if (!matchingConfig.value) return '输入配置未包含当前管理单元及其边界版本。'
  if (manifest.value.observation_start !== form.periodStart || manifest.value.observation_end !== form.periodEnd) return '输入配置的观测时期须与分析日期一致。'
  if (!quotaVersion.value) return '请填写定额版本。'
  return ''
})
const newerBackendRevision = computed(() => {
  if (!taskDraft.registered) return null
  const latest = backendDrafts.value.find((draft) => draft.draft_id === taskDraft.registered?.draftId)
  return latest && latest.revision > taskDraft.registered.revision ? latest.revision : null
})
const areaLabel = computed(() => {
  if (!taskDraft.area) return '未选择'
  const area = taskDraft.area.area_square_metres
  return area < 10_000 ? `${showNumber(area)} m²` : area < 1_000_000
    ? `${showNumber(area / 10_000)} 公顷` : `${showNumber(area / 1_000_000)} km²`
})

async function recommendScope() {
  scopeRequest?.abort()
  const active = taskDraft.area
  scopeError.value = ''
  if (!editing.value || !active) {
    scopeRecommendation.value = null
    scopeLoading.value = false
    return
  }
  const request = new AbortController()
  scopeRequest = request
  scopeLoading.value = true
  try {
    const validDates = !!form.periodStart && !!form.periodEnd && form.periodStart <= form.periodEnd
    const suggested = await api.scopeRecommendation({
      geometry: active.geometry,
      start_date: validDates ? form.periodStart : null,
      end_date: validDates ? form.periodEnd : null,
      season: form.season,
    }, request.signal)
    if (request.signal.aborted) return
    scopeRecommendation.value = suggested
    if (!form.quotaRegionOverride && !form.quotaRecordId) applySuggestedGeography()
    if (!form.seasonConfirmed && suggested.recommended_season && form.season !== suggested.recommended_season) {
      form.season = suggested.recommended_season
      resetQuota()
      return
    }
    if (form.quotaScope === 'stage' && !form.stageConfirmed) {
      const stage = suggested.recommended_stage?.code ?? ''
      if (form.growthStage !== stage) {
        form.growthStage = stage
        resetQuota()
      }
    }
  } catch {
    if (!request.signal.aborted) scopeError.value = '位置和日期推荐读取失败，可手动配置。'
  } finally {
    if (!request.signal.aborted) scopeLoading.value = false
  }
}

function applySuggestedGeography() {
  const { province, zone } = quotaGeo.value
  if (form.quotaProvince !== province || form.quotaZone !== zone) resetQuota()
  form.quotaRegionOverride = false
  form.quotaProvince = province
  form.quotaZone = zone
}

function overrideGeography(resetZone = false) {
  if (resetZone) form.quotaZone = ''
  form.quotaRegionOverride = true
  resetQuota()
}

function chooseStageSuggestion() {
  const stage = stageSuggestion.value
  if (!stage) return
  if (form.quotaScope !== 'stage' || form.growthStage !== stage.code) resetQuota()
  form.quotaScope = 'seasonal'
  form.growthStage = stage.code
  form.stageConfirmed = false
}

function resetQuota() {
  form.quotaRecordId = ''
  form.quotaM3PerMu = null
  form.quotaSource = ''
  form.quotaVersion = ''
  manualQuota.value = false
}

function quotaText(record: IrrigationQuotaRecord) {
  return `${showNumber(record.value_m3_per_mu)} m³/亩 · ${irrigationMethodName(record.method)} · P${record.assurance_pct}`
    + (form.quotaZone ? '' : ` · ${record.zone_name}`)
    + (record.id === recommendedQuota.value?.id ? ' · 推荐' : '')
}

async function loadQuotas() {
  quotaRequest?.abort()
  const request = new AbortController()
  quotaRequest = request
  quotaRows.value = []
  seasonalZoneRows.value = []
  quotaError.value = ''
  if (!form.periodStart || (!form.quotaProvince && !form.quotaRecordId)) {
    loadingQuota.value = false
    return
  }
  loadingQuota.value = true
  try {
    const lookup = (provinceCode: string) => {
      const query: Record<string, string> = {
        province_code: provinceCode, analysis_date: form.periodStart, scope: form.quotaScope,
      }
      if (form.quotaScope === 'stage' && form.growthStage) query.stage_code = form.growthStage
      return api.irrigationQuotas(query, request.signal)
    }
    if (!form.quotaProvince) {
      // Older persisted drafts carry the catalog ID without the user-selected province.
      const responses = await Promise.allSettled(quotaProvinces.map(([code]) => lookup(code)))
      if (request.signal.aborted) return
      const source = responses.flatMap((response) => response.status === 'fulfilled' ? response.value.records : [])
        .find((record) => record.id === form.quotaRecordId)
      if (source) {
        form.quotaProvince = source.standard.province_code
        form.quotaZone = source.zone_code
      } else if (responses.every((response) => response.status === 'rejected')) {
        quotaError.value = '定额库读取失败'
      }
      return
    }
    const [data, seasonal] = await Promise.all([
      lookup(form.quotaProvince),
      form.quotaScope === 'stage' ? api.irrigationQuotas({
        province_code: form.quotaProvince, analysis_date: form.periodStart, scope: 'seasonal',
      }, request.signal).catch(() => null) : Promise.resolve(null),
    ])
    if (request.signal.aborted) return
    quotaRows.value = data.records
    seasonalZoneRows.value = seasonal?.records ?? []
    if (!taskDraft.base && !form.quotaRecordId && !manualQuota.value && recommendedQuota.value) {
      form.quotaRecordId = recommendedQuota.value.id
    }
  } catch {
    if (!request.signal.aborted) quotaError.value = '定额库读取失败'
  } finally {
    if (!request.signal.aborted) loadingQuota.value = false
  }
}

function applyReferenceScope() {
  const reference = selectedReference.value
  if (!reference) return
  if (!form.quotaRegionOverride && !form.quotaRecordId) {
    form.quotaProvince = reference.properties.administrative_code?.slice(0, 2) ?? ''
    form.quotaZone = reference.properties.quota_zone_code ?? ''
  }
  if (reference.properties.area_id === yuelaiAreaId && !form.periodStart && !form.periodEnd) {
    form.name ||= '悦来灌区 · 种植季需水分析'
    form.season = 'single_season_rice'
    form.quotaScope = 'seasonal'
    form.periodStart = '2025-08-16'
    form.periodEnd = '2025-10-05'
    form.analysisYear = 2025
  }
  if (sampleSelected.value && !form.periodStart && !form.periodEnd) {
    form.name ||= '江夏样区 · 中稻用水'
    form.season = 'middle_rice'
    form.quotaScope = 'seasonal'
    form.periodStart = '2025-08-16'
    form.periodEnd = '2025-10-05'
    form.analysisYear = 2025
  }
}

function updateArea(value: AnalysisAreaSelection | null) {
  const previous = taskDraft.area
  taskDraft.setArea(value, true)
  if (previous?.geometry !== value?.geometry) {
    scopeRecommendation.value = null
    form.quotaRegionOverride = false
    form.quotaProvince = ''
    form.quotaZone = ''
    form.stageConfirmed = false
    form.seasonConfirmed = false
    resetQuota()
  }
  applyReferenceScope()
}

function chooseScope(value: string) {
  if (value.startsWith('ref:')) chooseReference(value.slice(4))
  if (value.startsWith('unit:')) chooseUnit(value.slice(5))
}

function renameScope(event: Event) {
  const area = taskDraft.area
  if (!area) return
  const name = (event.target as HTMLInputElement).value.trim()
  if (name !== (area.display_name ?? '')) taskDraft.setArea({ ...area, display_name: name || null }, true)
}

async function importScope(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.item(0)
  input.value = ''
  if (!file) return
  boundaryImportError.value = ''
  try {
    if (file.size > 8_000_000) throw new Error('边界文件需小于 8 MB。')
    const json = JSON.parse(await file.text())
    const candidate = json.type === 'FeatureCollection' && json.features?.length === 1 ? json.features[0] : json
    const polygon = candidate.type === 'Feature' ? candidate.geometry : candidate
    const format = new GeoJSON()
    if (!['Polygon', 'MultiPolygon'].includes(polygon?.type)) throw new Error('请导入一个 GeoJSON 面或多面边界。')
    const geometry = format.readGeometry(polygon, { dataProjection: 'EPSG:4326', featureProjection: 'EPSG:4326' })
    if (!geometry) throw new Error('请导入一个 GeoJSON 面或多面边界。')
    const [west, south, east, north] = geometry.getExtent()
    const area = getArea(geometry, { projection: 'EPSG:4326' })
    if (!(west >= -180 && east <= 180 && south >= -90 && north <= 90 && Number.isFinite(area) && area > 0)) {
      throw new Error('请使用有效的 WGS 84 经纬度边界。')
    }
    const title = candidate.properties?.name
    updateArea({
      method: 'polygon',
      geometry: format.writeGeometryObject(geometry, { decimals: 8 }) as AnalysisAreaSelection['geometry'],
      area_square_metres: area,
      source_area_id: null,
      display_name: (typeof title === 'string' ? title.trim() : file.name.replace(/\.(geojson|json)$/i, '')).slice(0, 120) || null,
    })
  } catch (error) {
    boundaryImportError.value = error instanceof SyntaxError ? '文件不是有效的 GeoJSON。'
      : error instanceof Error ? error.message : '读取边界失败。'
  }
}

function chooseReference(id: string) {
  const reference = collection.value?.features.find((area) => area.properties.area_id === id)
  if (!reference) return
  updateArea({
    method: 'reference_area',
    geometry: reference.geometry,
    area_square_metres: reference.properties.area_square_metres,
    source_area_id: id,
  })
}

function selectDefaultReference(areas: ReferenceAreaFeature[]) {
  if (!editing.value || taskDraft.area || taskDraft.base) return
  const sample = areas.find((area) => area.properties.area_id === yuelaiAreaId) ?? areas.find((area) => area.properties.area_id === sampleAreaId)
  if (!sample) return
  restoring.value = true
  chooseReference(sample.properties.area_id)
  savedEditorState.value = editorState.value
  void nextTick(() => {
    restoring.value = false
    void loadQuotas()
  })
}

async function readManifest(event: Event) {
  const file = (event.target as HTMLInputElement).files?.[0]
  manifest.value = null
  manifestName.value = ''
  manifestError.value = ''
  if (!file) return
  try {
    const input = JSON.parse(await file.text()) as ModelPipelineCreate
    const paths = [input.source_image_path, input.fit_response_path, input.checkpoint_path, input.inference_valid_mask_path]
    if (!input.scene_id || paths.some((path) => typeof path !== 'string' || !path.trim()) || !Array.isArray(input.units) || !input.units.length) throw new Error('invalid manifest')
    manifest.value = input
    manifestName.value = file.name
  } catch {
    manifestError.value = '请导入符合模型运行接口格式的 JSON 配置。'
  }
}

async function submitRun() {
  if (submitting.value || !canUseLocalPipeline.value || !readyForReview.value || runBlock.value || !manifest.value || !matchingConfig.value) return
  submitting.value = true
  submitError.value = ''
  try {
    const run = await api.createModelPipelineOperation({
      ...manifest.value,
      task_name: form.name,
      quota_version: quotaVersion.value,
      result_id: `task_${runKey.replaceAll('-', '')}`,
      growth_stage: stageCode.value,
      units: [matchingConfig.value],
      changed_by: 'local.operator',
      change_reason: '从分析任务工作台提交本地模型',
    }, runKey)
    editing.value = false
    await router.replace({ path: '/tasks', query: { operation: run.operation_id } })
  } catch (reason) {
    submitError.value = reason instanceof Error ? reason.message : '任务提交失败'
  } finally {
    submitting.value = false
  }
}

function chooseUnit(id: string) {
  const unit = managementUnits.value.find((item) => item.id === id)
  if (!unit) return
  updateArea({
    method: 'management_unit',
    geometry: unit.geometry,
    area_square_metres: unit.properties.area_square_metres,
    source_area_id: null,
    management_unit_id: unit.properties.unit_id,
    management_unit_revision: unit.properties.revision,
  })
}

async function loadUnits() {
  unitsLoading.value = true
  unitsError.value = ''
  try {
    managementUnits.value = (await api.managementUnits()).features.filter((unit) => unit.properties.status === 'active')
  } catch (reason) {
    unitsError.value = reason instanceof Error ? reason.message : '管理单元读取失败'
  } finally {
    unitsLoading.value = false
  }
}

async function refreshDrafts() {
  loadingHistory.value = true
  historyError.value = ''
  try {
    backendDrafts.value = (await api.taskDrafts()).items
  } catch (reason) {
    historyError.value = reason instanceof Error ? reason.message : '草稿读取失败'
  } finally {
    loadingHistory.value = false
  }
}

function openDraftPicker() {
  draftTab.value = taskDraft.savedLocalDraft ? 'local' : 'server'
  draftPicker.value?.showModal()
  void refreshDrafts()
}

async function openEditor(load: () => void, message = '') {
  if (editing.value && editorState.value !== savedEditorState.value && !window.confirm('切换任务会放弃当前未保存的改动。继续切换？')) return
  restoring.value = true
  load()
  Object.assign(form, taskDraft.configuration)
  manualQuota.value = !form.quotaRecordId && form.quotaM3PerMu != null
  applyReferenceScope()
  manifest.value = null
  manifestName.value = ''
  manifestError.value = ''
  step.value = 0
  scopeRequest?.abort()
  scopeRecommendation.value = null
  editingBoundary.value = false
  boundaryImportError.value = ''
  scopeError.value = ''
  scopeLoading.value = false
  savedMessage.value = message
  submitError.value = ''
  changeReason.value = ''
  draftPicker.value?.close()
  editing.value = true
  selectDefaultReference(collection.value?.features ?? [])
  savedEditorState.value = editorState.value
  editorKey.value++
  await nextTick()
  restoring.value = false
  void recommendScope()
  void loadQuotas()
}

function closeEditor() {
  if (editorState.value !== savedEditorState.value && !window.confirm('返回列表会放弃未保存的改动。继续？')) return
  editing.value = false
  void router.replace({ path: '/tasks' })
  void loadOperations()
  void api.spatialWorkspace().then((value) => { spatial.value = value }).catch(() => {})
  void loadSavedRuns()
}

function saveDraft() {
  taskDraft.saveLocalDraft({ ...form, quotaRecordId: manualQuota.value ? '' : form.quotaRecordId })
  savedEditorState.value = editorState.value
  savedMessage.value = '已保存本机草稿，可从「恢复编辑」继续。'
}

function restoreDraft(value: AnalysisTaskDraftResponse) {
  return openEditor(() => taskDraft.restoreFromBackend(value), `已恢复「${value.name}」第 ${value.revision} 版`)
}

async function registerDraft() {
  if (!validForRegistration.value || !taskDraft.area || quotaValue.value === null) return
  submitting.value = true
  submitError.value = ''
  const recordId = manualQuota.value ? null : selectedQuota.value?.id ?? null
  const configuration = { ...form, quotaRecordId: recordId ?? '' }
  if (JSON.stringify(configuration) !== JSON.stringify(taskDraft.configuration)) {
    taskDraft.saveConfiguration(configuration)
  }
  try {
    const payload = {
      name: form.name,
      result_mode: 'illustrative',
      crop_code: 'rice',
      analysis_year: form.analysisYear,
      season: form.season,
      growth_stage_code: stageCode.value,
      growth_stage_name: stageName.value,
      analysis_start: form.periodStart,
      analysis_end: form.periodEnd,
      quota_value_m3_per_mu: quotaValue.value,
      quota_source: quotaSource.value,
      quota_scope: form.quotaScope,
      quota_record_id: recordId,
      quota_region_override: !!form.quotaRegionOverride,
      area: {
        display_name: selectionName.value,
        method: taskDraft.area.method,
        source_area_id: taskDraft.area.source_area_id,
        geometry: taskDraft.area.geometry,
        ...(taskDraft.area.method === 'management_unit' ? {
          management_unit_id: taskDraft.area.management_unit_id,
          management_unit_revision: taskDraft.area.management_unit_revision,
        } : {}),
      },
      created_by: 'local.operator',
    } as const
    const result = taskDraft.base
      ? await api.createTaskDraftRevision(taskDraft.base.draftId, {
          ...payload,
          expected_revision: taskDraft.base.revision,
          change_reason: changeReason.value,
        }, taskDraft.submissionKey)
      : await api.createTaskDraft(payload, taskDraft.submissionKey)
    taskDraft.markRegistered(result.draft_id, result.revision)
    savedEditorState.value = editorState.value
    savedMessage.value = `任务已保存 · 第 ${result.revision} 版`
    void refreshDrafts()
    changeReason.value = ''
  } catch (reason) {
    submitError.value = reason instanceof Error ? reason.message : '草稿登记失败'
  } finally {
    submitting.value = false
  }
}

watch(form, () => {
  if (!restoring.value) taskDraft.invalidateRegistration()
}, { deep: true })
watch(() => [form.periodStart, form.periodEnd, form.season, form.quotaScope, taskDraft.area?.geometry], () => {
  if (editing.value && !restoring.value) {
    if (form.periodStart) form.analysisYear = Number(form.periodStart.slice(0, 4))
    void recommendScope()
  }
})
watch(() => [editorState.value, manifest.value], () => { runKey = crypto.randomUUID() })
watch(operationId, () => { if (!operationId.value && !editing.value) void loadOperations() })
watch(() => [form.periodStart, form.periodEnd, form.season, form.quotaProvince, form.quotaZone, form.quotaScope, form.growthStage], () => {
  if (editing.value && !restoring.value) void loadQuotas()
})
onBeforeUnmount(() => {
  tasksDisposed = true
  clearTimeout(savedRunTimer)
  quotaRequest?.abort()
  scopeRequest?.abort()
})

onMounted(async () => {
  void loadOperations()
  void loadSavedRuns()
  void refreshDrafts()
  void api.ogeAssessment().then((value) => { assessment.value = value }).catch(() => {})
  void loadUnits()
  try {
    collection.value = await api.referenceAreas()
  } catch (reason) {
    loadError.value = reason instanceof ApiRequestError ? reason.message : '参考边界读取失败'
  }
  if (route.query.scope === 'selected' && taskDraft.area) {
    await openEditor(() => undefined)
  } else if (route.query.new === '1') {
    await openEditor(taskDraft.startNew)
  } else {
    selectDefaultReference(collection.value?.features ?? [])
  }
})
</script>

<template>
  <section class="screen task-screen">
    <TaskLoopPreview v-if="loopTask" :key="`${loopTask.id}:${loopTask.revision}`" :task-id="loopTask.id" :revision="loopTask.revision" />
    <ModelOperationStatus v-else-if="operationId" :key="operationId" :operation-id="operationId" />
    <template v-else>
      <header class="screen-heading">
        <div><h1>{{ editing ? (taskDraft.base ? '编辑任务草稿' : '新建任务') : '分析任务' }}</h1></div>
        <div class="task-entry-actions">
          <button v-if="editing" type="button" class="save-local" :disabled="submitting" @click="closeEditor">返回任务列表</button>
          <template v-else>
            <button type="button" class="save-local" @click="openDraftPicker">恢复编辑</button>
            <button type="button" class="save-draft" @click="openEditor(taskDraft.startNew)">＋ 新建任务</button>
          </template>
        </div>
      </header>

      <div v-if="!editing">
        <details v-if="spatial?.units.features.length" class="task-whole-history"><summary>全区遥感任务与历史版本</summary><YuelaiAssessmentPanel id="yuelai-analysis" @updated="yuelaiAssessment = $event" @operation="yuelaiOperation = $event" /></details>
        <YuelaiAssessmentPanel v-else id="yuelai-analysis" @updated="yuelaiAssessment = $event" @operation="yuelaiOperation = $event" />
        <p v-if="savedRunError || savedStatusError" class="screen-notice" role="alert">{{ savedRunError || savedStatusError }} <button class="text-action" @click="loadSavedRuns">刷新运行记录</button></p>
        <div class="list-toolbar">
          <div class="filter-pills" aria-label="任务状态筛选">
            <button :aria-pressed="!statusFilter" @click="statusFilter = ''">全部任务</button>
            <button v-for="(label, status) in operationLabels" :key="status" :aria-pressed="statusFilter === status" @click="statusFilter = status">{{ label }}</button>
            <button :aria-pressed="statusFilter === 'draft'" @click="statusFilter = 'draft'">草稿</button>
          </div>
          <input v-model="search" type="search" aria-label="搜索任务" placeholder="搜索任务名称、区域或编号" />
        </div>
        <p v-if="showActionPreview" class="task-layout-caption">列表效果预览 · 示例数据</p>
        <div v-else-if="operationsLoading" class="screen-notice" role="status">正在读取任务记录…</div>
        <div v-if="!showActionPreview && (operationsError || historyError)" class="screen-notice" role="alert">
          部分任务记录暂时无法读取。 <button class="save-local" type="button" @click="loadOperations(); refreshDrafts()">重试</button>
        </div>
        <template v-if="showActionPreview || !operationsLoading">
          <div class="table-scroll">
            <table class="line-table task-list-table">
              <thead><tr><th scope="col">任务名称</th><th scope="col">分析范围</th><th scope="col">当前状态</th><th scope="col">下一步</th></tr></thead>
              <tbody v-if="showActionPreview">
                <tr v-for="row in actionPreviewRows" :key="row.status">
                  <td><strong>{{ row.name }}</strong></td><td>江夏 1 公里样区</td>
                  <td><span class="status-pill" :data-status="row.status">{{ row.label }}</span></td>
                  <td><RouterLink v-if="row.status === 'ready'" class="task-row-action" :to="{ path: '/tasks', query: { loop: 'fixture-task', revision: '1' } }">{{ row.action }}</RouterLink><span v-else class="task-row-action">{{ row.action }}</span></td>
                </tr>
              </tbody>
              <tbody v-else>
                <tr v-if="spatial?.units.features.length && (!statusFilter || statusFilter === spatialStatus) && (!search || '悦来分区需水研判'.includes(search))"><td><strong>悦来 · 分区需水研判</strong><small>{{ dateTime(spatial.updated_at) }} · 第 {{ spatial.revision }} 版</small></td><td>{{ spatial.metrics.unit_count }} 个分析分区<small>种植季参考需水</small></td><td><span class="status-pill" :data-status="spatialStatus">{{ operationLabels[spatialStatus] }}</span></td><td><RouterLink class="task-row-action" :to="{ path: '/results', query: { task: yuelaiAreaId } }">查看空间成果</RouterLink></td></tr>
                <tr v-if="showYuelai">
                  <td><strong>{{ spatial?.units.features.length ? '悦来 · 全区任务与历史' : '悦来灌区 · 单季稻需水分析' }}</strong><small>{{ yuelaiAssessment ? dateTime(yuelaiAssessment.updated_at) : '本次任务' }}</small></td>
                  <td>海门区<small>2025 年 · 整季</small></td>
                  <td><span class="status-pill" :data-status="yuelaiStatus">{{ operationLabels[yuelaiStatus] }}</span></td>
                  <td><RouterLink class="task-row-action" :to="{ path: '/results', query: { task: yuelaiAreaId } }">{{ yuelaiAssessment ? '查看本次成果' : '查看分析进度' }}</RouterLink></td>
                </tr>
                <tr v-if="showSample && assessment">
                  <td><strong>江夏 1 公里样区 · 中稻用水</strong><small>{{ dateTime(assessment.updated_at) }}</small></td>
                  <td>江夏区<small>2025 年 · 整季</small></td>
                  <td><span class="status-pill" data-status="succeeded">已完成</span></td>
                  <td><RouterLink class="task-row-action" :to="{ path: '/results', query: { task: sampleAreaId } }">查看已登记成果</RouterLink></td>
                </tr>
                <tr v-for="task in filteredOperations" :key="task.operation_id">
                <td><strong>{{ task.task_name || task.scene_id || task.operation_id }}</strong><small>{{ dateTime(task.submitted_at) }}</small></td>
                <td>{{ operationRegion(task) }}<small>{{ task.observation_start ? task.observation_start + ' 至 ' + task.observation_end : '—' }} · {{ stageLabel(task.growth_stage) }}</small></td>
                <td><span class="status-pill" :data-status="task.status">{{ operationLabels[task.status] }}</span></td>
                <td>
                  <RouterLink v-if="task.status === 'succeeded' && task.business_result_task_id" class="task-row-action" :to="{ path: '/results', query: { task: task.business_result_task_id, version: task.result_revision ?? undefined } }">查看本次成果</RouterLink>
                  <RouterLink v-else class="task-row-action" :to="{ path: '/tasks', query: { operation: task.operation_id } }">{{ task.status === 'failed' ? '查看失败原因' : task.status === 'succeeded' ? '查看任务详情' : '查看进度' }}</RouterLink>
                </td>
                </tr>
                <tr v-for="draft in filteredDrafts" :key="draft.draft_id">
                  <td><button type="button" class="text-action task-name-action" @click="restoreDraft(draft)">{{ draft.name }}</button><small>{{ dateTime(draft.changed_at) }}</small></td>
                  <td>{{ draftRegion(draft) || '—' }}<small>{{ draft.analysis_start }} 至 {{ draft.analysis_end }} · {{ draft.growth_stage_name }}</small></td>
                  <td><span class="status-pill" :data-status="draftStatus(draft)">{{ draftStatus(draft) === 'draft' ? '已保存' : operationLabels[draftStatus(draft) as keyof typeof operationLabels] }}</span><small v-if="draftRun(draft)?.status === 'running'">{{ draftRun(draft)?.status_message }}</small></td>
                  <td>
                    <RouterLink v-if="draftRun(draft)" class="task-row-action" :to="draftResultRoute(draft.draft_id)">{{ draftRun(draft)?.status === 'succeeded' ? '查看本次成果' : '查看运行详情' }}</RouterLink>
                    <button v-if="isYuelaiDraft(draft) && !['queued', 'running'].includes(draftRun(draft)?.status ?? '')" type="button" class="task-row-action" :disabled="!!runningDraft" @click="runSavedTask(draft)">{{ runningDraft === draft.draft_id ? '正在提交…' : '运行分析' }}</button>
                    <RouterLink v-if="isLoopSample(draft)" class="task-row-action" :to="{ path: '/tasks', query: { loop: draft.draft_id, revision: draft.revision } }">继续验收样例</RouterLink><button v-else type="button" class="task-row-action" @click="restoreDraft(draft)">继续编辑</button></td>
                </tr>
              </tbody>
            </table>
          </div>
          <p v-if="!showActionPreview && !operationsError && !historyError && !filteredOperations.length && !filteredDrafts.length && !showSample && !showYuelai" class="screen-notice">没有符合筛选条件的任务。</p>
        </template>
      </div>

      <dialog ref="draftPicker" class="task-draft-picker" aria-labelledby="task-draft-picker-title">
        <div class="task-draft-picker-heading">
          <h3 id="task-draft-picker-title">恢复编辑</h3>
          <button type="button" class="save-local" autofocus @click="draftPicker?.close()">关闭</button>
        </div>
        <div class="filter-pills draft-tabs" aria-label="草稿来源">
          <button :aria-pressed="draftTab === 'local'" @click="draftTab = 'local'">本机草稿</button>
          <button :aria-pressed="draftTab === 'server'" @click="draftTab = 'server'">后台草稿</button>
        </div>
        <div class="task-draft-options">
          <template v-if="draftTab === 'local'">
            <article v-if="taskDraft.savedLocalDraft">
              <div><strong>{{ taskDraft.savedLocalDraft.configuration.name || '未命名草稿' }}</strong><small>保存在此浏览器</small></div>
              <button type="button" class="save-local" @click="openEditor(taskDraft.restoreLocalDraft, '已恢复本机草稿')">继续编辑</button>
            </article>
            <p v-else>暂无本机草稿。</p>
          </template>
          <template v-else>
            <p v-if="loadingHistory" role="status">正在读取草稿…</p>
            <p v-else-if="historyError" class="submit-error" role="alert">{{ historyError }} <button class="save-local" @click="refreshDrafts">重试</button></p>
            <p v-else-if="!editableDrafts.length" role="status">暂无可恢复的后台草稿。</p>
            <article v-for="draft in editableDrafts" :key="draft.draft_id">
              <div><strong>{{ draft.name }}</strong><small>{{ draft.analysis_start }} 至 {{ draft.analysis_end }} · 第 {{ draft.revision }} 版</small></div>
              <button type="button" class="save-local" @click="restoreDraft(draft)">继续编辑</button>
            </article>
          </template>
        </div>
      </dialog>

      <div v-if="editing" :key="editorKey" class="task-wizard">
        <ol class="wizard-steps" aria-label="新建任务步骤">
          <li v-for="(label, index) in stepLabels" :key="label" :aria-current="step === index ? 'step' : undefined" :class="{ passed: index < step }">
            <button type="button" :disabled="index > step || submitting" @click="step = index"><span>{{ index < step ? '✓' : index + 1 }}</span>{{ label }}</button>
          </li>
        </ol>

        <section v-if="step === 0" class="wizard-scope" aria-label="确认分析范围">
          <div class="scope-controls task-scope-picker">
            <label class="field-row">
              <span>查找区县、样区或管理单元</span>
              <el-select :model-value="scopeSelection" filterable placeholder="输入名称，例如江夏区、海门区" aria-label="搜索分析范围" @change="chooseScope">
                <el-option-group label="区县与样区">
                  <el-option v-for="area in collection?.features" :key="area.id" :label="area.properties.name" :value="`ref:${area.properties.area_id}`" />
                </el-option-group>
                <el-option-group v-for="group in unitGroups" :key="group.type" :label="group.label">
                  <el-option v-for="unit in managementUnits.filter((item) => item.properties.unit_type === group.type)" :key="unit.id" :label="unit.properties.name" :value="`unit:${unit.id}`" />
                </el-option-group>
              </el-select>
            </label>
            <label class="save-local scope-file">导入边界<input type="file" aria-label="导入 GeoJSON 边界" accept=".json,.geojson,application/json,application/geo+json" @change="importScope" /></label>
          </div>
          <p v-if="unitsLoading" class="screen-notice" role="status">正在读取管理单元…</p>
          <p v-else-if="unitsError" class="screen-notice" role="alert">{{ unitsError }} <button class="text-action" @click="loadUnits">重试</button></p>
          <p v-if="loadError || boundaryImportError" class="submit-error" role="alert">{{ boundaryImportError || loadError }}</p>
          <ReferenceAreaMap task-selection :collection="collection" :initial-selection="taskDraft.area" :preferred-area-id="selectedReference?.properties.area_id" @selection="updateArea" @editing-change="editingBoundary = $event" />
          <div class="scope-strip" role="status">
            <strong>{{ selectionName || '选择已有区域、导入边界，或在地图另选一块' }}</strong>
            <span v-if="taskDraft.area?.management_unit_revision">边界版本 {{ taskDraft.area.management_unit_revision }}</span>
            <span v-if="taskDraft.area">{{ areaLabel }}</span>
          </div>
          <p v-if="selectedReference?.properties.area_type === 'administrative_district'" class="scope-source">
            区县参考边界 · <a v-if="selectedReference.properties.source_url" :href="selectedReference.properties.source_url" target="_blank" rel="noopener noreferrer">{{ selectedReference.properties.source_title }}</a><span v-else>{{ selectedReference.properties.source_title }}</span>
          </p>
          <label v-if="isCustomArea" class="field-row scope-name"><span>范围名称</span><input :value="taskDraft.area?.display_name ?? ''" :placeholder="selectionName || '输入范围名称'" maxlength="120" @change="renameScope" /></label>
        </section>

        <section v-else-if="step === 1" class="wizard-parameters" aria-label="配置参数">
          <div class="scope-strip"><strong>已选范围</strong><span>{{ selectionName }} · {{ areaLabel }}</span></div>
          <div class="parameter-grid">
            <label class="field-row wide-field"><span>任务名称</span><input v-model.trim="form.name" maxlength="80" placeholder="例如：江夏区夏季分析" /></label>
            <label class="field-row"><span>开始日期</span><input v-model="form.periodStart" type="date" /></label>
            <label class="field-row"><span>结束日期</span><input v-model="form.periodEnd" type="date" /></label>
            <label class="field-row"><span>种植季</span><select v-model="form.season" @change="form.seasonConfirmed = true; resetQuota()"><option v-for="[code, name] in riceSeasons" :key="code" :value="code">{{ name }}</option></select></label>
            <label class="field-row"><span>测算时段</span><select v-model="form.quotaScope" @change="resetQuota"><option value="seasonal">种植季</option></select></label>
            <label v-if="form.quotaScope === 'stage'" class="field-row"><span>生育阶段</span><select v-model="form.growthStage" @change="form.stageConfirmed = true; resetQuota()"><option v-if="!stages.some(([code]) => code === form.growthStage)" :value="form.growthStage" disabled>选择阶段</option><option v-for="stage in stages" :key="stage[0]" :value="stage[0]">{{ stage[1] }}</option></select></label>
          </div>
          <div v-if="scopeLoading || regionCaption || scopeError" class="scope-strip stage-strip" role="status">
            <span v-if="scopeLoading">正在匹配位置和分析日期…</span>
            <template v-else>
              <span v-if="regionCaption">位置识别 · {{ regionCaption }}</span>
              <span v-if="stageSuggestion">农时参考 · {{ stageSuggestion.name }}</span>

              <span v-else-if="!stageSuggestion && (scopeRecommendation?.matching_stages.length ?? 0) > 1">日期跨越 {{ scopeRecommendation?.matching_stages.map((item) => item.name).join('、') }}</span>
              <span v-else-if="!stageSuggestion && form.quotaScope === 'stage' && form.periodStart && form.periodEnd">请按当地农情选择生育阶段</span>
              <a v-if="scopeRecommendation?.source_url && stageSuggestion" :href="scopeRecommendation.source_url" target="_blank" rel="noopener noreferrer">区域作物历</a>
              <span v-if="scopeError">{{ scopeError }}</span>
            </template>
          </div>
          <div class="parameter-grid">
            <template v-if="!manualQuota">
              <label class="field-row"><span>定额省份</span><select v-model="form.quotaProvince" @change="overrideGeography(true)"><option value="">选择省份</option><option v-for="[code, name] in selectableProvinces" :key="code" :value="code">{{ name }}</option></select></label>
              <label v-if="form.quotaProvince" class="field-row"><span>灌溉分区</span><select v-model="form.quotaZone" @change="overrideGeography()"><option value="">全部分区</option><option v-for="[code, name] in quotaZones" :key="code" :value="code">{{ name }}</option></select></label>
              <button v-if="form.quotaRegionOverride && quotaGeo.province" type="button" class="text-action wide-field" @click="applySuggestedGeography">恢复位置推荐</button>
              <label class="field-row wide-field"><span>定额记录</span><select v-model="form.quotaRecordId" :disabled="loadingQuota || !quotas.length">
                <option value="">{{ loadingQuota ? '正在读取定额库…' : !form.quotaProvince ? '先选择省份' : quotas.length ? '选择定额' : '没有匹配的定额' }}</option>
                <option v-for="record in quotas" :key="record.id" :value="record.id">{{ quotaText(record) }}</option>
              </select></label>
              <p v-if="selectedQuota" class="wide-field">来源：<a :href="selectedQuota.standard.source_url" target="_blank" rel="noopener noreferrer">{{ quotaSource }}</a></p>
              <p v-else-if="quotaError" class="submit-error wide-field" role="alert">{{ quotaError }} <button type="button" class="text-action" @click="loadQuotas">重试</button></p>
              <div v-else-if="form.quotaScope === 'stage' && form.quotaProvince && !loadingQuota && !quotas.length" class="wide-field">
                <button type="button" class="text-action" @click="form.quotaScope = 'seasonal'; resetQuota()">改用整季定额</button>
              </div>
            </template>
            <template v-else>
              <label class="field-row"><span>定额（m³/亩）</span><input v-model.number="form.quotaM3PerMu" type="number" min="0.01" step="0.01" /></label>
              <label v-if="canUseLocalPipeline" class="field-row"><span>定额版本</span><input v-model.trim="form.quotaVersion" maxlength="100" /></label>
              <label class="field-row wide-field"><span>定额来源</span><input v-model.trim="form.quotaSource" maxlength="500" /></label>
            </template>
          </div>
          <button type="button" class="text-action" @click="manualQuota = !manualQuota">{{ manualQuota ? '返回定额库' : '自定义定额' }}</button>
          <div v-if="knownArea != null" class="task-calculation">
            <div><span>遥感估算种植面积</span><strong>{{ showNumber(knownArea * 0.0015) }} 亩</strong></div>
            <div><span>{{ stageName }}参考需水</span><strong>{{ demand == null ? '—' : showNumber(demand) + ' m³' }}</strong></div>
            <p>取自{{ selectedReference?.properties.name }} 2025 年已登记成果</p>
          </div>
          <details v-if="canUseLocalPipeline">
            <summary>本地模型配置</summary>
            <label class="field-row pipeline-input"><span>数据源与模型配置</span><input type="file" accept=".json,application/json" @change="readManifest" /><small>{{ manifestName || '选择本地模型运行的 JSON 配置。' }}</small></label>
            <p v-if="manifestError" class="submit-error" role="alert">{{ manifestError }}</p>
          </details>
        </section>

        <section v-else class="wizard-review" aria-label="核对提交">
          <h2>核对提交</h2>
          <dl class="review-list">
            <div><dt>任务名称</dt><dd>{{ form.name }}</dd><button class="text-action" @click="step = 1">修改</button></div>
            <div><dt>分析范围</dt><dd>{{ selectionName }} · {{ areaLabel }}<template v-if="taskDraft.area?.management_unit_revision"> · 第 {{ taskDraft.area.management_unit_revision }} 版</template></dd><button class="text-action" @click="step = 0">修改</button></div>
            <div><dt>分析时期</dt><dd>{{ form.periodStart }} 至 {{ form.periodEnd }} · {{ riceSeasonName(form.season) }}</dd><button class="text-action" @click="step = 1">修改</button></div>
            <div><dt>测算时段</dt><dd>{{ stageName }}</dd><button class="text-action" @click="step = 1">修改</button></div>
            <div><dt>灌溉定额</dt><dd>{{ quotaValue != null ? quotaValue + ' m³/亩 · ' + quotaSource : '选择适用定额' }}</dd><button class="text-action" @click="step = 1">修改</button></div>
            <div v-if="demand != null"><dt>参考需水试算</dt><dd>{{ showNumber(demand) }} m³</dd><RouterLink class="text-action" :to="{ path: '/results', query: { task: selectedReference?.properties.area_id } }">查看遥感成果</RouterLink></div>
            <div v-if="manifest && canUseLocalPipeline"><dt>本地模型输入</dt><dd>{{ manifest.scene_id }}</dd><button class="text-action" @click="step = 1">修改</button></div>
          </dl>
          <div v-if="taskDraft.area" class="task-scope-review"><ReferenceAreaMap preview :collection="null" :initial-selection="taskDraft.area" /></div>
          <div class="scope-strip" role="status">{{ reviewRunEligibility }}</div>
          <p v-if="manifest && runBlock" class="screen-notice">{{ runBlock }}</p>
          <label v-if="taskDraft.base && !taskDraft.registered" class="field-row"><span>草稿版本变更原因</span><input v-model.trim="changeReason" maxlength="500" /></label>
        </section>

        <p v-if="savedMessage" class="saved-message" role="status">{{ savedMessage }}</p>
        <p v-if="submitError" class="submit-error" role="alert">{{ submitError }}</p>
        <p v-if="newerBackendRevision" class="version-warning">后台已有第 {{ newerBackendRevision }} 版，可从「恢复编辑」载入。</p>
        <footer class="wizard-actions">
          <button v-if="step > 0" type="button" class="save-local" :disabled="submitting" @click="step--">上一步</button>
          <button type="button" class="save-local" :disabled="submitting" @click="saveDraft">保存草稿</button>
          <button v-if="step === 2" type="button" class="save-draft" :disabled="!validForRegistration || submitting || Boolean(taskDraft.registered)" @click="registerDraft">{{ taskDraft.registered ? '已保存' : '保存任务' }}</button>
          <button v-if="step === 2 && registeredYuelai" type="button" class="save-draft" :disabled="!!runningDraft" @click="runSavedTask(registeredYuelai)">运行已保存任务</button>
          <RouterLink v-if="step === 2 && registeredSample" class="save-draft" :to="{ path: '/tasks', query: { loop: registeredSample.draft_id, revision: registeredSample.revision } }">进入运行验收样例</RouterLink>
          <button v-if="step < 2" type="button" class="save-draft" :disabled="step === 0 ? !taskDraft.area || editingBoundary : !readyForReview" @click="step++">下一步</button>
          <button v-else-if="canUseLocalPipeline && manifest" type="button" class="save-local" :disabled="!readyForReview || Boolean(runBlock) || submitting" @click="submitRun">{{ submitting ? '正在提交…' : '运行本地模型' }}</button>
        </footer>
      </div>
    </template>
  </section>
</template>

<style scoped>
.task-whole-history { margin-bottom: 18px; border: 1px solid var(--line); border-radius: 10px; overflow: hidden; background: #f7faf2; }
.task-whole-history > summary { padding: 15px 20px; color: #4a6944; font-size: 12px; cursor: pointer; }
.task-whole-history :deep(.yuelai-assessment) { margin: 0; border: 0; border-top: 1px solid var(--line); border-radius: 0; }
</style>
