<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import fixture from '../../fixtures/jiangxia-business-loop.json'

const props = defineProps<{ taskId: string; revision: number }>()
const first = fixture.results[0]!
const second = fixture.results[1]!
const storageKey = `oge-web-loop-preview:${props.taskId}:${props.revision}`
const started = ref(0)
const now = ref(Date.now())
const savedChange = ref('')
const reason = ref('')
const version = ref(1)
const comparing = ref(false)
const openResult = ref(false)
const error = ref('')
let clock: ReturnType<typeof setInterval>

const state = computed(() => !started.value ? 'ready' : now.value - started.value < 400 ? 'queued' : now.value - started.value < 1500 ? 'running' : 'succeeded')
const active = computed(() => version.value === 2 && savedChange.value ? second : first)
const volume = (value: number) => value.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

function persist(timestamp: number, change: string) {
  try {
    sessionStorage.setItem(storageKey, JSON.stringify({ started: timestamp, change }))
    return true
  } catch {
    error.value = '浏览器无法保存样例进度。'
    return false
  }
}

function start() {
  if (started.value) return
  const timestamp = Date.now()
  if (!persist(timestamp, '')) return
  now.value = started.value = timestamp
}

function saveVersion() {
  if (!reason.value.trim() || savedChange.value || !persist(started.value, reason.value.trim())) return
  savedChange.value = reason.value.trim()
  version.value = 2
  comparing.value = false
}

function download() {
  const content = { ...active.value, task_id: props.taskId, task_version: props.revision, sample: true, reason: version.value === 2 ? savedChange.value : null }
  const url = URL.createObjectURL(new Blob([JSON.stringify(content, null, 2)], { type: 'application/json' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `样例-${props.taskId}-成果-v${version.value}.json`
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

onMounted(() => {
  try {
    const saved = JSON.parse(sessionStorage.getItem(storageKey) || '{}')
    started.value = typeof saved.started === 'number' ? saved.started : 0
    savedChange.value = typeof saved.change === 'string' ? saved.change : ''
    version.value = savedChange.value ? 2 : 1
    openResult.value = state.value === 'succeeded'
  } catch {
    error.value = '无法恢复样例进度。'
  }
  clock = setInterval(() => { now.value = Date.now() }, 200)
})
onUnmounted(() => clearInterval(clock))
</script>

<template>
  <section class="task-wizard">
    <header class="screen-heading"><div><h1>当前任务</h1><p>{{ taskId }} · 任务第 {{ revision }} 版</p></div><RouterLink class="save-local" to="/tasks">返回任务列表</RouterLink></header>
    <p class="screen-notice">验收样例 · 江夏 1 公里样区。以下运行、结果和版本仅保存在当前浏览器会话。</p>
    <ol class="wizard-steps" aria-label="任务进程">
      <li class="passed"><button type="button" disabled><span>✓</span>任务已保存</button></li>
      <li :aria-current="!openResult ? 'step' : undefined"><button type="button" :disabled="!openResult" @click="openResult = false"><span>2</span>运行进度</button></li>
      <li :aria-current="openResult ? 'step' : undefined"><button type="button" :disabled="state !== 'succeeded'" @click="openResult = true"><span>3</span>成果与复核</button></li>
    </ol>
    <p v-if="error" class="submit-error" role="alert">{{ error }}</p>
    <template v-if="!openResult">
      <p class="scope-strip" role="status">{{ { ready: '待运行', queued: '已排队', running: '正在统计面积', succeeded: '样例分析完成' }[state] }}</p>
      <footer class="wizard-actions">
        <button v-if="state === 'ready'" class="save-draft" type="button" @click="start">运行分析样例</button>
        <button v-else-if="state === 'succeeded'" class="save-draft" type="button" @click="openResult = true">查看本次成果</button>
      </footer>
    </template>
    <template v-else>
      <div class="scope-strip"><strong>成果第 {{ version }} 版</strong><span>{{ active.scope }}</span></div>
      <div class="result-metrics">
        <article class="is-primary"><span>整季参考需水</span><strong>{{ volume(active.reference_demand_m3) }}</strong><small>m³</small></article>
        <article><span>遥感估算面积</span><strong>{{ active.area_mu }}</strong><small>亩</small></article>
        <article><span>整季定额</span><strong>{{ active.quota_m3_per_mu }}</strong><small>m³/亩 · {{ version === 2 ? '浅灌适蓄 P50' : '淹灌 P50' }}</small></article>
      </div>
      <footer class="wizard-actions">
        <label v-if="savedChange">成果版本 <select v-model.number="version"><option :value="1">第 1 版 · 原结果</option><option :value="2">第 2 版 · 定额修正</option></select></label>
        <button class="save-local" type="button" @click="download">导出当前版本</button>
        <button v-if="!savedChange" class="save-draft" type="button" @click="comparing = !comparing">调整定额</button>
      </footer>
      <section v-if="comparing">
        <p class="scope-strip">改用浅灌适蓄 P50，面积仍为 {{ first.area_mu }} 亩。{{ volume(first.reference_demand_m3) }} → {{ volume(second.reference_demand_m3) }} m³</p>
        <label class="field-row"><span>修正原因</span><input v-model="reason" maxlength="500" /></label>
        <button class="save-draft" type="button" :disabled="!reason.trim()" @click="saveVersion">保存样例新版本</button>
      </section>
      <details class="parameter-detail">
        <summary>查看计算依据</summary>
        <dl class="review-list">
          <div><dt>计算公式</dt><dd>{{ active.area_mu }} 亩 × {{ active.quota_m3_per_mu }} m³/亩</dd></div>
          <div><dt>面积原值</dt><dd>{{ active.area_m2 }} m²</dd></div>
          <div><dt>定额出处</dt><dd>{{ active.quota_source }}</dd></div>
          <div><dt>遥感来源</dt><dd>{{ active.area_source }} · {{ active.oge_task_id }}</dd></div>
          <div v-if="version === 2"><dt>修正原因</dt><dd>{{ savedChange }}</dd></div>
        </dl>
      </details>
    </template>
  </section>
</template>
