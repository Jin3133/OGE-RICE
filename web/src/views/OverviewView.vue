<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import BusinessResultMap from '@/components/BusinessResultMap.vue'
import { api } from '@/services/api'
import { dateTime, operationLabels, stageLabel } from '@/services/taskLabels'
import type { ManagementUnitFeature, ModelPipelineOperationResponse } from '@/types/api'

const tasks = ref<ModelPipelineOperationResponse[]>([])
const units = ref<ManagementUnitFeature[]>([])
const selected = ref<ModelPipelineOperationResponse | null>(null)
const loading = ref(true)
const error = ref('')
const counts = computed(() => (['queued', 'running', 'succeeded'] as const).map((status) => ({
  label: operationLabels[status], value: tasks.value.filter((task) => task.status === status).length,
})))
const mapUnit = computed(() => units.value.find((unit) => selected.value?.unit_ids?.includes(unit.properties.unit_id)) ?? units.value[0])

async function load() {
  loading.value = true
  error.value = ''
  const [history, areas] = await Promise.allSettled([api.modelPipelineOperations(), api.managementUnits()])
  if (history.status === 'fulfilled') tasks.value = history.value.items
  else error.value = '任务记录读取失败。'
  if (areas.status === 'fulfilled') units.value = areas.value.features.filter((unit) => unit.properties.status === 'active')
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
        <header class="inline-heading"><h2>管理单元区域</h2><RouterLink to="/resources">空间数据 ›</RouterLink></header>
        <BusinessResultMap v-if="mapUnit" :key="mapUnit.id" :unit="mapUnit" />
        <div v-else class="map-state">{{ loading ? '正在读取管理单元…' : '暂无可展示的已启用管理单元' }}</div>
      </section>
      <section>
        <header class="inline-heading"><h2>最近任务</h2><RouterLink to="/tasks">全部任务 ›</RouterLink></header>
        <p v-if="error" role="alert" class="screen-notice">{{ error }} <button class="save-local" @click="load">重试</button></p>
        <p v-else-if="loading || !tasks.length" class="screen-notice">{{ loading ? '正在读取任务…' : '暂无已提交的分析任务。' }}</p>
        <div v-for="task in tasks.slice(0, 5)" v-else :key="task.operation_id" class="recent-task" :class="{ selected: selected?.operation_id === task.operation_id }">
          <button type="button" :aria-expanded="selected?.operation_id === task.operation_id" @click="selected = selected?.operation_id === task.operation_id ? null : task">
            <span><strong>{{ task.task_name || task.scene_id || task.operation_id }}</strong><small>{{ dateTime(task.submitted_at) }}</small></span>
            <span class="status-pill" :data-status="task.status">{{ operationLabels[task.status] }}</span>
          </button>
          <div v-if="selected?.operation_id === task.operation_id" class="recent-detail">
            <p>生育阶段：{{ stageLabel(task.growth_stage) }}</p>
            <RouterLink class="save-local" :to="{ path: '/tasks', query: { operation: task.operation_id } }">查看进度</RouterLink>
            <RouterLink v-if="task.business_result_task_id" class="save-draft" :to="{ path: '/results', query: { task: task.business_result_task_id } }">查看成果</RouterLink>
          </div>
        </div>
      </section>
    </div>
  </section>
</template>
