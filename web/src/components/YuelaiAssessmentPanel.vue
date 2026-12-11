<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'

import BusinessResultMap from '@/components/BusinessResultMap.vue'
import { showNumber, yuelaiAreaId } from '@/lib/analysisData'
import { yuelaiReferenceArea } from '@/lib/yuelai'
import { api, ApiRequestError } from '@/services/api'
import { dateTime } from '@/services/taskLabels'
import type { OgeLiveOperation, YuelaiAssessment, YuelaiConfiguration } from '@/types/api'

const props = withDefaults(defineProps<{ resultView?: boolean; draftId?: string }>(), { resultView: false })
const emit = defineEmits<{
  updated: [assessment: YuelaiAssessment]
  operation: [operation: OgeLiveOperation | null]
}>()
const configuration = ref<YuelaiConfiguration | null>(null)
const current = ref<YuelaiAssessment | null>(null)
const history = ref<YuelaiAssessment[]>([])
const live = ref<OgeLiveOperation | null>(null)
const enabled = ref(false)
const loading = ref(true)
const submitting = ref(false)
const saving = ref(false)
const feedbackOpen = ref(false)
const mapOpen = ref(false)
const selectedRevision = ref<number | null>(null)
const error = ref('')
const liveError = ref('')
const message = ref('')
const form = reactive({ quotaId: '', actor: '灌区管理人员', reason: '调整灌溉定额，更新种植季参考需水' })
let timer: ReturnType<typeof setTimeout> | undefined
let disposed = false
let submissionKey = crypto.randomUUID()

const inProgress = computed(() => live.value?.status === 'queued' || live.value?.status === 'running')
const displayed = computed(() => history.value.find((item) => item.revision === selectedRevision.value) ?? current.value)
const viewingHistory = computed(() => displayed.value && displayed.value.revision !== current.value?.revision)
const mapBoundary = computed(() => {
  const value = displayed.value ?? configuration.value
  return value ? yuelaiReferenceArea(value) : undefined
})
const quotaOptions = computed(() => current.value?.quota_options ?? configuration.value?.quota_options ?? [])
const activeQuota = computed(() => displayed.value?.quota ?? configuration.value?.default_quota)
const liveLabel = computed(() => live.value?.sync_state === 'waiting_credentials' ? '服务正在恢复'
  : live.value?.sync_state === 'reconnecting' ? '正在重新连接'
  : live.value?.status === 'running' && (live.value.recovery_count ?? 0) > 0 ? '已恢复，继续查询'
  : live.value ? ({
  queued: '排队中', running: 'OGE 正在分析', succeeded: '面积与需水已更新', failed: '本次分析未完成',
}[live.value.status]) : '')

async function loadAssessment() {
  const [snapshot, versions] = await Promise.all([api.yuelaiAssessment(props.draftId), api.yuelaiAssessmentVersions(props.draftId)])
  if (disposed) return
  current.value = snapshot
  history.value = versions.sort((left, right) => right.revision - left.revision)
  if (snapshot) {
    form.quotaId = snapshot.quota.record_id
    emit('updated', snapshot)
  }
}

async function syncLive() {
  clearTimeout(timer)
  try {
    const status = await api.yuelaiLiveStatus(props.draftId)
    if (disposed) return
    enabled.value = status.enabled
    live.value = status.latest
    liveError.value = ''
    emit('operation', status.latest)
    if (status.latest?.assessment_revision && status.latest.assessment_revision > (current.value?.revision ?? 0)) {
      await loadAssessment()
      message.value = `已保存第 ${status.latest.assessment_revision} 版成果。`
    }
  } catch (reason) {
    if (!disposed) liveError.value = reason instanceof Error ? reason.message : '任务状态读取失败'
  } finally {
    if (!disposed && (inProgress.value || liveError.value)) timer = setTimeout(syncLive, 4000)
  }
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const [config] = await Promise.all([api.yuelaiConfiguration(props.draftId), loadAssessment()])
    if (disposed) return
    configuration.value = config
    if (!form.quotaId) form.quotaId = config.default_quota.record_id
    await syncLive()
  } catch (reason) {
    if (!disposed) error.value = reason instanceof Error ? reason.message : '悦来分析配置读取失败'
    if (!disposed && !(reason instanceof ApiRequestError && [400, 404, 409, 422].includes(reason.status))) {
      clearTimeout(timer)
      timer = setTimeout(load, 4000)
    }
  } finally {
    if (!disposed) loading.value = false
  }
}

async function launch() {
  if (submitting.value || inProgress.value || !enabled.value || !configuration.value) return
  submitting.value = true
  liveError.value = ''
  message.value = ''
  selectedRevision.value = null
  try {
    live.value = await api.launchYuelaiLiveRun(submissionKey, configuration.value.task ? { draft_id: configuration.value.task.draft_id, expected_revision: configuration.value.task.revision } : undefined)
    submissionKey = crypto.randomUUID()
    emit('operation', live.value)
    await syncLive()
  } catch (reason) {
    liveError.value = reason instanceof Error ? reason.message : '悦来任务提交失败'
  } finally {
    submitting.value = false
  }
}

function openFeedback() {
  if (!current.value) return
  selectedRevision.value = null
  form.quotaId = current.value.quota.record_id
  feedbackOpen.value = true
  message.value = ''
}

async function saveFeedback() {
  if (!current.value || saving.value || inProgress.value) return
  saving.value = true
  error.value = ''
  try {
    const response = await api.updateYuelaiAssessment({
      expected_revision: current.value.revision,
      quota_record_id: form.quotaId,
      reviewed_by: form.actor.trim(),
      reason: form.reason.trim(),
    }, props.draftId)
    selectedRevision.value = null
    feedbackOpen.value = false
    // Keep the UI usable while the previous backend is running during rollout.
    if ('revision' in response) {
      current.value = response
      history.value = [response, ...history.value.filter((item) => item.revision !== response.revision)]
      message.value = `已保存第 ${response.revision} 版成果。`
      emit('updated', response)
      return
    }
    live.value = response
    message.value = '反馈已提交，OGE 正在更新需水与关注等级。'
    emit('operation', live.value)
    await syncLive()
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '反馈保存失败'
  } finally {
    saving.value = false
  }
}

function download() {
  if (!displayed.value) return
  const url = URL.createObjectURL(new Blob([JSON.stringify(displayed.value, null, 2)], { type: 'application/json' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `悦来灌区需水结果-v${displayed.value.revision}.json`
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

onMounted(load)
onBeforeUnmount(() => { disposed = true; clearTimeout(timer) })
</script>

<template>
  <article class="yuelai-assessment" aria-label="悦来灌区云端分析">
    <header class="yuelai-heading">
      <div><h2>{{ configuration?.task?.name ?? current?.task?.name ?? "悦来灌区 · 2025 年单季稻" }}</h2><p>江苏省南通市海门区 · 种植季参考需水评估</p></div>
      <div class="yuelai-actions">
        <button v-if="!resultView && mapBoundary" type="button" class="save-local" :aria-expanded="mapOpen" @click="mapOpen = !mapOpen">{{ mapOpen ? '收起范围' : '查看分析范围' }}</button>
        <button type="button" class="save-draft" :disabled="loading || !enabled || submitting || inProgress" @click="launch">{{ submitting ? '正在提交…' : inProgress ? '分析运行中…' : props.draftId ? '运行本任务' : '运行悦来分析' }}</button>
      </div>
    </header>
    <p v-if="loading" class="screen-notice" role="status">正在读取悦来任务…</p>
    <p v-if="error" class="screen-notice" role="alert">{{ error }} <button v-if="!configuration" type="button" class="text-action" @click="load">重新读取</button></p>
    <template v-if="configuration || current">
      <div class="yuelai-context">
        <span>影像日期 {{ configuration?.analysis_date ?? '2025-08-25' }}</span>
        <span>适用分区：通南沿江平原区</span>
        <span v-if="activeQuota">适用定额 {{ showNumber(activeQuota.value_m3_per_mu) }} m³/亩 · 整季</span>
      </div>
      <div v-if="live" class="yuelai-running" role="status">
        <span class="status-pill" :data-status="live.status">{{ liveLabel }}</span>
        <span v-if="live.process_id">OGE 任务：<code>{{ live.process_id }}</code></span>
        <span v-else-if="inProgress">正在提交云端计算</span>
        <p v-if="live.status === 'failed' && live.error_message" class="submit-error">{{ live.error_message }}</p>
        <span v-else-if="live.status_message">{{ live.status_message }}</span>
        <small v-if="live.last_checked_at">最近检查 {{ dateTime(live.last_checked_at) }}</small>
      </div>
      <p v-if="liveError" class="screen-notice" role="alert">{{ liveError }} <button type="button" class="text-action" @click="syncLive">刷新任务状态</button></p>
      <p v-if="!displayed && !inProgress" class="yuelai-empty">运行分析后，系统将自动获取悦来种植面积、匹配定额并生成需水成果。</p>
      <template v-if="displayed">
        <div class="yuelai-metrics">
          <div><span>遥感估算种植面积</span><strong>{{ showNumber(displayed.candidate_area_mu) }}<small>亩</small></strong><p>{{ showNumber(displayed.source.candidate_area_m2 / 1_000_000) }} km²</p></div>
          <div><span>种植季灌溉定额</span><strong>{{ showNumber(displayed.quota.value_m3_per_mu) }}<small>m³/亩</small></strong><p>{{ displayed.quota.label }}</p></div>
          <div><span>种植季参考需水量</span><strong>{{ showNumber(displayed.reference_demand_m3 / 10_000) }}<small>万 m³</small></strong><p>{{ showNumber(displayed.reference_demand_m3) }} m³</p></div>
        </div>
        <div class="yuelai-result-actions">
          <span>第 {{ displayed.revision }} 版 · {{ dateTime(displayed.updated_at) }}<template v-if="displayed.attention_level"> · 需水关注：{{ { high: '高', medium: '中', low: '低' }[displayed.attention_level] }}</template></span>
          <div class="yuelai-actions">
            <label>成果版本 <select v-model="selectedRevision" aria-label="悦来成果版本"><option :value="null">当前版本</option><option v-for="item in history" :key="item.revision" :value="item.revision">第 {{ item.revision }} 版 · {{ showNumber(item.quota.value_m3_per_mu) }} m³/亩</option></select></label>
            <button type="button" class="save-local" @click="download">导出结果</button>
            <button type="button" class="save-local" :disabled="inProgress || !!viewingHistory" @click="openFeedback">调整定额与反馈</button>
            <RouterLink v-if="!resultView" class="save-local" :to="{ path: '/results', query: { task: yuelaiAreaId, draft: props.draftId } }">查看成果地图</RouterLink>
          </div>
        </div>
        <details class="yuelai-source"><summary>计算依据与来源</summary><dl>
          <div v-if="displayed.task"><dt>来源任务</dt><dd>{{ displayed.task.name }} · 第 {{ displayed.task.revision }} 版 · {{ displayed.task.draft_id }}</dd></div>
          <div><dt>后台操作</dt><dd>{{ displayed.source.operation_id }}</dd></div>
          <div><dt>计算方式</dt><dd>遥感估算种植面积（亩）× 种植季灌溉定额（m³/亩）</dd></div>
          <div><dt>定额标准</dt><dd>{{ displayed.quota.standard }} · <a :href="displayed.quota.source" target="_blank" rel="noopener noreferrer">查看来源</a></dd></div>
          <div><dt>影像</dt><dd>{{ displayed.source.coverage_id }}</dd></div>
          <div><dt>分析方法</dt><dd>OGE 原生 NDVI 特征与阈值提取，10 米网格面积统计</dd></div>
          <div><dt>像元计数</dt><dd>正类 {{ showNumber(displayed.source.positive_pixels) }} · 有效观测 {{ showNumber(displayed.source.observed_pixels) }}</dd></div>
          <div><dt>服务与任务</dt><dd>{{ displayed.source.service_name }} · {{ displayed.source.process_id }}</dd></div>
          <div v-if="displayed.calculation"><dt>需水分级任务</dt><dd>{{ displayed.calculation.service_name }} · {{ displayed.calculation.process_id }}</dd></div>
          <div v-if="displayed.attention_level"><dt>需水关注等级</dt><dd>{{ { high: '高', medium: '中', low: '低' }[displayed.attention_level] }} · 本次需水占比 {{ showNumber((displayed.demand_share ?? 0) * 100) }}%</dd></div>
          <div><dt>更新说明</dt><dd>{{ displayed.reason }}</dd></div>
        </dl></details>
      </template>
      <section v-if="feedbackOpen && current" class="yuelai-feedback" aria-label="悦来结果反馈">
        <header class="inline-heading"><h3>调整定额与反馈</h3><button type="button" class="text-action" @click="feedbackOpen = false">关闭</button></header>
        <form @submit.prevent="saveFeedback">
          <label class="field-row"><span>适用种植季定额</span><select v-model="form.quotaId" required><option v-for="quota in quotaOptions" :key="quota.record_id" :value="quota.record_id">{{ quota.label }} · {{ showNumber(quota.value_m3_per_mu) }} m³/亩</option></select></label>
          <label class="field-row"><span>处理人员</span><input v-model="form.actor" required maxlength="100" /></label>
          <label class="field-row"><span>更新说明</span><input v-model="form.reason" required minlength="3" maxlength="500" /></label>
          <button type="submit" class="save-draft" :disabled="saving || inProgress">{{ saving ? '正在保存…' : '重新计算并保存版本' }}</button>
        </form>
      </section>
      <p v-if="message" class="yuelai-message" role="status">{{ message }}</p>
      <BusinessResultMap v-if="!props.resultView && mapOpen && mapBoundary" :unit="mapBoundary" />
    </template>
  </article>
</template>

<style scoped>
.yuelai-assessment { margin: 0 0 22px; padding: 22px; border: 1px solid var(--line); border-radius: 12px; background: #f4f6ed; }
.yuelai-heading, .yuelai-result-actions { display: flex; align-items: center; justify-content: space-between; gap: 14px; flex-wrap: wrap; }
.yuelai-heading h2 { margin: 0; font-size: 19px; }
.yuelai-heading p, .yuelai-context, .yuelai-result-actions > span { color: var(--muted); font-size: 13px; }
.yuelai-heading p { margin: 7px 0 0; }
.yuelai-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 9px; }
.yuelai-context { display: flex; flex-wrap: wrap; gap: 8px 22px; padding: 15px 0; }
.yuelai-running { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; padding-bottom: 12px; font-size: 13px; }
.yuelai-running code { word-break: break-all; }
.yuelai-empty { margin: 5px 0; color: var(--muted); }
.yuelai-metrics { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; border-top: 1px solid var(--line); padding: 20px 0; }
.yuelai-metrics span { display: block; color: var(--muted); font-size: 13px; }
.yuelai-metrics strong { display: block; margin: 8px 0; font-size: clamp(21px, 2.3vw, 30px); color: #224e40; }
.yuelai-metrics strong small { margin-left: 6px; font-size: 13px; font-weight: 400; }
.yuelai-metrics p { margin: 0; font-size: 12px; color: var(--muted); }
.yuelai-result-actions { border-top: 1px solid var(--line); padding-top: 13px; }
.yuelai-result-actions label { display: flex; align-items: center; gap: 6px; font-size: 13px; }
.yuelai-result-actions select { max-width: 250px; }
.yuelai-source { margin-top: 17px; font-size: 13px; }
.yuelai-source summary { cursor: pointer; color: #315b44; }
.yuelai-source dl { margin-bottom: 0; }
.yuelai-source dl > div { display: grid; grid-template-columns: 100px 1fr; gap: 8px; margin-top: 8px; }
.yuelai-source dt { color: var(--muted); }.yuelai-source dd { margin: 0; overflow-wrap: anywhere; }
.yuelai-feedback { padding: 16px; margin-top: 16px; background: #fff; border-radius: 8px; }
.yuelai-feedback form { display: grid; gap: 13px; }.yuelai-feedback .save-draft { justify-self: start; }
.yuelai-message { color: #27644b; font-size: 13px; }
.business-result-map { width: 100%; height: clamp(300px, 45vh, 420px); min-height: 0; margin-top: 17px; overflow: hidden; border: 1px solid var(--line); border-radius: 8px; background: #dce7dd; }
@media (max-width: 680px) { .yuelai-assessment { padding: 16px; }.yuelai-metrics { grid-template-columns: 1fr; gap: 18px; }.yuelai-source dl > div { grid-template-columns: 1fr; gap: 3px; }.yuelai-result-actions label { flex-wrap: wrap; } }
</style>
