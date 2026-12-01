<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import ReferenceAreaMap from '@/components/ReferenceAreaMap.vue'
import ModelOperationStatus from '@/components/ModelOperationStatus.vue'
import { ApiRequestError, api } from '@/services/api'
import { dateTime, operationLabels, stageLabel, stages } from '@/services/taskLabels'
import { useTaskDraftStore, type TaskConfiguration } from '@/stores/taskDraft'
import type { AgronomyRecommendationResponse, AnalysisTaskDraftResponse, ManagementUnitFeature, ModelPipelineCreate, ModelPipelineOperationResponse, ReferenceAreaFeatureCollection } from '@/types/api'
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
const editorState = computed(() => JSON.stringify([form, taskDraft.area]))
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
const selectionName = computed(() => {
  switch (taskDraft.area?.method) {
    case 'management_unit': return selectedUnit.value?.properties.name ?? taskDraft.area.management_unit_id
    case 'rectangle': return '矩形框选'
    case 'polygon': return '手绘多边形'
    case 'reference_area': return collection.value?.features.find((area) => area.properties.area_id === taskDraft.area?.source_area_id)?.properties.name ?? '参考区域'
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

async function loadOperations() {
  operationsLoading.value = true
  operationsError.value = ''
  try {
    operations.value = (await api.modelPipelineOperations()).items
  } catch (reason) {
    operationsError.value = reason instanceof ApiRequestError && [404, 405].includes(reason.status)
      ? '当前服务暂未提供历史任务列表。已保存的草稿可从「恢复编辑」打开。'
      : '任务记录读取失败。'
  } finally {
    operationsLoading.value = false
  }
}

const validation = computed(() => ({
  area: taskDraft.area !== null,
  name: form.name.trim().length >= 2 && form.name.trim().length <= 80,
  year: form.analysisYear >= 2020 && form.analysisYear <= 2100,
  period: Boolean(form.periodStart && form.periodEnd && form.periodStart <= form.periodEnd),
  quota: form.quotaM3PerMu !== null && form.quotaM3PerMu > 0,
  source: form.quotaSource.trim().length >= 2,
  quotaConfirmed: form.quotaConfirmed,
}))
const valid = computed(() => Object.values(validation.value).every(Boolean))
const validForRegistration = computed(() => valid.value && (!taskDraft.base || changeReason.value.trim().length >= 2))
const readyForReview = computed(() => valid.value && form.stageConfirmed)
const matchingConfig = computed(() => manifest.value?.units.find((unit) =>
  unit.unit_id === taskDraft.area?.management_unit_id && unit.unit_revision === taskDraft.area?.management_unit_revision,
))
const runBlock = computed(() => {
  if (!taskDraft.area?.management_unit_id) return '本地模型运行需要已登记的管理单元。绘制的范围可先保存为草稿。'
  if (!manifest.value) return '请在配置参数中导入包含影像、配准结果、模型权重和观测掩膜的本地模型输入配置。'
  if (!matchingConfig.value) return '输入配置未包含当前管理单元及其边界版本。'
  if (manifest.value.observation_start !== form.periodStart || manifest.value.observation_end !== form.periodEnd) return '输入配置的观测时期须与分析日期一致。'
  if (!form.quotaVersion?.trim()) return '请填写经核验的定额版本。'
  return ''
})
const newerBackendRevision = computed(() => {
  if (!taskDraft.registered) return null
  const latest = backendDrafts.value.find((draft) => draft.draft_id === taskDraft.registered?.draftId)
  return latest && latest.revision > taskDraft.registered.revision ? latest.revision : null
})
const calculationAreaM2 = computed(() => taskDraft.area?.candidate_area_square_metres ?? taskDraft.area?.area_square_metres ?? null)
const areaLabel = computed(() => {
  if (!taskDraft.area || calculationAreaM2.value === null) return '未选择'
  if (taskDraft.area.candidate_area_square_metres) return `${(calculationAreaM2.value * 0.0015).toLocaleString(undefined, { maximumFractionDigits: 2 })} 亩候选区`
  return `${(taskDraft.area.area_square_metres / 1_000_000).toFixed(2)} km²分析范围`
})

let agronomyRequest = 0

async function loadAgronomyRecommendation() {
  const request = ++agronomyRequest
  if (!form.periodStart || form.season !== 'single_season_rice' || !selectionName.value?.includes('悦来灌区')) return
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

function updateArea(value: AnalysisAreaSelection | null) {
  taskDraft.setArea(value, true)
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
  if (submitting.value || !readyForReview.value || runBlock.value || !manifest.value || !matchingConfig.value) return
  submitting.value = true
  submitError.value = ''
  try {
    const run = await api.createModelPipelineOperation({
      ...manifest.value,
      task_name: form.name,
      quota_version: form.quotaVersion?.trim(),
      result_id: `task_${runKey.replaceAll('-', '')}`,
      growth_stage: form.growthStage,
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
  Object.assign(form, { quotaVersion: '', stageConfirmed: false }, taskDraft.configuration)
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
  savedEditorState.value = editorState.value
  draftPicker.value?.close()
  editing.value = true
  editorKey.value++
  await nextTick()
  restoring.value = false
  void loadAgronomyRecommendation()
}

function closeEditor() {
  if (editorState.value !== savedEditorState.value && !window.confirm('返回列表会放弃未保存的改动。继续？')) return
  editing.value = false
  void router.replace({ path: '/tasks' })
  void loadOperations()
}

function saveDraft() {
  taskDraft.saveLocalDraft({ ...form })
  savedEditorState.value = editorState.value
  savedMessage.value = '已保存本机草稿，可从「恢复编辑」继续。'
}

function restoreDraft(value: AnalysisTaskDraftResponse) {
  return openEditor(() => taskDraft.restoreFromBackend(value), `已恢复「${value.name}」第 ${value.revision} 版`)
}

async function registerDraft() {
  if (!validForRegistration.value || !taskDraft.area || form.quotaM3PerMu === null) return
  submitting.value = true
  submitError.value = ''
  if (JSON.stringify(form) !== JSON.stringify(taskDraft.configuration)) {
    taskDraft.saveConfiguration({ ...form })
  }
  const stageName = stages.find((stage) => stage[0] === form.growthStage)?.[1] ?? form.growthStage
  try {
    const payload = {
      name: form.name,
      result_mode: 'illustrative',
      crop_code: 'rice',
      analysis_year: form.analysisYear,
      season: form.season,
      growth_stage_code: form.growthStage,
      growth_stage_name: stageName,
      analysis_start: form.periodStart,
      analysis_end: form.periodEnd,
      quota_value_m3_per_mu: form.quotaM3PerMu,
      quota_source: form.quotaSource,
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
watch(() => [form.periodStart, form.season, taskDraft.area?.management_unit_id], () => {
  if (!restoring.value) {
    if (form.periodStart) form.analysisYear = Number(form.periodStart.slice(0, 4))
    form.stageConfirmed = false
    form.quotaConfirmed = false
    agronomy.value = null
    agronomyError.value = ''
    loadingAgronomy.value = false
    void loadAgronomyRecommendation()
  }
})
watch(() => [editorState.value, manifest.value], () => { runKey = crypto.randomUUID() })
watch(operationId, () => { if (!operationId.value && !editing.value) void loadOperations() })

onMounted(async () => {
  void loadOperations()
  if (route.query.scope === 'selected' && taskDraft.area) {
    await openEditor(() => undefined)
  } else if (route.query.new === '1') {
    await openEditor(taskDraft.startNew)
  }
  void loadUnits()
  try {
    collection.value = await api.referenceAreas()
  } catch (reason) {
    loadError.value = reason instanceof ApiRequestError ? reason.message : '参考边界读取失败'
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
          </div>
          <input v-model="search" type="search" aria-label="搜索任务" placeholder="搜索任务名称、区域或编号" />
        </div>
        <div v-if="operationsLoading" class="screen-notice" role="status">正在读取任务记录…</div>
        <div v-else-if="operationsError" class="screen-notice" role="alert">{{ operationsError }} <button class="save-local" @click="loadOperations">重试</button></div>
        <template v-else>
          <div class="table-scroll">
            <table class="line-table">
              <thead><tr><th>任务名称</th><th>区域</th><th>分析时期</th><th>生育阶段</th><th>创建时间</th><th>状态</th></tr></thead>
              <tbody><tr v-for="task in filteredOperations" :key="task.operation_id">
                <td><RouterLink :to="{ path: '/tasks', query: { operation: task.operation_id } }">{{ task.task_name || task.scene_id || task.operation_id }}</RouterLink></td>
                <td>{{ operationRegion(task) }}</td><td>{{ task.observation_start ? task.observation_start + ' 至 ' + task.observation_end : '—' }}</td>
                <td>{{ stageLabel(task.growth_stage) }}</td><td>{{ dateTime(task.submitted_at) }}</td>
                <td><span class="status-pill" :data-status="task.status">{{ operationLabels[task.status] }}</span></td>
              </tr></tbody>
            </table>
          </div>
          <p v-if="!filteredOperations.length" class="screen-notice">{{ operations.length ? '没有符合筛选条件的任务。' : '暂无已提交的分析任务。' }}</p>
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
            <el-select :model-value="selectedUnit?.id" :disabled="!managementUnits.length" filterable placeholder="搜索灌区或灌片" aria-label="按名称选管理单元" @change="chooseUnit">
              <el-option-group v-for="group in unitGroups" :key="group.type" :label="group.label">
                <el-option v-for="unit in managementUnits.filter((item) => item.properties.unit_type === group.type)" :key="unit.id" :label="unit.properties.name" :value="unit.id" />
              </el-option-group>
            </el-select>
            <span v-if="unitsLoading" role="status">正在读取管理单元…</span>
            <span v-else-if="unitsError" role="alert">{{ unitsError }} <button class="save-local" @click="loadUnits">重试</button></span>
            <span v-else-if="!managementUnits.length">暂无已启用的管理单元，可在地图上绘制范围。</span>
          </div>
          <p v-if="loadError" class="submit-error" role="alert">{{ loadError }}</p>
          <ReferenceAreaMap task-selection :collection="collection" :initial-selection="taskDraft.area" @selection="updateArea" />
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
            <label class="field-row"><span>种植季</span><select v-model="form.season"><option value="single_season_rice">单季稻</option><option value="early_rice">早稻</option><option value="late_rice">晚稻</option></select></label>
            <label class="field-row"><span>生育阶段</span><select v-model="form.growthStage" @change="form.stageConfirmed = false; form.quotaConfirmed = false"><option v-if="!stages.some(([code]) => code === form.growthStage)" :value="form.growthStage" disabled>请选择生育阶段</option><option v-for="stage in stages" :key="stage[0]" :value="stage[0]">{{ stage[1] }}</option></select></label>
          </div>
          <div class="scope-strip stage-strip">
            <span v-if="loadingAgronomy">正在查找适用作物历…</span>
            <button v-else-if="agronomy?.recommended_stage" type="button" class="save-local" @click="form.growthStage = agronomy.recommended_stage.code; form.stageConfirmed = true; form.quotaConfirmed = false">采用推荐 · {{ agronomy.recommended_stage.name }}</button>
            <span v-else>{{ agronomyError || '请按当地农情选择并确认生育阶段。' }}</span>
            <button type="button" class="save-local" :disabled="form.stageConfirmed || !stages.some(([code]) => code === form.growthStage)" @click="form.stageConfirmed = true">{{ form.stageConfirmed ? '阶段已确认' : '确认当前阶段' }}</button>
          </div>
          <div class="parameter-grid">
            <label class="field-row"><span>定额（m³/亩）</span><input v-model.number="form.quotaM3PerMu" type="number" min="0.01" step="0.01" @input="form.quotaConfirmed = false" /></label>
            <label class="field-row"><span>定额版本</span><input v-model.trim="form.quotaVersion" maxlength="100" @input="form.quotaConfirmed = false" /></label>
            <label class="field-row wide-field"><span>定额来源</span><input v-model.trim="form.quotaSource" maxlength="500" @input="form.quotaConfirmed = false" /></label>
          </div>
          <label class="quota-confirmation"><input v-model="form.quotaConfirmed" type="checkbox" />已核验该定额适用于当前区域及生育阶段</label>
          <label class="field-row pipeline-input"><span>数据源与模型配置</span><input type="file" accept=".json,application/json" @change="readManifest" /><small>{{ manifestName || '运行本地模型时导入已有的模型输入配置。' }}</small></label>
          <p v-if="manifestError" class="submit-error" role="alert">{{ manifestError }}</p>
          <div v-if="manifest" class="scope-strip"><strong>数据源 {{ manifest.scene_id }}</strong><span>模型权重 {{ manifest.checkpoint_path.split(/[\\/]/).pop() }}</span></div>
        </section>

        <section v-else class="wizard-review" aria-label="核对提交">
          <h2>核对提交</h2>
          <dl class="review-list">
            <div><dt>任务名称</dt><dd>{{ form.name }}</dd><button class="text-action" @click="step = 1">修改</button></div>
            <div><dt>分析范围</dt><dd>{{ selectionName }} · {{ areaLabel }}<template v-if="taskDraft.area?.management_unit_revision"> · 第 {{ taskDraft.area.management_unit_revision }} 版</template></dd><button class="text-action" @click="step = 0">修改</button></div>
            <div><dt>分析时期</dt><dd>{{ form.periodStart }} 至 {{ form.periodEnd }} · {{ {single_season_rice:'单季稻',early_rice:'早稻',late_rice:'晚稻'}[form.season] }}</dd><button class="text-action" @click="step = 1">修改</button></div>
            <div><dt>生育阶段</dt><dd>{{ stageLabel(form.growthStage) }} · 已确认</dd><button class="text-action" @click="step = 1">修改</button></div>
            <div><dt>数据源 / 模型</dt><dd>{{ manifest ? manifest.scene_id + ' · ' + manifest.checkpoint_path.split(/[\\/]/).pop() : '待导入运行配置' }}</dd><button class="text-action" @click="step = 1">修改</button></div>
            <div><dt>阶段灌溉定额</dt><dd>{{ form.quotaM3PerMu }} m³/亩 · {{ form.quotaVersion || '未填写版本' }} · {{ form.quotaSource }}</dd><button class="text-action" @click="step = 1">修改</button></div>
          </dl>
          <p class="screen-notice">{{ runBlock || '此配置提交到本地模型队列，执行候选面积统计。成果的阶段需水仍须经业务计算确认。' }}</p>
          <label v-if="taskDraft.base && !taskDraft.registered" class="field-row"><span>草稿版本变更原因</span><input v-model.trim="changeReason" maxlength="500" /></label>
        </section>

        <p v-if="savedMessage" class="saved-message" role="status">{{ savedMessage }}</p>
        <p v-if="submitError" class="submit-error" role="alert">{{ submitError }}</p>
        <p v-if="newerBackendRevision" class="version-warning">后台已有第 {{ newerBackendRevision }} 版，可从「恢复编辑」载入。</p>
        <footer class="wizard-actions">
          <button v-if="step > 0" type="button" class="save-local" :disabled="submitting" @click="step--">上一步</button>
          <button type="button" class="save-local" :disabled="submitting" @click="saveDraft">保存草稿</button>
          <button v-if="step === 2" type="button" class="save-local" :disabled="!validForRegistration || submitting || Boolean(taskDraft.registered)" @click="registerDraft">{{ taskDraft.registered ? '已登记后台' : '登记后台草稿' }}</button>
          <button v-if="step < 2" type="button" class="save-draft" :disabled="step === 0 ? !taskDraft.area : !readyForReview" @click="step++">下一步</button>
          <button v-else type="button" class="save-draft" :disabled="!readyForReview || Boolean(runBlock) || submitting" @click="submitRun">{{ submitting ? '正在提交…' : '提交分析' }}</button>
        </footer>
      </div>
    </template>
  </section>
</template>
