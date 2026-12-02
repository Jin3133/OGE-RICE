<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'

import { api } from '@/services/api'
import { dateTime, operationLabels, stageLabel } from '@/services/taskLabels'
import type { ModelPipelineOperationResponse } from '@/types/api'

const props = defineProps<{ operationId: string }>()
const operation = ref<ModelPipelineOperationResponse | null>(null)
const error = ref('')
let timer: ReturnType<typeof setTimeout> | undefined
let active = true

const timeline = computed(() => {
  const status = operation.value?.status
  return [
    { label: '进入队列', state: status === 'queued' ? 'current' : 'done' },
    { label: '模型与面积统计', state: status === 'queued' ? 'pending' : status === 'running' ? 'current' : status === 'failed' ? 'failure' : 'done' },
    { label: '业务成果', state: operation.value?.business_result_task_id ? 'done' : 'pending' },
  ]
})

async function refresh() {
  clearTimeout(timer)
  try {
    const result = await api.modelPipelineOperation(props.operationId)
    if (!active) return
    operation.value = result
    error.value = ''
    if (result.status === 'queued' || result.status === 'running') timer = setTimeout(refresh, 3500)
  } catch (reason) {
    if (active) error.value = reason instanceof Error ? reason.message : '任务状态读取失败'
  }
}

onMounted(refresh)
onUnmounted(() => { active = false; clearTimeout(timer) })
</script>

<template>
  <header class="screen-heading">
    <div><h1>任务详情</h1><p v-if="operation">{{ operation.task_name || operation.scene_id || operation.operation_id }}</p></div>
    <RouterLink class="save-local" to="/tasks">返回任务列表</RouterLink>
  </header>
  <p v-if="error" class="screen-notice" role="alert">{{ error }} <button class="save-local" @click="refresh">重试读取</button></p>
  <p v-else-if="!operation" class="screen-notice" role="status">正在读取任务状态…</p>
  <template v-if="operation">
    <div class="scope-strip" aria-live="polite"><span class="status-pill" :data-status="operation.status">{{ operationLabels[operation.status] }}</span><span v-if="operation.status === 'queued'">任务已提交，正在等待执行</span></div>
    <p v-if="operation.error_message || operation.error_code" class="screen-notice warning" role="alert">{{ operation.error_message || operation.error_code }}</p>
    <div class="operation-layout">
      <ol class="operation-timeline">
        <li v-for="item in timeline" :key="item.label" :data-state="item.state"><span aria-hidden="true">{{ item.state === 'done' ? '✓' : item.state === 'failure' ? '×' : '●' }}</span>{{ item.label }}</li>
      </ol>
      <dl class="review-list">
        <div><dt>本地任务编号</dt><dd>{{ operation.operation_id }}</dd></div>
        <div><dt>创建时间</dt><dd>{{ dateTime(operation.submitted_at) }}</dd></div>
        <div><dt>开始时间</dt><dd>{{ dateTime(operation.started_at) }}</dd></div>
        <div><dt>结束时间</dt><dd>{{ dateTime(operation.finished_at) }}</dd></div>
        <div><dt>数据源</dt><dd>{{ operation.scene_id || '—' }}</dd></div>
        <div><dt>生育阶段</dt><dd>{{ stageLabel(operation.growth_stage) }}</dd></div>
        <div><dt>定额版本</dt><dd>{{ operation.quota_version || '—' }}</dd></div>
      </dl>
    </div>
    <footer class="wizard-actions"><RouterLink v-if="operation.business_result_task_id" class="save-draft" :to="{ path: '/results', query: { task: operation.business_result_task_id, version: operation.result_revision ?? undefined } }">查看成果</RouterLink></footer>
  </template>
</template>
