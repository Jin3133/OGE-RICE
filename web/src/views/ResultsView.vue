<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import BusinessResultMap from '@/components/BusinessResultMap.vue'
import SpatialWorkspace from '@/components/SpatialWorkspace.vue'
import OgeAssessmentPanel from '@/components/OgeAssessmentPanel.vue'
import YuelaiAssessmentPanel from '@/components/YuelaiAssessmentPanel.vue'
import ResultFeedback from '@/components/ResultFeedback.vue'
import { sampleAreaId, yuelaiAreaId } from '@/lib/analysisData'
import { yuelaiReferenceArea } from '@/lib/yuelai'
import { ApiRequestError, api } from '@/services/api'
import { stageLabel } from '@/services/taskLabels'
import type { BusinessResultResponse, ManagementUnitFeature, ReferenceAreaFeature, YuelaiAssessment } from '@/types/api'

const route = useRoute()
const router = useRouter()
const results = ref<BusinessResultResponse[]>([])
const units = ref<ManagementUnitFeature[]>([])
const ogeArea = ref<ReferenceAreaFeature>()
const ogeAvailable = ref(false)
const yuelaiArea = ref<ReferenceAreaFeature>()
const yuelaiAssessment = ref<YuelaiAssessment | null>(null)
const requestedDraft = computed(() => typeof route.query.draft === 'string' ? route.query.draft : undefined)
const selectedTask = ref('')
const selectedId = ref<string | null>(null)
const loading = ref(true)
const error = ref('')
const boundaryError = ref('')
const satellite = ref(true)
const boundaries = ref(true)
const feedbackOpen = ref(false)
const versionsOpen = ref(false)
const versions = ref<BusinessResultResponse[]>([])
const versionMessage = ref('')
const compareVersion = ref<number | null>(null)
const linkedVersion = ref<BusinessResultResponse | null>(null)
const linkedError = ref('')
const linkedLoading = ref(false)
let linkRequest = 0
let versionRequest = 0

const result = computed(() => linkedVersion.value ?? results.value.find((item) => item.task_id === selectedTask.value))
const showingOge = computed(() => selectedTask.value === sampleAreaId)
const showingYuelai = computed(() => selectedTask.value === yuelaiAreaId)
const selectedOgeArea = computed(() => showingYuelai.value ? yuelaiArea.value : showingOge.value ? ogeArea.value : undefined)
const resultUnits = computed(() => units.value.filter((unit) => result.value?.units.some((item) => item.unit_id === unit.properties.unit_id)))
const selected = computed(() => result.value?.units.find((item) => item.unit_id === selectedId.value))
const selectedUnit = computed(() => resultUnits.value.find((unit) => unit.properties.unit_id === selectedId.value))
const parent = computed(() => units.value.find((unit) => unit.properties.unit_id === selectedUnit.value?.properties.parent_unit_id))
const quotas = computed(() => [...new Set(result.value?.units.map((unit) => unit.irrigation_quota_m3_per_mu))])
const comparison = computed(() => versions.value.find((item) => item.result_version === compareVersion.value))
const seasonalDemand = computed(() => result.value?.parameter_basis?.seasonal_reference_demand_m3)
const numberLabel = (value?: number | null, unit = '') => value == null ? '—' : value.toLocaleString('zh-CN', { maximumFractionDigits: 2 }) + unit
const areaTitle = computed(() => result.value?.model_target === 'rice_field_candidate' ? '水稻候选区' : '耕地候选区')
const attentionLabel = (value: string) => ({ high: '高', medium: '中', low: '低', pending: '分析中' })[value] ?? value

async function selectTask() {
  const request = ++linkRequest
  linkedVersion.value = null
  linkedError.value = ''
  linkedLoading.value = false
  const requested = typeof route.query.task === 'string' ? route.query.task : ''
  if (requested) {
    selectedTask.value = requested
    if (requested === sampleAreaId || requested === yuelaiAreaId) return
    const latest = results.value.find((item) => item.task_id === requested)
    const version = route.query.version
    if (version == null && latest) return
    const revision = version == null ? null : Number(version)
    if (version != null && (typeof version !== 'string' || !/^[1-9]\d*$/.test(version) || !Number.isSafeInteger(revision))) {
      linkedError.value = '成果版本无效。'
      return
    }
    if (latest && latest.result_version === revision) return
    linkedLoading.value = true
    try {
      const response = await api.businessResultVersions(requested)
      if (request !== linkRequest) return
      linkedVersion.value = response.items.filter((item) => item.task_id === requested)
        .find((item) => revision === null || item.result_version === revision) ?? null
      if (!linkedVersion.value) linkedError.value = '未找到此任务的指定成果版本。'
    } catch {
      if (request === linkRequest) linkedError.value = '此任务的成果暂不可读取，可稍后重试。'
    } finally {
      if (request === linkRequest) linkedLoading.value = false
    }
  } else {
    selectedTask.value = yuelaiAssessment.value || (!ogeAvailable.value && !results.value.length)
      ? yuelaiAreaId : ogeAvailable.value ? sampleAreaId : results.value[0]!.task_id
  }
}

async function load() {
  loading.value = true
  error.value = ''
  boundaryError.value = ''
  const [catalog, areas, reference, oge, yuelai, yuelaiConfig] = await Promise.allSettled([
    api.businessResults(), api.managementUnits(), api.referenceAreas(), api.ogeAssessment(),
    api.yuelaiAssessment(), api.yuelaiConfiguration(),
  ])
  if (catalog.status === 'fulfilled') {
    results.value = catalog.value.items
  } else {
    error.value = '历史成果读取失败。'
  }
  if (areas.status === 'fulfilled') units.value = areas.value.features
  else boundaryError.value = '管理单元边界读取失败。'
  if (reference.status === 'fulfilled') {
    ogeArea.value = reference.value.features.find((area) => area.properties.area_id === sampleAreaId)
    yuelaiArea.value = reference.value.features.find((area) => area.properties.area_id === yuelaiAreaId)
  }
  if (yuelai.status === 'fulfilled') {
    yuelaiAssessment.value = yuelai.value
    if (yuelai.value) yuelaiArea.value = yuelaiReferenceArea(yuelai.value)
  }
  if (!yuelaiArea.value && yuelaiConfig.status === 'fulfilled') yuelaiArea.value = yuelaiReferenceArea(yuelaiConfig.value)
  ogeAvailable.value = oge.status === 'fulfilled' && oge.value !== null
  await selectTask()
  loading.value = false
}

function receiveYuelai(snapshot: YuelaiAssessment) {
  yuelaiAssessment.value = snapshot
  yuelaiArea.value = yuelaiReferenceArea(snapshot)
}

function exportResult(current = result.value) {
  if (!current) return
  const url = URL.createObjectURL(new Blob([JSON.stringify(current, null, 2)], { type: 'application/json' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `${current.task_id}-v${current.result_version}.json`
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

async function openVersions() {
  if (!result.value) return
  const request = ++versionRequest
  versionsOpen.value = true
  versionMessage.value = '正在读取成果版本…'
  try {
    const response = await api.businessResultVersions(result.value.task_id)
    if (request !== versionRequest) return
    versions.value = response.items
    compareVersion.value = versions.value.find((item) => item.result_version !== result.value?.result_version)?.result_version ?? null
    versionMessage.value = compareVersion.value === null ? '当前成果暂无可对比的历史版本。' : ''
  } catch (reason) {
    if (request !== versionRequest) return
    versionMessage.value = reason instanceof ApiRequestError && [404, 405].includes(reason.status)
      ? '当前服务暂未提供该成果的版本记录。'
      : '成果版本读取失败，请重试。'
  }
}

watch(selectedTask, () => {
  selectedId.value = null
  feedbackOpen.value = false
  versionsOpen.value = false
  versions.value = []
  compareVersion.value = null
  versionRequest++
})
watch(() => [route.query.task, route.query.version], selectTask)
onMounted(load)
</script>

<template>
  <section class="screen result-screen">
    <header class="screen-heading">
      <div><h1>成果研判</h1><p v-if="result">{{ result.business_scope }} · 第 {{ result.result_version }} 版</p></div>
      <div v-if="!loading" class="task-entry-actions">
        <label class="result-switch"><span>成果</span><select v-model="selectedTask" @change="router.replace({ query: { task: selectedTask } })"><option :value="yuelaiAreaId">悦来灌区 · OGE</option><option v-if="ogeAvailable" :value="sampleAreaId">江夏历史样区 · OGE</option><option v-for="item in results" :key="item.task_id" :value="item.task_id">{{ item.business_scope }}</option></select></label>
        <button v-if="result" class="save-local" type="button" @click="openVersions">版本对比</button>
        <button v-if="result && !linkedLoading && !linkedError" class="save-local" type="button" @click="exportResult()">导出结果</button>
      </div>
    </header>
    <div v-if="loading || linkedLoading" class="screen-notice" role="status">正在读取成果…</div>
    <p v-else-if="linkedError" class="screen-notice" role="alert">{{ linkedError }} <button class="save-local" type="button" @click="selectTask">重试</button></p>
    <template v-else>
      <div v-if="error" class="screen-notice" role="alert">{{ error }} <button class="save-local" type="button" @click="load">重试</button></div>
      <div v-if="showingOge" class="oge-workspace-assessment">
        <OgeAssessmentPanel />
      </div>
      <YuelaiAssessmentPanel v-if="showingYuelai && requestedDraft" :key="requestedDraft" :draft-id="requestedDraft" result-view @updated="receiveYuelai" />
      <details v-else-if="showingYuelai" class="whole-area-history"><summary>全区任务与历史版本<span>查看固定全区任务的参数、历史和反馈</span></summary><YuelaiAssessmentPanel result-view @updated="receiveYuelai" /></details>
      <div v-if="result" class="result-overview-strip">
        <div><span>{{ areaTitle }}</span><strong>{{ numberLabel(result.total_candidate_area_mu, ' 亩') }}</strong></div>
        <div v-if="result.total_reference_irrigation_demand_m3 != null"><span>阶段定额</span><strong>{{ quotas.length === 1 ? numberLabel(quotas[0], ' m³/亩') : '各区域定额不同' }}</strong></div>
        <div v-else-if="result.parameter_basis?.seasonal_quota_m3_per_mu != null"><span>整季定额</span><strong>{{ numberLabel(result.parameter_basis.seasonal_quota_m3_per_mu, ' m³/亩') }}</strong></div>
        <div v-if="result.total_reference_irrigation_demand_m3 != null"><span>阶段参考需水</span><strong>{{ numberLabel(result.total_reference_irrigation_demand_m3, ' m³') }}</strong></div>
        <div v-if="seasonalDemand != null"><span>整季参考需水</span><strong>{{ numberLabel(seasonalDemand, ' m³') }}</strong></div>
      </div>
      <p v-if="boundaryError && !showingOge && !showingYuelai" class="screen-notice" role="alert">{{ boundaryError }}</p>
      <SpatialWorkspace v-if="showingYuelai && !requestedDraft" :boundary="yuelaiArea" :revision="yuelaiAssessment?.revision" />
      <div v-else class="result-map-workspace">
        <BusinessResultMap :unit="selectedOgeArea" :units="resultUnits" :selected-id="selectedId" :satellite="satellite" :boundaries="boundaries" reserve-details @select="selectedId = $event" />
        <div class="result-map-controls" aria-label="图层控制">
          <label><input v-model="satellite" type="checkbox" />卫星影像</label>
          <label><input v-model="boundaries" type="checkbox" />{{ showingOge || showingYuelai ? '分析范围' : '管理单元边界' }}</label>
        </div>
        <aside v-if="selectedOgeArea" class="floating-result result-units" aria-label="分析范围">
          <header><h2>分析范围</h2></header>
          <div class="floating-result-body">
            <h3>{{ selectedOgeArea.properties.name }}</h3>
            <dl class="review-list">
              <div><dt>分析单元</dt><dd>{{ selectedOgeArea.properties.oge_unit_id ?? selectedOgeArea.properties.area_id }}</dd></div>
              <div><dt>范围面积</dt><dd>{{ numberLabel(selectedOgeArea.properties.area_square_metres / 1_000_000, ' km²') }}</dd></div>
              <div><dt>灌溉分区</dt><dd>{{ selectedOgeArea.properties.quota_zone_name ?? '—' }}</dd></div>
            </dl>
          </div>
        </aside>
        <aside v-else-if="result && selected" class="floating-result" aria-label="区域详情">
          <header><h2>区域详情</h2><button type="button" aria-label="关闭区域详情" @click="selectedId = null">×</button></header>
          <div class="floating-result-body">
            <h3>{{ selected.unit_name }}</h3>
            <dl class="review-list">
              <div><dt>区域编号</dt><dd>{{ selected.unit_id }}</dd></div>
              <div v-if="parent"><dt>上级单元</dt><dd>{{ parent.properties.name }}</dd></div>
              <div><dt>生育阶段</dt><dd>{{ stageLabel(selected.growth_stage) }}</dd></div>
              <div><dt>{{ areaTitle }}</dt><dd>{{ numberLabel(selected.candidate_area_mu, ' 亩') }}</dd></div>
              <div><dt>阶段定额</dt><dd>{{ numberLabel(selected.irrigation_quota_m3_per_mu, ' m³/亩') }}</dd></div>
              <div><dt>参考需水</dt><dd>{{ numberLabel(selected.reference_irrigation_demand_m3, ' m³') }}</dd></div>
              <div><dt>面积统计版本</dt><dd>{{ selected.remote_sensing_evidence.area_statistic_revision ?? '—' }}</dd></div>
              <div v-if="selected.remote_sensing_evidence.checkpoint_sha256"><dt>模型校验值</dt><dd><code>{{ selected.remote_sensing_evidence.checkpoint_sha256 }}</code></dd></div>
            </dl>
            <div class="scope-strip formula">W = A × M</div>
            <details>
              <summary>统计依据</summary>
              <p>{{ selected.quality_statement }}</p>
              <p v-if="result.parameter_basis?.statement">{{ result.parameter_basis.statement }}</p>
            </details>
            <button type="button" class="save-draft" @click="feedbackOpen = true">填写反馈</button>
          </div>
        </aside>
        <aside v-else-if="result" class="floating-result result-units" aria-label="区域列表">
          <header><h2>区域列表</h2></header>
          <div class="floating-result-body">
            <p v-if="!result.units.length">选择分区成果查看统计。</p>
            <button v-for="unit in result.units" :key="unit.unit_id" type="button" class="result-unit-row" @click="selectedId = unit.unit_id">
              <span><strong>{{ unit.unit_name }}</strong><small>需水占比 {{ unit.demand_share == null ? '—' : numberLabel(unit.demand_share * 100, '%') }}</small></span>
              <span class="status-pill">{{ attentionLabel(unit.attention_level) }}</span>
            </button>
          </div>
        </aside>
      </div>
      <section v-if="result && versionsOpen" class="result-version-section">
        <header class="inline-heading"><h2>成果版本对比</h2><button type="button" class="save-local" @click="versionsOpen = false">关闭</button></header>
        <p v-if="versionMessage" class="screen-notice" role="status">{{ versionMessage }}</p>
        <template v-if="comparison">
          <button class="save-local" type="button" @click="exportResult(comparison)">导出第 {{ comparison.result_version }} 版</button>
          <label class="result-switch"><span>对比版本</span><select v-model="compareVersion"><option v-for="item in versions.filter((version) => version.result_version !== result?.result_version)" :key="item.result_version" :value="item.result_version">第 {{ item.result_version }} 版</option></select></label>
          <div class="table-scroll"><table class="line-table"><thead><tr><th>指标</th><th>第 {{ comparison.result_version }} 版</th><th>第 {{ result.result_version }} 版</th></tr></thead><tbody>
            <tr><th>生育阶段</th><td>{{ stageLabel(comparison.growth_stage) }}</td><td>{{ stageLabel(result.growth_stage) }}</td></tr>
            <tr><th>候选面积</th><td>{{ numberLabel(comparison.total_candidate_area_mu, ' 亩') }}</td><td>{{ numberLabel(result.total_candidate_area_mu, ' 亩') }}</td></tr>
            <tr><th>参考需水</th><td>{{ numberLabel(comparison.total_reference_irrigation_demand_m3, ' m³') }}</td><td>{{ numberLabel(result.total_reference_irrigation_demand_m3, ' m³') }}</td></tr>
          </tbody></table></div>
        </template>
      </section>
      <ResultFeedback v-if="feedbackOpen && selected" :key="selected.unit_id" :unit="selected" @close="feedbackOpen = false" />
    </template>
  </section>
</template>

<style scoped>
.whole-area-history { margin-bottom: 18px; border: 1px solid var(--line); border-radius: 10px; background: #f8faf4; overflow: hidden; }
.whole-area-history > summary { padding: 15px 20px; color: #456342; font-size: 12px; cursor: pointer; }
.whole-area-history > summary span { margin-left: 15px; color: #88947e; font-size: 10px; }
.whole-area-history :deep(.yuelai-assessment) { margin: 0; border: 0; border-top: 1px solid var(--line); border-radius: 0; }
.oge-workspace-assessment :deep(.oge-assessment) {
  margin: 0 0 15px;
  padding: 12px 16px 16px;
  border-radius: 8px;
  background: #ecf0e2;
}
</style>
