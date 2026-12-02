<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import BusinessResultMap from '@/components/BusinessResultMap.vue'
import { sampleAreaId, showNumber } from '@/lib/analysisData'
import { api } from '@/services/api'
import { dateTime, operationLabels, stageLabel } from '@/services/taskLabels'
import type { ManagementUnitFeature, ModelPipelineOperationResponse, OgeAssessment, ReferenceAreaFeature } from '@/types/api'

const tasks = ref<ModelPipelineOperationResponse[]>([])
const units = ref<ManagementUnitFeature[]>([])
const sample = ref<ReferenceAreaFeature>()
const assessment = ref<OgeAssessment | null>(null)
const showSample = ref(false)
const selected = ref<ModelPipelineOperationResponse | null>(null)
const loading = ref(true)
const error = ref('')
const counts = computed(() => (['queued', 'running', 'succeeded'] as const).map((status) => ({
  label: operationLabels[status],
  value: tasks.value.filter((task) => task.status === status).length + Number(status === 'succeeded' && !!assessment.value),
})))
const mapUnit = computed(() => units.value.find((unit) => selected.value?.unit_ids?.includes(unit.properties.unit_id)) ?? sample.value ?? units.value[0])

async function load() {
  loading.value = true
  error.value = ''
  const [history, areas, reference, oge] = await Promise.allSettled([
    api.modelPipelineOperations(), api.managementUnits(), api.referenceAreas(), api.ogeAssessment(),
  ])
  if (history.status === 'fulfilled') tasks.value = history.value.items
  else error.value = '任务记录读取失败。'
  if (areas.status === 'fulfilled') units.value = areas.value.features.filter((unit) => unit.properties.status === 'active')
  if (reference.status === 'fulfilled') sample.value = reference.value.features.find((area) => area.properties.area_id === sampleAreaId)
  if (oge.status === 'fulfilled') assessment.value = oge.value
  loading.value = false
}

onMounted(load)
</script>

<template>
  <section class="screen overview-screen">
    <header class="screen-heading">
      <div><h1>系统总览</h1><p>水稻种植监测与分阶段参考需水</p></div>
      <RouterLink class="save-draft" :to="{ path: '/tasks', query: { new: '1' } }">＋ 新建任务</RouterLink>
    </header>
    <div class="overview-counts" aria-label="最近任务状态">
      <div v-for="item in counts" :key="item.label"><span>{{ item.label }}</span><strong>{{ loading || error ? '—' : item.value }}</strong></div>
    </div>
    <div class="overview-split">
      <section>
        <header class="inline-heading"><h2>分析范围</h2><RouterLink to="/resources">空间数据 ›</RouterLink></header>
        <BusinessResultMap v-if="mapUnit" :key="mapUnit.id" :unit="mapUnit" />
        <div v-else class="map-state">{{ loading ? '正在读取分析范围…' : '可在空间数据中选择或导入范围' }}</div>
      </section>
      <section>
        <header class="inline-heading"><h2>最近任务</h2><RouterLink to="/tasks">全部任务 ›</RouterLink></header>
        <p v-if="error" role="alert" class="screen-notice">{{ error }} <button class="save-local" @click="load">重试</button></p>
        <p v-else-if="loading || (!tasks.length && !assessment)" class="screen-notice">{{ loading ? '正在读取任务…' : '暂无已提交的分析任务。' }}</p>
        <div v-if="assessment" class="recent-task" :class="{ selected: showSample }">
          <button type="button" :aria-expanded="showSample" @click="showSample = !showSample; selected = null">
            <span><strong>江夏 1 公里样区</strong><small>OGE · 第 {{ assessment.revision }} 版</small></span>
            <span class="status-pill" data-status="succeeded">已完成</span>
          </button>
          <div v-if="showSample" class="recent-detail">
            <p>遥感估算种植面积 {{ showNumber(assessment.source.candidate_area_m2) }} m²</p>
            <RouterLink class="save-draft" :to="{ path: '/results', query: { task: sampleAreaId } }">查看成果</RouterLink>
          </div>
        </div>
        <div v-for="task in tasks.slice(0, 5)" :key="task.operation_id" class="recent-task" :class="{ selected: selected?.operation_id === task.operation_id }">
          <button type="button" :aria-expanded="selected?.operation_id === task.operation_id" @click="showSample = false; selected = selected?.operation_id === task.operation_id ? null : task">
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
