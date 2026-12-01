<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import ReferenceAreaMap from '@/components/ReferenceAreaMap.vue'
import ModelOperationStatus from '@/components/ModelOperationStatus.vue'
import { irrigationMethodName, quotaProvinces, riceSeasonName, riceSeasons, sampleAreaId, showNumber } from '@/lib/analysisData'
import { ApiRequestError, api } from '@/services/api'
import { dateTime, operationLabels, stageLabel, stages } from '@/services/taskLabels'
import { useTaskDraftStore, type TaskConfiguration } from '@/stores/taskDraft'
import type { AgronomyRecommendationResponse, AnalysisTaskDraftResponse, IrrigationQuotaRecord, ManagementUnitFeature, ModelPipelineCreate, ModelPipelineOperationResponse, OgeAssessment, ReferenceAreaFeature, ReferenceAreaFeatureCollection } from '@/types/api'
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
const statusFilter = ref('')
const search = ref('')
const operationId = computed(() => typeof route.query.operation === 'string' ? route.query.operation : '')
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
const agronomy = ref<AgronomyRecommendationResponse | null>(null)
const agronomyError = ref('')
const loadingAgronomy = ref(false)
const form = reactive<TaskConfiguration>({ ...taskDraft.configuration })
const assessment = ref<OgeAssessment | null>(null)
const quotaRows = ref<IrrigationQuotaRecord[]>([])
const loadingQuota = ref(false)
const quotaError = ref('')
const manualQuota = ref(!form.quotaRecordId && form.quotaM3PerMu !== null)
let quotaRequest: AbortController | undefined
const editorState = computed(() => JSON.stringify([form, taskDraft.area, manualQuota.value]))
const editableDrafts = computed(() => backendDrafts.value.filter((draft) => draft.status === 'draft'))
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
const knownArea = computed(() => sampleSelected.value && form.analysisYear === 2025
  ? assessment.value?.source.candidate_area_m2 : undefined)
const quotaZones = computed(() => [...new Map(quotaRows.value.map((record) => [record.zone_code, record.zone_name]))])
const quotas = computed(() => quotaRows.value.filter((record) =>
  (!form.quotaZone || record.zone_code === form.quotaZone)
  && (record.season === form.season || (record.season === 'unspecified' && form.season === 'single_season_rice'))
  && (!record.standard.effective_to || form.periodEnd <= record.standard.effective_to),
))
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
const selectionName = computed(() => {
  switch (taskDraft.area?.method) {
    case 'management_unit': return selectedUnit.value?.properties.name ?? taskDraft.area.management_unit_id
    case 'rectangle': return '矩形框选'
    case 'polygon': return '手绘多边形'
    case 'reference_area': return selectedReference.value?.properties.name ?? '参考区域'
    default: return null
  }
})

function operationRegion(task: ModelPipelineOperationResponse) {
  return task.unit_ids?.map((id) => managementUnits.value.find((unit) => unit.properties.unit_id === id)?.properties.name ?? id).join('、') || '—'
}

const filteredOperations = computed(() => operations.value.filter((task) =>
  (!statusFilter.value || task.status === statusFilter.value) &&
  [task.task_name, task.scene_id, task.operation_id, operationRegion(task)].join(' ').toLowerCase().includes(search.value.trim().toLowerCase()),
))
const showSample = computed(() => !!assessment.value && (!statusFilter.value || statusFilter.value === 'succeeded')
  && '江夏 1 公里样区 中稻用水'.includes(search.value.trim()))
const filteredDrafts = computed(() => (!statusFilter.value || statusFilter.value === 'draft')
  ? editableDrafts.value.filter((draft) => [draft.name, draft.draft_id, draftRegion(draft)].join(' ').toLowerCase().includes(search.value.trim().toLowerCase()))
  : [])

function draftRegion(draft: AnalysisTaskDraftResponse) {
  if (draft.area.method === 'management_unit') {
    return managementUnits.value.find((unit) => unit.properties.unit_id === draft.area.management_unit_id)?.properties.name
      ?? draft.area.management_unit_id
  }
  if (draft.area.method === 'reference_area') {
    return collection.value?.features.find((area) => area.properties.area_id === draft.area.source_area_id)?.properties.name
      ?? draft.area.source_area_id
  }
  return draft.area.method === 'rectangle' ? '矩形框选' : '手绘多边形'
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
const readyForReview = computed(() => valid.value)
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
  return `${showNumber(taskDraft.area.area_square_metres / 1_000_000)} km² 分析范围`
})

let agronomyRequest = 0

async function loadAgronomyRecommendation() {
  const request = ++agronomyRequest
  if (form.quotaScope !== 'stage' || !form.periodStart || form.season !== 'single_season_rice'
    || !selectionName.value?.includes('悦来灌区')) return
  loadingAgronomy.value = true
  agronomyError.value = ''
  try {
    const response = await api.agronomyRecommendation(form.periodStart)
    if (request !== agronomyRequest) return
    agronomy.value = response
  } catch (reason) {
    if (request !== agronomyRequest) return
    agronomyError.value = reason instanceof Error ? reason.message : '农艺参数读取失败'
  } finally {
    if (request === agronomyRequest) loadingAgronomy.value = false
  }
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
}

async function loadQuotas() {
  quotaRequest?.abort()
  const request = new AbortController()
  quotaRequest = request
  quotaRows.value = []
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
      if (form.quotaScope === 'stage') query.stage_code = form.growthStage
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
    const data = await lookup(form.quotaProvince)
    if (request.signal.aborted) return
    quotaRows.value = data.records
    if (sampleSelected.value && !taskDraft.base && !form.quotaRecordId && !manualQuota.value) {
      form.quotaRecordId = quotas.value.find((record) => record.assurance_pct === 50 && record.method === 'flooding')?.id ?? ''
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
  form.quotaProvince = reference.properties.administrative_code?.slice(0, 2) ?? ''
  form.quotaZone = reference.properties.quota_zone_code ?? ''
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
  const scopeChanged = previous?.source_area_id !== value?.source_area_id || previous?.management_unit_id !== value?.management_unit_id
  taskDraft.setArea(value, true)
  if (scopeChanged) {
    resetQuota()
    form.quotaProvince = ''
    form.quotaZone = ''
  }
  applyReferenceScope()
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
  const sample = areas.find((area) => area.properties.area_id === sampleAreaId)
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
  ++agronomyRequest
  agronomy.value = null
  agronomyError.value = ''
  loadingAgronomy.value = false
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
  void loadAgronomyRecommendation()
  void loadQuotas()
}

function closeEditor() {
  if (editorState.value !== savedEditorState.value && !window.confirm('返回列表会放弃未保存的改动。继续？')) return
  editing.value = false
  void router.replace({ path: '/tasks' })
  void loadOperations()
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
      area: {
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
watch(() => [form.periodStart, form.season, form.quotaScope, taskDraft.area?.management_unit_id], () => {
  if (!restoring.value) {
    if (form.periodStart) form.analysisYear = Number(form.periodStart.slice(0, 4))
    agronomy.value = null
    agronomyError.value = ''
    loadingAgronomy.value = false
    void loadAgronomyRecommendation()
  }
})
watch(() => [editorState.value, manifest.value], () => { runKey = crypto.randomUUID() })
watch(operationId, () => { if (!operationId.value && !editing.value) void loadOperations() })
watch(() => [form.periodStart, form.quotaProvince, form.quotaScope, form.growthStage], () => {
  if (editing.value && !restoring.value) void loadQuotas()
})
onBeforeUnmount(() => quotaRequest?.abort())

onMounted(async () => {
  void loadOperations()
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
    <ModelOperationStatus v-if="operationId" :key="operationId" :operation-id="operationId" />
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
        <div class="list-toolbar">
          <div class="filter-pills" aria-label="任务状态筛选">
            <button :aria-pressed="!statusFilter" @click="statusFilter = ''">全部任务</button>
            <button v-for="(label, status) in operationLabels" :key="status" :aria-pressed="statusFilter === status" @click="statusFilter = status">{{ label }}</button>
            <button :aria-pressed="statusFilter === 'draft'" @click="statusFilter = 'draft'">草稿</button>
          </div>
          <input v-model="search" type="search" aria-label="搜索任务" placeholder="搜索任务名称、区域或编号" />
        </div>
        <div v-if="operationsLoading" class="screen-notice" role="status">正在读取任务记录…</div>
        <div v-if="operationsError" class="screen-notice" role="alert">{{ operationsError }} <button class="save-local" @click="loadOperations">重试</button></div>
        <div v-if="historyError" class="screen-notice" role="alert">{{ historyError }} <button class="save-local" @click="refreshDrafts">重试</button></div>
        <template v-if="!operationsLoading">
          <div class="table-scroll">
            <table class="line-table">
              <thead><tr><th>任务名称</th><th>区域</th><th>分析时期</th><th>生育阶段</th><th>创建时间</th><th>状态</th></tr></thead>
              <tbody>
                <tr v-if="showSample && assessment">
                  <td><RouterLink to="/results">江夏 1 公里样区 · 中稻用水</RouterLink></td>
                  <td>江夏区</td><td>2025 年</td><td>整季</td>
                  <td>{{ dateTime(assessment.updated_at) }}</td><td><span class="status-pill" data-status="succeeded">已完成</span></td>
                </tr>
                <tr v-for="task in filteredOperations" :key="task.operation_id">
                <td><RouterLink :to="{ path: '/tasks', query: { operation: task.operation_id } }">{{ task.task_name || task.scene_id || task.operation_id }}</RouterLink></td>
                <td>{{ operationRegion(task) }}</td><td>{{ task.observation_start ? task.observation_start + ' 至 ' + task.observation_end : '—' }}</td>
                <td>{{ stageLabel(task.growth_stage) }}</td><td>{{ dateTime(task.submitted_at) }}</td>
                <td><span class="status-pill" :data-status="task.status">{{ operationLabels[task.status] }}</span></td>
                </tr>
                <tr v-for="draft in filteredDrafts" :key="draft.draft_id">
                  <td><button type="button" class="text-action" @click="restoreDraft(draft)">{{ draft.name }}</button></td>
                  <td>{{ draftRegion(draft) || '—' }}</td><td>{{ draft.analysis_start }} 至 {{ draft.analysis_end }}</td>
                  <td>{{ draft.growth_stage_name }}</td><td>{{ dateTime(draft.changed_at) }}</td><td><span class="status-pill">草稿</span></td>
                </tr>
              </tbody>
            </table>
          </div>
          <p v-if="!filteredOperations.length && !filteredDrafts.length && !showSample" class="screen-notice">没有符合筛选条件的任务。</p>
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
          <div class="scope-controls">
            <label class="field-row"><span>已登记分析范围</span><select :value="selectedReference?.properties.area_id ?? ''" :disabled="!collection?.features.length" @change="chooseReference(($event.target as HTMLSelectElement).value)">
              <option value="" disabled>选择分析范围</option>
              <option v-for="area in collection?.features" :key="area.id" :value="area.properties.area_id">{{ area.properties.name }}</option>
            </select></label>
            <el-select :model-value="selectedUnit?.id" :disabled="!managementUnits.length" filterable placeholder="搜索灌区或灌片" aria-label="按名称选管理单元" @change="chooseUnit">
              <el-option-group v-for="group in unitGroups" :key="group.type" :label="group.label">
                <el-option v-for="unit in managementUnits.filter((item) => item.properties.unit_type === group.type)" :key="unit.id" :label="unit.properties.name" :value="unit.id" />
              </el-option-group>
            </el-select>
            <span v-if="unitsLoading" role="status">正在读取管理单元…</span>
            <span v-else-if="unitsError" role="alert">{{ unitsError }} <button class="save-local" @click="loadUnits">重试</button></span>
          </div>
          <p v-if="loadError" class="submit-error" role="alert">{{ loadError }}</p>
          <ReferenceAreaMap task-selection :collection="collection" :initial-selection="taskDraft.area" :preferred-area-id="selectedReference?.properties.area_id" @selection="updateArea" />
          <div class="scope-strip" role="status">
            <strong>{{ selectionName || '尚未选定范围' }}</strong>
            <span v-if="taskDraft.area?.management_unit_revision">边界版本 {{ taskDraft.area.management_unit_revision }}</span>
            <span v-if="taskDraft.area">{{ areaLabel }}</span>
          </div>
        </section>

        <section v-else-if="step === 1" class="wizard-parameters" aria-label="配置参数">
          <div class="scope-strip"><strong>已选范围</strong><span>{{ selectionName }} · {{ areaLabel }}</span></div>
          <div class="parameter-grid">
            <label class="field-row wide-field"><span>任务名称</span><input v-model.trim="form.name" maxlength="80" placeholder="例如：江夏区夏季分析" /></label>
            <label class="field-row"><span>开始日期</span><input v-model="form.periodStart" type="date" /></label>
            <label class="field-row"><span>结束日期</span><input v-model="form.periodEnd" type="date" /></label>
            <label class="field-row"><span>种植季</span><select v-model="form.season" @change="resetQuota"><option v-for="[code, name] in riceSeasons" :key="code" :value="code">{{ name }}</option></select></label>
            <label class="field-row"><span>测算时段</span><select v-model="form.quotaScope" @change="resetQuota"><option value="seasonal">整季</option><option value="stage">生育阶段</option></select></label>
            <label v-if="form.quotaScope === 'stage'" class="field-row"><span>生育阶段</span><select v-model="form.growthStage" @change="resetQuota"><option v-if="!stages.some(([code]) => code === form.growthStage)" :value="form.growthStage" disabled>选择阶段</option><option v-for="stage in stages" :key="stage[0]" :value="stage[0]">{{ stage[1] }}</option></select></label>
          </div>
          <div v-if="form.quotaScope === 'stage' && (loadingAgronomy || agronomy?.recommended_stage || agronomyError)" class="scope-strip stage-strip">
            <span v-if="loadingAgronomy">正在查找适用作物历…</span>
            <button v-else-if="agronomy?.recommended_stage" type="button" class="save-local" @click="form.growthStage = agronomy.recommended_stage.code; resetQuota()">采用推荐 · {{ agronomy.recommended_stage.name }}</button>
            <span v-else>{{ agronomyError }}</span>
          </div>
          <div class="parameter-grid">
            <template v-if="!manualQuota">
              <label class="field-row"><span>定额省份</span><select v-model="form.quotaProvince" :disabled="!!selectedReference?.properties.administrative_code" @change="form.quotaZone = ''; resetQuota()"><option value="">选择省份</option><option v-for="[code, name] in quotaProvinces" :key="code" :value="code">{{ name }}</option></select></label>
              <label v-if="selectedReference?.properties.quota_zone_name" class="field-row"><span>灌溉分区</span><output>{{ selectedReference.properties.quota_zone_name }}</output></label>
              <label v-else-if="quotaZones.length" class="field-row"><span>灌溉分区</span><select v-model="form.quotaZone" @change="resetQuota"><option value="">全部分区</option><option v-for="[code, name] in quotaZones" :key="code" :value="code">{{ name }}</option></select></label>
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
            <p>取自江夏样区 2025 年成果</p>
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
            <div><dt>灌溉定额</dt><dd>{{ quotaValue }} m³/亩 · {{ quotaSource }}</dd><button class="text-action" @click="step = 1">修改</button></div>
            <div v-if="demand != null"><dt>参考需水试算</dt><dd>{{ showNumber(demand) }} m³</dd><RouterLink class="text-action" to="/results">查看遥感成果</RouterLink></div>
            <div v-if="manifest && canUseLocalPipeline"><dt>本地模型输入</dt><dd>{{ manifest.scene_id }}</dd><button class="text-action" @click="step = 1">修改</button></div>
          </dl>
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
          <button v-if="step < 2" type="button" class="save-draft" :disabled="step === 0 ? !taskDraft.area : !readyForReview" @click="step++">下一步</button>
          <button v-else-if="canUseLocalPipeline && manifest" type="button" class="save-local" :disabled="!readyForReview || Boolean(runBlock) || submitting" @click="submitRun">{{ submitting ? '正在提交…' : '运行本地模型' }}</button>
        </footer>
      </div>
    </template>
  </section>
</template>
