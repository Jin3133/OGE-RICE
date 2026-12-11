<script setup lang="ts">
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import BusinessResultMap from '@/components/BusinessResultMap.vue'
const SpatialResultMap = defineAsyncComponent(() => import('@/components/SpatialResultMap.vue'))
import type { SpatialWorkspaceResponse } from '@/types/spatialWorkspace'
import { sampleAreaId, showNumber, yuelaiAreaId } from '@/lib/analysisData'
import { yuelaiReferenceArea } from '@/lib/yuelai'
import { api } from '@/services/api'
import { dateTime, operationLabels, stageLabel } from '@/services/taskLabels'
import type { ManagementUnitFeature, ModelPipelineOperationResponse, OgeAssessment, OgeLiveOperation, ReferenceAreaFeature, YuelaiAssessment } from '@/types/api'

const router = useRouter()
const spatial = ref<SpatialWorkspaceResponse | null>(null)
const showSpatial = ref(true)
const selectedSpatialId = ref<string | null>(null)
const spatialReady = computed(() => !!spatial.value?.units.features.length)
const spatialStatus = computed(() => spatial.value?.current_operation?.status ?? 'succeeded')
const savedYuelaiRuns = ref<OgeLiveOperation[]>([])
const tasks = ref<ModelPipelineOperationResponse[]>([])
const units = ref<ManagementUnitFeature[]>([])
const sample = ref<ReferenceAreaFeature>()
const assessment = ref<OgeAssessment | null>(null)
const yuelaiAssessment = ref<YuelaiAssessment | null>(null)
const yuelaiArea = ref<ReferenceAreaFeature>()
const yuelaiOperation = ref<OgeLiveOperation | null>(null)
const showYuelai = ref(true)
const showSample = ref(false)
const selected = ref<ModelPipelineOperationResponse | null>(null)
const loading = ref(true)
const error = ref('')
const syncError = ref(false)
let timer: ReturnType<typeof setTimeout> | undefined
let disposed = false
const yuelaiStatus = computed(() => yuelaiOperation.value?.status ?? 'succeeded')
const counts = computed(() => (['queued', 'running', 'succeeded'] as const).map((status) => ({
  label: operationLabels[status],
  value: tasks.value.filter((task) => task.status === status).length + Number(status === 'succeeded' && !!assessment.value)
    + Number(!!(yuelaiAssessment.value || yuelaiOperation.value) && status === yuelaiStatus.value)
    + savedYuelaiRuns.value.filter((run) => run.status === status).length + Number(spatialReady.value && status === spatialStatus.value),
})))
const mapUnit = computed(() => showYuelai.value && yuelaiArea.value ? yuelaiArea.value
  : units.value.find((unit) => selected.value?.unit_ids?.includes(unit.properties.unit_id)) ?? sample.value ?? units.value[0])

async function syncYuelai() {
  clearTimeout(timer)
  try {
    const [status, saved, spatialResult] = await Promise.all([api.yuelaiLiveStatus(), api.yuelaiTaskRuns(), api.spatialWorkspace().catch(() => null)])
    if (spatialResult) { spatial.value = spatialResult; if (spatialResult.units.features.length && showSpatial.value) showYuelai.value = false }
    if (disposed) return
    yuelaiOperation.value = status.latest
    savedYuelaiRuns.value = saved
    if (syncError.value && error.value) {
      const history = await api.modelPipelineOperations()
      if (disposed) return
      tasks.value = history.items
      error.value = ''
    }
    syncError.value = false
    if (status.latest?.assessment_revision && status.latest.assessment_revision > (yuelaiAssessment.value?.revision ?? 0)) {
      const snapshot = await api.yuelaiAssessment()
      if (disposed) return
      yuelaiAssessment.value = snapshot
      if (snapshot) yuelaiArea.value = yuelaiReferenceArea(snapshot)
    }
  } catch { syncError.value = true }
  if (!disposed && (syncError.value || ['queued', 'running'].includes(yuelaiOperation.value?.status ?? '') || savedYuelaiRuns.value.some((run) => ['queued', 'running'].includes(run.status)) || ['queued', 'running'].includes(spatialStatus.value))) timer = setTimeout(syncYuelai, 4000)
}

async function load() {
  loading.value = true
  error.value = ''
  const [history, areas, reference, oge, yuelai, config] = await Promise.allSettled([
    api.modelPipelineOperations(), api.managementUnits(), api.referenceAreas(), api.ogeAssessment(),
    api.yuelaiAssessment(), api.yuelaiConfiguration(),
  ])
  if (history.status === 'fulfilled') tasks.value = history.value.items
  else error.value = '任务记录读取失败。'
  if (areas.status === 'fulfilled') units.value = areas.value.features.filter((unit) => unit.properties.status === 'active')
  if (reference.status === 'fulfilled') sample.value = reference.value.features.find((area) => area.properties.area_id === sampleAreaId)
  if (oge.status === 'fulfilled') assessment.value = oge.value
  if (yuelai.status === 'fulfilled') yuelaiAssessment.value = yuelai.value
  const yuelaiBoundary = yuelaiAssessment.value ?? (config.status === 'fulfilled' ? config.value : null)
  if (yuelaiBoundary) yuelaiArea.value = yuelaiReferenceArea(yuelaiBoundary)
  await syncYuelai()
  loading.value = false
}

onMounted(load)
onBeforeUnmount(() => { disposed = true; clearTimeout(timer) })
</script>

<template>
  <section class="screen overview-screen">
    <header class="screen-heading">
      <div><h1>系统总览</h1><p>水稻种植监测与参考灌溉需水</p></div>
      <RouterLink class="save-draft" :to="{ path: '/tasks', query: { new: '1' } }">＋ 新建任务</RouterLink>
    </header>
    <div class="overview-counts" aria-label="最近任务状态">
      <div v-for="item in counts" :key="item.label"><span>{{ item.label }}</span><strong>{{ loading || error ? '—' : item.value }}</strong></div>
    </div>
    <div class="overview-split">
      <section>
        <header class="inline-heading"><h2>分析范围</h2><RouterLink to="/resources">空间数据 ›</RouterLink></header>
        <SpatialResultMap v-if="showSpatial && spatialReady" :units="spatial!.units.features" :boundary="yuelaiArea" :mask="spatial!.mask" :selected-id="selectedSpatialId" @select="selectedSpatialId = $event" />
        <BusinessResultMap v-else-if="mapUnit" :key="mapUnit.id" :unit="mapUnit" />
        <div v-else class="map-state">{{ loading ? '正在读取分析范围…' : '可在空间数据中选择或导入范围' }}</div>
      </section>
      <section>
        <header class="inline-heading"><h2>最近任务</h2><RouterLink to="/tasks">全部任务 ›</RouterLink></header>
        <p v-if="syncError" class="screen-notice" role="status">运行状态正在重新连接，已有记录已保留。</p>
        <p v-if="error" role="alert" class="screen-notice">{{ error }} <button class="save-local" @click="load">重试</button></p>
        <p v-else-if="loading || (!tasks.length && !assessment && !yuelaiAssessment && !yuelaiOperation && !savedYuelaiRuns.length)" class="screen-notice">{{ loading ? '正在读取任务…' : '暂无已提交的分析任务。' }}</p>
        <div v-if="spatialReady" class="recent-task" :class="{ selected: showSpatial }">
          <button type="button" :aria-expanded="showSpatial" @click="showSpatial = !showSpatial; showYuelai = false; showSample = false; selected = null"><span><strong>悦来 · 分区需水研判</strong><small>第 {{ spatial?.revision }} 版 · {{ spatial?.metrics.unit_count }} 个分析分区</small></span><span class="status-pill" :data-status="spatialStatus">{{ operationLabels[spatialStatus] }}</span></button>
          <div v-if="showSpatial" class="recent-detail"><p>本次范围种植面积 {{ showNumber(spatial!.metrics.candidate_area_mu) }} 亩</p><p>参考需水 {{ showNumber(spatial!.metrics.reference_demand_m3 / 10000) }} 万 m³</p><RouterLink class="save-draft" :to="{ path: '/results', query: { task: yuelaiAreaId } }">打开空间成果工作台</RouterLink></div>
        </div>
        <div v-for="run in savedYuelaiRuns" :key="run.operation_id" class="recent-task">
          <button type="button" @click="router.push({ path: '/results', query: { task: yuelaiAreaId, draft: run.task?.draft_id } })">
            <span><strong>{{ run.task?.name }}</strong><small>已保存任务 · 第 {{ run.task?.revision }} 版</small></span>
            <span class="status-pill" :data-status="run.status">{{ operationLabels[run.status] }}</span>
          </button>
        </div>
        <div v-if="yuelaiAssessment || yuelaiOperation" class="recent-task" :class="{ selected: showYuelai }">
          <button type="button" :aria-expanded="showYuelai" @click="showYuelai = !showYuelai; showSpatial = false; showSample = false; selected = null">
            <span><strong>{{ spatialReady ? '悦来 · 全区任务与历史' : '悦来灌区 · 单季稻需水分析' }}</strong><small>OGE · {{ yuelaiAssessment ? `第 ${yuelaiAssessment.revision} 版` : '云端任务' }}</small></span>
            <span class="status-pill" :data-status="yuelaiStatus">{{ operationLabels[yuelaiStatus] }}</span>
          </button>
          <div v-if="showYuelai" class="recent-detail">
            <template v-if="yuelaiAssessment"><p>遥感估算种植面积 {{ showNumber(yuelaiAssessment.candidate_area_mu) }} 亩</p><p>种植季参考需水 {{ showNumber(yuelaiAssessment.reference_demand_m3 / 10_000) }} 万 m³</p></template>
            <p v-else-if="['queued', 'running'].includes(yuelaiStatus)">正在获取云端面积并计算种植季参考需水。</p>
            <p v-else>{{ yuelaiOperation?.error_message ?? '本次运行已结束，可查看任务详情。' }}</p>
            <RouterLink class="save-draft" :to="{ path: '/results', query: { task: yuelaiAreaId } }">查看悦来成果</RouterLink>
          </div>
        </div>
        <div v-if="assessment" class="recent-task" :class="{ selected: showSample }">
          <button type="button" :aria-expanded="showSample" @click="showSample = !showSample; showSpatial = false; showYuelai = false; selected = null">
            <span><strong>江夏 1 公里样区</strong><small>OGE · 第 {{ assessment.revision }} 版</small></span>
            <span class="status-pill" data-status="succeeded">已完成</span>
          </button>
          <div v-if="showSample" class="recent-detail">
            <p>遥感估算种植面积 {{ showNumber(assessment.source.candidate_area_m2) }} m²</p>
            <RouterLink class="save-draft" :to="{ path: '/results', query: { task: sampleAreaId } }">查看成果</RouterLink>
          </div>
        </div>
        <div v-for="task in tasks.slice(0, 5)" :key="task.operation_id" class="recent-task" :class="{ selected: selected?.operation_id === task.operation_id }">
          <button type="button" :aria-expanded="selected?.operation_id === task.operation_id" @click="showSample = false; showYuelai = false; showSpatial = false; selected = selected?.operation_id === task.operation_id ? null : task">
            <span><strong>{{ task.task_name || task.scene_id || task.operation_id }}</strong><small>{{ dateTime(task.submitted_at) }}</small></span>
            <span class="status-pill" :data-status="task.status">{{ operationLabels[task.status] }}</span>
          </button>
          <div v-if="selected?.operation_id === task.operation_id" class="recent-detail">
            <p>生育阶段：{{ stageLabel(task.growth_stage) }}</p>
            <RouterLink class="save-local" :to="{ path: '/tasks', query: { operation: task.operation_id } }">查看进度</RouterLink>
            <RouterLink v-if="task.business_result_task_id" class="save-draft" :to="{ path: '/results', query: { task: task.business_result_task_id, version: task.result_revision ?? undefined } }">查看成果</RouterLink>
          </div>
        </div>
      </section>
    </div>
  </section>
</template>
