<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'

import { api } from '@/services/api'
import { irrigationMethodName } from '@/lib/analysisData'
import type { IrrigationQuotaRecord, OgeAssessment, OgeAssessmentConfirmation, OgeCropContext, OgeLiveOperation, OgeStageCode } from '@/types/api'

const stages: Record<OgeStageCode, string> = {
  reviving: '返青期',
  tillering: '分蘖期',
  jointing_booting: '拔节孕穗期',
  heading_flowering: '抽穗开花期',
  filling_maturity: '灌浆成熟期',
}
const cropLabels = { rice: '耕地位于当季水稻范围内', mixed: '混种，水稻范围尚未划定', no_rice: '范围内无水稻' }
const current = ref<OgeAssessment | null>(null)
const history = ref<OgeAssessment[]>([])
const reviewing = ref(false)
const busy = ref(false)
const error = ref('')
const message = ref('')
const selectedRevision = ref<number | null>(null)
const liveEnabled = ref(false)
const liveOperation = ref<OgeLiveOperation | null>(null)
const liveSubmitting = ref(false)
const liveError = ref('')
const liveLabels = { queued: '排队中', running: 'OGE 处理中', succeeded: '已取回云端面积并更新成果', failed: '未取得本次结果' }
const liveInProgress = computed(() => liveOperation.value?.status === 'queued' || liveOperation.value?.status === 'running')
let liveTimer: ReturnType<typeof setTimeout> | undefined
let disposed = false

const displayed = computed(() =>
  history.value.find((item) => item.revision === selectedRevision.value) ?? current.value,
)
const seasonalOpen = ref(false)
const seasonalLoading = ref(false)
const seasonalError = ref('')
const seasonalRecords = ref<IrrigationQuotaRecord[]>([])
const alternativeQuotaId = ref('')
const alternativeQuota = computed(() => seasonalRecords.value.find((item) => item.id === alternativeQuotaId.value))
const alternativeDemand = computed(() => {
  const area = displayed.value?.candidate_area_mu
  const quota = alternativeQuota.value?.value_m3_per_mu
  return area == null || quota == null ? null : Math.round(area * quota * 100) / 100
})
const formatVolume = (value: number) => value.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

watch(() => displayed.value?.revision, () => {
  seasonalOpen.value = false
  alternativeQuotaId.value = ''
})

async function openSeasonalPreview() {
  seasonalOpen.value = true
  seasonalLoading.value = true
  seasonalError.value = ''
  try {
    const response = await api.irrigationQuotas({
      province_code: '42', zone_code: 'jianghan_plain', analysis_date: '2025-08-16',
      season: 'middle_rice', scope: 'seasonal',
    })
    seasonalRecords.value = response.records.filter((record) =>
      record.zone_code === 'jianghan_plain' && record.season === 'middle_rice' &&
      record.scope === 'seasonal' && record.assurance_pct === 50 &&
      ['flooding', 'shallow_storage'].includes(record.method),
    )
    if (!seasonalRecords.value.length) seasonalError.value = '定额库暂未返回适用的整季 P50 定额。'
  } catch {
    seasonalError.value = '暂时无法读取整季定额，可重试。'
  } finally {
    seasonalLoading.value = false
  }
}
const form = reactive({
  cropStatus: '' as '' | OgeCropContext['status'],
  cropEvidence: '',
  riceArea: '',
  riceEvidence: '',
  stageCode: '' as OgeStageCode | '',
  start: '',
  end: '',
  stageEvidence: '',
  quota: '',
  quotaBasis: '' as 'net' | 'gross' | '',
  quotaSource: '',
  actor: '',
  reason: '',
})

function showError(reason: unknown) {
  error.value = reason instanceof Error ? reason.message : '未能读取或保存江夏成果'
}

async function load() {
  busy.value = true
  error.value = ''
  try {
    current.value = await api.ogeAssessment()
    if (current.value) history.value = await api.ogeAssessmentVersions()
  } catch (reason) {
    showError(reason)
  } finally {
    busy.value = false
  }
}

async function syncLiveRun() {
  clearTimeout(liveTimer)
  try {
    const snapshot = await api.ogeLiveStatus()
    if (disposed) return
    liveEnabled.value = snapshot.enabled
    liveOperation.value = snapshot.latest
    liveError.value = ''
    if (snapshot.latest?.assessment_revision && snapshot.latest.assessment_revision > (current.value?.revision ?? 0)) {
      await load()
    }
  } catch (reason) {
    liveError.value = reason instanceof Error ? reason.message : '无法读取新任务状态'
  } finally {
    if (!disposed && liveInProgress.value) liveTimer = setTimeout(syncLiveRun, 4000)
  }
}

async function launchLiveRun() {
  if (liveInProgress.value || liveSubmitting.value) return
  liveSubmitting.value = true
  liveError.value = ''
  selectedRevision.value = null
  try {
    liveOperation.value = await api.launchOgeLiveRun(crypto.randomUUID())
    await syncLiveRun()
  } catch (reason) {
    liveError.value = reason instanceof Error ? reason.message : '没有提交 OGE 新任务'
  } finally {
    liveSubmitting.value = false
  }
}

function openReview() {
  const currentValue = current.value
  if (!currentValue) return
  selectedRevision.value = null
  const { rice_review: rice, crop_context: crop, stage_review: stage, quota_review: quota } = currentValue
  Object.assign(form, {
    cropStatus: crop?.status ?? '',
    cropEvidence: crop?.evidence ?? '',
    riceArea: rice === null ? '' : String(rice.area_m2),
    riceEvidence: rice?.evidence ?? '',
    stageCode: stage?.code ?? '',
    start: stage?.start_date ?? '',
    end: stage?.end_date ?? '',
    stageEvidence: stage?.evidence ?? '',
    quota: quota === null ? '' : String(quota.value_m3_per_mu),
    quotaBasis: quota?.basis ?? '',
    quotaSource: quota?.source ?? '',
    actor: currentValue.reviewed_by ?? '',
    reason: '',
  })
  reviewing.value = true
  error.value = ''
}

function downloadResult() {
  const data = displayed.value
  if (!data) return
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
  const link = document.createElement('a')
  const url = URL.createObjectURL(blob)
  link.href = url
  link.download = '江夏需水结果-v' + data.revision + '.json'
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function clearQuota() {
  form.quota = ''
  form.quotaBasis = ''
  form.quotaSource = ''
}

async function saveReview() {
  if (!current.value) return
  error.value = ''
  message.value = ''
  const riceEdited = form.riceArea !== '' || form.riceEvidence.trim() !== ''
  if (form.cropStatus && form.cropEvidence.trim().length < 3) {
    error.value = '请填写种植备注的依据，或取消备注。'
    return
  }
  const stageEdited = !!(form.stageCode || form.start || form.end || form.stageEvidence.trim())
  const quotaEdited = !!(form.quota || form.quotaBasis || form.quotaSource.trim())
  if (riceEdited && (form.riceArea === '' || form.riceEvidence.trim().length < 3)) {
    error.value = '请填写确认面积和依据；尚未核实可将两项留空。'
    return
  }
  if (stageEdited && (!form.stageCode || !form.start || !form.end || form.stageEvidence.trim().length < 3)) {
    error.value = '请填写所选阶段、起止日期及确认依据，或将阶段一组留空。'
    return
  }
  if (quotaEdited && (!form.stageCode || !form.quota || !form.quotaBasis || form.quotaSource.trim().length < 3)) {
    error.value = '请先确认生育阶段，再填写适用的定额、计量口径和来源。'
    return
  }
  const payload: OgeAssessmentConfirmation = {
    expected_revision: current.value.revision,
    reviewed_by: form.actor.trim(),
    reason: form.reason.trim(),
    rice_review: riceEdited ? { area_m2: Number(form.riceArea), evidence: form.riceEvidence } : null,
    crop_context: form.cropStatus ? { status: form.cropStatus, evidence: form.cropEvidence } : null,
    stage_review: stageEdited && form.stageCode ? {
      code: form.stageCode, start_date: form.start, end_date: form.end, evidence: form.stageEvidence,
    } : null,
    quota_review: quotaEdited && form.stageCode && form.quotaBasis ? {
      value_m3_per_mu: Number(form.quota), basis: form.quotaBasis,
      stage_code: form.stageCode, source: form.quotaSource,
    } : null,
  }
  busy.value = true
  try {
    const saved = await api.confirmOgeAssessment(payload)
    current.value = saved
    history.value = [saved, ...history.value.filter((item) => item.revision !== saved.revision)]
    reviewing.value = false
    message.value = `已保存第 ${saved.revision} 版。`
  } catch (reason) {
    showError(reason)
  } finally {
    busy.value = false
  }
}

onMounted(async () => {
  await load()
  if (!disposed) await syncLiveRun()
})
onBeforeUnmount(() => {
  disposed = true
  clearTimeout(liveTimer)
})
</script>

<template>
  <article class="oge-assessment">
    <header>
      <div>
        <span v-if="displayed" class="section-tag">OGE · {{ displayed.source.result_mode === 'live_service' ? '实时任务成果' : '已核验批处理成果' }}</span>
        <h3>江夏 1 公里样区 · 参考灌溉需水评估</h3>
        <p>2025 年 · 中稻用水测算</p>
      </div>
      <span v-if="displayed" class="reference-badge">
        第 {{ displayed.revision }} 版
      </span>
    </header>
    <p v-if="error" class="notice is-error" role="alert">{{ error }}
      <button v-if="!busy" type="button" class="minor" @click="load">刷新成果</button>
    </p>
    <p v-if="message" class="notice" role="status">{{ message }}</p>
    <div v-if="liveEnabled || liveOperation" class="actions">
      <button v-if="liveEnabled" class="primary" type="button" :disabled="liveSubmitting || liveInProgress || reviewing" @click="launchLiveRun">发起江夏 OGE 新任务</button>
      <button v-if="liveOperation" class="minor" type="button" @click="syncLiveRun">刷新任务状态</button>
    </div>
    <p v-if="liveError && !error" class="notice is-error" role="alert">{{ liveError }}</p>
    <div v-if="liveOperation" class="notice" role="status">
      <strong>{{ liveLabels[liveOperation.status] }}</strong>
      <p v-if="liveOperation.service_name">本次 OGE 服务：{{ liveOperation.service_name }}</p>
      <p v-if="liveOperation.process_id">OGE 任务号：{{ liveOperation.process_id }}</p>
      <p v-if="liveOperation.assessment_revision">本次成果：第 {{ liveOperation.assessment_revision }} 版</p>
      <p v-if="liveOperation.error_message">{{ liveOperation.error_message }}（{{ liveOperation.error_code }}）</p>
    </div>

    <template v-if="displayed">
      <div class="result-metrics">
        <article><span>遥感估算种植面积</span><strong>{{ displayed.source.candidate_area_m2.toLocaleString() }}</strong><small>m² · {{ displayed.candidate_area_mu.toLocaleString() }} 亩</small></article>
        <article v-if="displayed.candidate_scenario" class="is-primary"><span>中稻整季参考需水</span><strong>{{ displayed.candidate_scenario.reference_demand_m3.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 }) }}</strong><small>m³ · 净灌溉</small></article>
        <article v-if="displayed.reference_demand_m3 !== null"><span>阶段参考灌溉需水</span><strong>{{ displayed.reference_demand_m3.toLocaleString() }}</strong><small>{{ displayed.quota_review?.basis === 'gross' ? 'm³ · 毛灌溉' : 'm³ · 净灌溉' }}</small></article>
      </div>
      <details class="parameter-detail">
        <summary>参数与任务记录</summary>
        <dl class="review-detail">
          <dt>分析单元</dt><dd>{{ displayed.source.unit_id }}</dd>
          <dt>OGE 记录</dt><dd>{{ displayed.source.result_mode === 'verified_batch' ? displayed.source.batch_task_name : (displayed.source.process_id ?? displayed.source.operation_id) }}</dd>
          <dt>正类像元</dt><dd>{{ displayed.source.positive_pixels.toLocaleString() }} 个</dd>
          <template v-if="displayed.candidate_scenario">
            <dt>整季定额</dt>
            <dd>{{ displayed.candidate_scenario.quota_m3_per_mu }} m³/亩 · {{ displayed.candidate_scenario.quota_reference }} · {{ displayed.candidate_scenario.quota_scope }} ·
              <a :href="displayed.candidate_scenario.quota_source_url" target="_blank" rel="noopener noreferrer">{{ displayed.candidate_scenario.quota_standard }}</a>
            </dd>
          </template>
          <dt v-if="displayed.reviewed_by">复核记录</dt><dd v-if="displayed.reviewed_by">{{ displayed.reviewed_by }} · {{ displayed.reason }}</dd>
          <dt v-if="displayed.crop_context">种植备注</dt><dd v-if="displayed.crop_context">{{ cropLabels[displayed.crop_context.status] }} · {{ displayed.crop_context.evidence }}</dd>
          <dt v-if="displayed.rice_review">面积修正</dt><dd v-if="displayed.rice_review">{{ displayed.rice_review.area_m2.toLocaleString() }} m² · {{ displayed.rice_review.evidence }}</dd>
          <dt v-if="displayed.stage_review">生育阶段</dt><dd v-if="displayed.stage_review">{{ stages[displayed.stage_review.code] }}（{{ displayed.stage_review.start_date }} 至 {{ displayed.stage_review.end_date }}）· {{ displayed.stage_review.evidence }}</dd>
          <dt v-if="displayed.quota_review">阶段定额</dt><dd v-if="displayed.quota_review">{{ displayed.quota_review.value_m3_per_mu }} m³/亩 · {{ displayed.quota_review.source }}</dd>
        </dl>
      </details>
      <div class="actions">
        <button v-if="displayed.candidate_scenario" class="minor" type="button" :aria-expanded="seasonalOpen" :disabled="seasonalLoading" @click="seasonalOpen ? seasonalOpen = false : openSeasonalPreview()">调整整季定额试算</button>
        <button class="minor" type="button" :disabled="busy" @click="openReview">{{ displayed.reference_demand_m3 === null ? '配置阶段测算' : '调整阶段参数' }}</button>
        <button class="minor" type="button" @click="downloadResult">导出结果</button>
        <label>版本 <select v-model="selectedRevision" :disabled="reviewing"><option :value="null">当前版</option><option v-for="item in history" :key="item.revision" :value="item.revision">第 {{ item.revision }} 版</option></select></label>
      </div>
      <section v-if="seasonalOpen && displayed.candidate_scenario" class="notice" aria-label="整季定额试算">
        <p>使用当前第 {{ displayed.revision }} 版的遥感估算面积 {{ displayed.candidate_area_mu }} 亩。</p>
        <p v-if="seasonalLoading" role="status">正在读取整季定额…</p>
        <p v-else-if="seasonalError" role="alert">{{ seasonalError }} <button type="button" class="minor" @click="openSeasonalPreview">重试</button></p>
        <template v-else>
          <label>对比定额 <select v-model="alternativeQuotaId"><option value="">选择定额</option><option v-for="record in seasonalRecords" :key="record.id" :value="record.id">{{ irrigationMethodName(record.method) }} P50 · {{ record.value_m3_per_mu }} m³/亩</option></select></label>
          <p v-if="alternativeQuota">出处：<a :href="alternativeQuota.standard.source_url" target="_blank" rel="noopener noreferrer">{{ alternativeQuota.standard.reference }}</a> · {{ alternativeQuota.source_locator }}</p>
          <p v-if="alternativeDemand !== null" role="status">原结果 {{ formatVolume(displayed.candidate_scenario.reference_demand_m3) }} m³ → 试算 {{ formatVolume(alternativeDemand) }} m³</p>
        </template>
        <small>试算保留原成果。正式保存为新版本待任务复算接口接通。</small>
      </section>
    </template>

    <p v-else-if="busy" class="notice" role="status">正在读取成果…</p>
    <p v-else-if="!error" class="notice">暂无已登记的江夏成果。<RouterLink class="minor" to="/tasks">查看分析任务</RouterLink></p>

    <form v-if="reviewing" class="review-form" @submit.prevent="saveReview">
      <fieldset>
        <legend>1. 生育阶段</legend>
        <label>2025 年水稻生育阶段<select v-model="form.stageCode" @change="clearQuota"><option value="">选择阶段</option><option v-for="(name, code) in stages" :key="code" :value="code">{{ name }}</option></select></label>
        <label>起始日期<input v-model="form.start" type="date" min="2025-01-01" max="2025-12-31"></label>
        <label>结束日期<input v-model="form.end" type="date" min="2025-01-01" max="2025-12-31"></label>
        <label>确认依据<input v-model="form.stageEvidence" maxlength="500" placeholder="例如：当地作物历或田间调查"></label>
      </fieldset>
      <details>
        <summary>面积修正与种植备注（可选）</summary>
        <fieldset>
          <label>修正面积（m²）<input v-model="form.riceArea" type="number" min="0" :max="current?.source.candidate_area_m2" step="any"></label>
          <label>修正依据<input v-model="form.riceEvidence" maxlength="500" placeholder="清空两项恢复自动估算"></label>
        </fieldset>
        <fieldset>
          <label>种植备注<select v-model="form.cropStatus"><option value="">不设置</option><option v-for="(name, code) in cropLabels" :key="code" :value="code">{{ name }}</option></select></label>
          <label>备注依据<input v-model="form.cropEvidence" maxlength="500" :disabled="!form.cropStatus"></label>
        </fieldset>
      </details>
      <fieldset>
        <legend>2. 阶段灌溉定额</legend>
        <label>阶段定额（m³/亩）<input v-model="form.quota" type="number" min="0.000001" max="1000000" step="any" :disabled="!form.stageCode"></label>
        <label>计量口径<select v-model="form.quotaBasis" :disabled="!form.stageCode"><option value="">选择口径</option><option value="net">净灌溉</option><option value="gross">毛灌溉</option></select></label>
        <label>适用依据与来源<input v-model="form.quotaSource" maxlength="500" :disabled="!form.stageCode" placeholder="填写定额文件或资料名称"></label>
      </fieldset>
      <fieldset>
        <legend>保存复核记录</legend>
        <label>复核人<input v-model.trim="form.actor" required maxlength="100"></label>
        <label>修改原因<input v-model.trim="form.reason" required minlength="3" maxlength="500"></label>
      </fieldset>
      <div class="actions">
        <button class="primary" :disabled="busy">保存复核并更新结果</button>
        <button class="minor" type="button" :disabled="busy" @click="reviewing = false">取消</button>
      </div>
    </form>
  </article>
</template>

<style scoped>
.oge-assessment { margin: 18px 0 28px; padding: 22px; border: 1px solid var(--line); border-radius: 16px; background: #fff; }
header { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; }
h3 { margin: 8px 0; color: var(--green-950); font-size: 23px; }
p { margin: 7px 0; color: #53665b; font-size: 13px; line-height: 1.6; }
.notice { padding: 10px 12px; border-radius: 8px; background: #f0f6f1; color: var(--green-800); }
.is-error { background: #fff1ed; color: #942c26; }
.provenance { color: #53665b; font-size: 12px; overflow-wrap: anywhere; }
.actions { margin-top: 12px; display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
button { cursor: pointer; padding: 8px 13px; border-radius: 7px; border: 1px solid #9cb6a8; }
button:disabled { cursor: default; opacity: .58; }
.primary { color: #fff; background: var(--green-800); border-color: var(--green-800); }
.minor { color: var(--green-800); background: #fff; }
.parameter-detail { margin-top: 12px; color: var(--green-800); font-size: 13px; }
.parameter-detail summary { cursor: pointer; }
.review-detail { display: grid; grid-template-columns: auto 1fr; gap: 8px 13px; font-size: 13px; }
.review-detail dd { margin: 0; overflow-wrap: anywhere; }
.review-form { margin-top: 18px; padding-top: 12px; border-top: 1px solid var(--line); }
fieldset { min-width: 0; margin: 12px 0; padding: 10px 12px; border: 1px solid #dce8df; border-radius: 8px; display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 10px; }
legend, label { color: var(--green-950); font-size: 13px; }
label { display: grid; gap: 5px; }
.actions label { display: flex; align-items: center; gap: 8px; }
input, select { min-width: 0; padding: 8px; border: 1px solid #bbcdc2; background: #fff; border-radius: 6px; }
</style>
