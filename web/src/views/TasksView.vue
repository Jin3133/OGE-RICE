<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'

import ReferenceAreaMap from '@/components/ReferenceAreaMap.vue'
import { irrigationMethodName, quotaProvinces, riceSeasons, sampleAreaId, showNumber } from '@/lib/analysisData'
import { api } from '@/services/api'
import { useTaskDraftStore, type TaskConfiguration } from '@/stores/taskDraft'
import type { AnalysisTaskDraftCreate, AnalysisTaskDraftResponse, IrrigationQuotaRecord, OgeAssessment, ReferenceAreaFeatureCollection } from '@/types/api'
import type { AnalysisAreaSelection } from '@/types/map'

const taskDraft = useTaskDraftStore()
const form = reactive<TaskConfiguration>({ ...taskDraft.configuration })
const collection = ref<ReferenceAreaFeatureCollection | null>(null)
const activeAreaId = ref(taskDraft.area?.source_area_id ?? sampleAreaId)
const result = ref<OgeAssessment | null>(null)
const archive = ref<AnalysisTaskDraftResponse[]>([])
const quotaRows = ref<IrrigationQuotaRecord[]>([])
const loadError = ref('')
const quotaError = ref('')
const submitError = ref('')
const message = ref('')
const loadingQuota = ref(false)
const submitting = ref(false)
const manual = ref(!form.quotaRecordId && form.quotaM3PerMu != null)
const changeReason = ref('')
const hooked = ref(false)
let request: AbortController | undefined
const stages = [
  ['reviving', '返青期'], ['tillering', '分蘖期'], ['jointing_booting', '拔节孕穗期'],
  ['heading_flowering', '抽穗开花期'], ['filling_maturity', '灌浆成熟期'],
] as const

const publishedArea = computed(() => collection.value?.features.find((f) =>
  f.properties.area_id === taskDraft.area?.source_area_id,
))
const isSample = computed(() => publishedArea.value?.properties.area_id === sampleAreaId)
const knownArea = computed(() => isSample.value && form.analysisYear === 2025 ? result.value?.source.candidate_area_m2 : undefined)
const zones = computed(() => [...new Map(quotaRows.value.map((q) => [q.zone_code, q.zone_name]))])
const quotas = computed(() => quotaRows.value.filter((q) =>
  (!form.quotaZone || q.zone_code === form.quotaZone)
  && (q.season === form.season || (q.season === 'unspecified' && form.season === 'single_season_rice'))
  && (!q.standard.effective_to || form.periodEnd <= q.standard.effective_to),
))
const selectedQuota = computed(() => quotas.value.find((q) => q.id === form.quotaRecordId))
const value = computed(() => manual.value ? form.quotaM3PerMu : selectedQuota.value?.value_m3_per_mu ?? null)
const demand = computed(() => knownArea.value == null || value.value == null ? null : knownArea.value * .0015 * value.value)
const validPeriod = computed(() => Boolean(form.periodStart && form.periodEnd && form.periodStart <= form.periodEnd
  && Number(form.periodStart.slice(0, 4)) === form.analysisYear))
const canSave = computed(() => taskDraft.area && form.name.trim().length >= 2 && validPeriod.value)
const canRegister = computed(() => canSave.value && value.value != null && value.value > 0
  && (manual.value ? form.quotaSource.trim().length >= 2 : !!selectedQuota.value)
  && (!taskDraft.base || changeReason.value.trim().length >= 2))

function quotaText(q: IrrigationQuotaRecord) {
  return showNumber(q.value_m3_per_mu) + ' m³/亩 · ' + irrigationMethodName(q.method) + ' · P' + q.assurance_pct
    + (form.quotaZone ? '' : ' · ' + q.zone_name)
}

function updateArea(area: AnalysisAreaSelection | null) {
  taskDraft.setArea(area, true)
  const feature = collection.value?.features.find((f) => f.properties.area_id === area?.source_area_id)
  if (feature) {
    activeAreaId.value = feature.properties.area_id
    form.quotaProvince = feature.properties.administrative_code?.slice(0, 2) ?? ''
    form.quotaZone = feature.properties.quota_zone_code ?? ''
    if (feature.properties.area_id === sampleAreaId && !form.name) form.name = '江夏样区 · 中稻用水'
  } else if (area) {
    form.quotaZone = ''
  }
}

function chooseArea(id: string) {
  const feature = collection.value?.features.find((f) => f.properties.area_id === id)
  if (!feature) return
  updateArea({
    method: 'reference_area',
    source_area_id: feature.properties.area_id,
    geometry: feature.geometry,
    area_square_metres: feature.properties.area_square_metres,
  })
}

async function loadQuotas() {
  request?.abort()
  const next = new AbortController()
  request = next
  quotaRows.value = []
  quotaError.value = ''
  if (!form.quotaProvince || !form.periodStart) { loadingQuota.value = false; return }
  loadingQuota.value = true
  try {
    const query: Record<string, string> = {
      province_code: form.quotaProvince, analysis_date: form.periodStart, scope: form.quotaScope,
    }
    if (form.quotaScope === 'stage') query.stage_code = form.growthStage
    const data = await api.irrigationQuotas(query, next.signal)
    if (!next.signal.aborted) quotaRows.value = data.records
  } catch {
    if (!next.signal.aborted) quotaError.value = '定额库读取失败'
  } finally {
    if (!next.signal.aborted) loadingQuota.value = false
  }
}

function resetQuota() {
  form.quotaRecordId = ''
  form.quotaM3PerMu = null
  form.quotaSource = ''
}
watch([() => form.quotaProvince, () => form.periodStart, () => form.quotaScope, () => form.growthStage], () => {
  if (hooked.value) void loadQuotas()
})
watch(form, () => { if (hooked.value) taskDraft.invalidateRegistration() }, { deep: true })

function saveLocal() {
  if (!canSave.value) return
  taskDraft.saveConfiguration({ ...form })
  message.value = '草稿已保存到本机'
}

async function restore(draft: AnalysisTaskDraftResponse) {
  hooked.value = false
  taskDraft.restoreFromBackend(draft)
  Object.assign(form, taskDraft.configuration)
  const option = collection.value?.features.find((f) => f.properties.area_id === draft.area.source_area_id)
  if (option) {
    activeAreaId.value = option.properties.area_id
    form.quotaProvince = option.properties.administrative_code?.slice(0, 2) ?? ''
    form.quotaZone = option.properties.quota_zone_code ?? ''
  }
  manual.value = !form.quotaRecordId
  changeReason.value = ''
  await loadQuotas()
  hooked.value = true
  message.value = '已打开第 ' + draft.revision + ' 版任务'
}

async function register() {
  if (!canRegister.value || !taskDraft.area || value.value == null) return
  submitting.value = true
  submitError.value = ''
  try {
    const quota = selectedQuota.value
    const stage = form.quotaScope === 'seasonal' ? 'full_season' : form.growthStage
    const payload: AnalysisTaskDraftCreate = {
      name: form.name,
      result_mode: 'illustrative',
      crop_code: 'rice',
      analysis_year: form.analysisYear,
      season: form.season,
      growth_stage_code: stage,
      growth_stage_name: stage === 'full_season' ? '整季' : stages.find(([code]) => code === stage)?.[1] ?? stage,
      analysis_start: form.periodStart,
      analysis_end: form.periodEnd,
      quota_value_m3_per_mu: value.value,
      quota_source: manual.value ? form.quotaSource : quota!.standard.reference + ' · ' + quota!.source_locator,
      quota_scope: form.quotaScope,
      quota_record_id: manual.value ? null : quota!.id,
      area: { method: taskDraft.area.method, source_area_id: taskDraft.area.source_area_id, geometry: taskDraft.area.geometry },
      created_by: 'local.operator',
    }
    taskDraft.saveConfiguration({ ...form })
    const saved = taskDraft.base
      ? await api.createTaskDraftRevision(taskDraft.base.draftId, {
        ...payload, expected_revision: taskDraft.base.revision, change_reason: changeReason.value.trim(),
      }, taskDraft.submissionKey)
      : await api.createTaskDraft(payload, taskDraft.submissionKey)
    taskDraft.markRegistered(saved.draft_id, saved.revision)
    archive.value = (await api.taskDrafts()).items
    changeReason.value = ''
    message.value = '任务已保存 · 第 ' + saved.revision + ' 版'
  } catch (error) {
    submitError.value = error instanceof Error ? error.message : '任务保存失败'
  } finally {
    submitting.value = false
  }
}

onMounted(async () => {
  const [areas, drafts, assessment] = await Promise.allSettled([api.referenceAreas(), api.taskDrafts(), api.ogeAssessment()])
  if (areas.status === 'fulfilled') {
    collection.value = areas.value
    if (!taskDraft.area) chooseArea(sampleAreaId)
  } else loadError.value = '分析范围加载失败；可以先在地图上框选。'
  if (drafts.status === 'fulfilled') archive.value = drafts.value.items
  if (assessment.status === 'fulfilled') result.value = assessment.value
  hooked.value = true
  await loadQuotas()
  if (!form.quotaRecordId && !manual.value && isSample.value) {
    form.quotaRecordId = quotas.value.find((q) => q.assurance_pct === 50 && q.method === 'flooding')?.id ?? ''
  }
})
</script>

<template>
  <section class="task-page">
    <div class="task-heading">
      <div><span class="section-tag">种植面积与参考需水</span><h2>分析任务</h2><p>选定范围和种植季，从资源库选用定额。</p></div>
      <RouterLink class="secondary-action" to="/results">查看成果</RouterLink>
    </div>
    <div class="task-workbench">
      <div class="task-map-panel">
        <ReferenceAreaMap :collection="collection" :initial-selection="taskDraft.area" :preferred-area-id="activeAreaId" @selection="updateArea" />
        <p v-if="loadError" class="map-caption">{{ loadError }}</p>
      </div>
      <form class="task-form" @submit.prevent="register">
        <div class="form-section-title"><strong>分析范围</strong></div>
        <label class="field-row"><span>已登记范围</span><select :value="publishedArea?.properties.area_id ?? ''" @change="chooseArea(($event.target as HTMLSelectElement).value)"><option value="" disabled>在地图上选择范围</option><option v-for="f in collection?.features" :key="f.id" :value="f.properties.area_id">{{ f.properties.name }}</option></select></label>
        <label class="field-row"><span>任务名称</span><input v-model.trim="form.name" maxlength="80" placeholder="输入任务名称" /></label>
        <div class="form-grid">
          <label><span>分析年度</span><input v-model.number="form.analysisYear" type="number" min="2020" max="2100" /></label>
          <label><span>稻季</span><select v-model="form.season" @change="resetQuota"><option v-for="[code, name] in riceSeasons" :key="code" :value="code">{{ name }}</option></select></label>
          <label><span>开始日期</span><input v-model="form.periodStart" type="date" /></label>
          <label><span>结束日期</span><input v-model="form.periodEnd" type="date" /></label>
        </div>
        <div class="form-section-title"><strong>灌溉定额</strong></div>
        <div class="form-grid">
          <label><span>定额省份</span><select v-model="form.quotaProvince" :disabled="!!publishedArea?.properties.administrative_code" @change="form.quotaZone = ''; resetQuota()"><option value="">选择省份</option><option v-for="[code, name] in quotaProvinces" :key="code" :value="code">{{ name }}</option></select></label>
          <label><span>测算时段</span><select v-model="form.quotaScope" @change="resetQuota"><option value="seasonal">整季</option><option value="stage">生育阶段</option></select></label>
        </div>
        <label v-if="form.quotaScope === 'stage'" class="field-row"><span>生育阶段</span><select v-model="form.growthStage" @change="resetQuota"><option v-for="[code, name] in stages" :key="code" :value="code">{{ name }}</option></select></label>
        <label v-if="publishedArea?.properties.quota_zone_name" class="field-row"><span>灌溉分区</span><output>{{ publishedArea.properties.quota_zone_name }}</output></label>
        <label v-else-if="zones.length && !manual" class="field-row"><span>灌溉分区</span><select v-model="form.quotaZone" @change="resetQuota"><option value="">全部分区</option><option v-for="[code, name] in zones" :key="code" :value="code">{{ name }}</option></select></label>
        <template v-if="!manual">
          <label class="field-row"><span>定额记录</span><select v-model="form.quotaRecordId" :disabled="loadingQuota || !quotas.length"><option value="">{{ loadingQuota ? '正在读取定额库…' : quotas.length ? '选择定额' : '没有匹配的定额' }}</option><option v-for="q in quotas" :key="q.id" :value="q.id">{{ quotaText(q) }}</option></select></label>
          <p v-if="selectedQuota" class="provenance">来源：<a :href="selectedQuota.standard.source_url" target="_blank" rel="noopener noreferrer">{{ selectedQuota.standard.reference }}</a></p>
          <p v-else-if="quotaError" class="submit-error">{{ quotaError }} <button type="button" @click="loadQuotas">重试</button></p>
          <button v-else-if="!quotas.length && !loadingQuota && form.quotaScope === 'stage'" type="button" class="link-button" @click="form.quotaScope = 'seasonal'; resetQuota()">改用整季定额</button>
        </template>
        <template v-else>
          <label class="field-row"><span>定额（m³/亩）</span><input v-model.number="form.quotaM3PerMu" type="number" min="0.01" step="0.01" /></label>
          <label class="field-row"><span>来源</span><input v-model.trim="form.quotaSource" /></label>
        </template>
        <button type="button" class="link-button" @click="manual = !manual">{{ manual ? '返回定额库' : '自定义定额' }}</button>
        <div class="task-calculation">
          <div><span>遥感种植面积</span><strong>{{ knownArea == null ? '待分析' : showNumber(knownArea * .0015) + ' 亩' }}</strong></div>
          <div><span>{{ form.quotaScope === 'stage' ? '阶段参考需水' : '整季参考需水' }}</span><strong>{{ demand == null ? '—' : showNumber(demand) + ' m³' }}</strong></div>
          <p v-if="knownArea != null">取自江夏样区 2025 年成果</p>
        </div>
        <label v-if="taskDraft.base && !taskDraft.registered" class="field-row"><span>版本变更说明</span><input v-model.trim="changeReason" maxlength="500" /></label>
        <div class="task-actions">
          <button class="save-local" type="button" :disabled="!canSave" @click="saveLocal">保存本机草稿</button>
          <button class="save-draft" type="submit" :disabled="!canRegister || submitting || !!taskDraft.registered">{{ submitting ? '保存中…' : taskDraft.registered ? '已保存' : '保存任务' }}</button>
        </div>
        <p v-if="message" class="saved-message">{{ message }}</p>
        <p v-if="submitError" class="submit-error">{{ submitError }}</p>
      </form>
    </div>
    <section class="draft-history">
      <div class="history-heading"><strong>已保存任务</strong><em>{{ archive.length }} 条记录</em></div>
      <div v-if="archive.length" class="history-list">
        <article v-for="draft in archive" :key="draft.draft_id">
          <div><strong>{{ draft.name }}</strong><span>{{ draft.growth_stage_name }} · {{ showNumber(draft.quota_value_m3_per_mu) }} m³/亩</span></div>
          <button type="button" @click="restore(draft)">打开任务</button>
        </article>
      </div>
      <p v-else class="history-empty">保存任务后会显示在这里。</p>
    </section>
  </section>
</template>
