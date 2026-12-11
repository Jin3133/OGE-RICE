<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api } from '@/services/api'
import { showNumber } from '@/lib/analysisData'
import type { OgeAssessment } from '@/types/api'

const current = ref<OgeAssessment | null>(null)
const history = ref<OgeAssessment[]>([])
const revision = ref<number | null>(null)
const loading = ref(true)
const error = ref('')
const displayed = computed(() => history.value.find((item) => item.revision === revision.value) ?? current.value)
async function load() {
  loading.value = true
  error.value = ''
  try {
    const [snapshot, versions] = await Promise.all([api.ogeAssessment(), api.ogeAssessmentVersions()])
    current.value = snapshot
    history.value = versions
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '历史成果读取失败，请重试。' }
  finally { loading.value = false }
}
function download() {
  if (!displayed.value) return
  const url = URL.createObjectURL(new Blob([JSON.stringify(displayed.value, null, 2)], { type: 'application/json' }))
  const a = document.createElement('a'); a.href = url; a.download = `江夏历史成果-v${displayed.value.revision}.json`; a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
onMounted(load)
</script>

<template>
  <article class="oge-assessment" aria-label="江夏历史成果">
    <header><div><span class="section-tag">ARCHIVED RESULT</span><h3>江夏历史成果</h3></div><div class="history-actions"><label v-if="history.length">成果版本 <select v-model="revision"><option :value="null">当前版本</option><option v-for="item in history" :key="item.revision" :value="item.revision">第 {{ item.revision }} 版</option></select></label><button v-if="displayed" class="save-local" type="button" @click="download">导出记录</button></div></header>
    <p v-if="loading" role="status">正在读取历史成果…</p>
    <p v-else-if="error" class="history-error" role="alert">{{ error }} <button type="button" class="text-action" @click="load">重试</button></p>
    <template v-else-if="displayed">
      <div class="history-metrics"><div><span>遥感估算种植面积</span><strong>{{ showNumber(displayed.candidate_area_mu) }}<small>亩</small></strong></div><div v-if="displayed.candidate_scenario"><span>整季参考需水</span><strong>{{ showNumber(displayed.candidate_scenario.reference_demand_m3) }}<small>m³</small></strong></div><div v-if="displayed.reference_demand_m3 != null"><span>阶段参考需水</span><strong>{{ showNumber(displayed.reference_demand_m3) }}<small>m³</small></strong></div></div>
      <details><summary>历史参数与来源</summary><dl><div><dt>分析单元</dt><dd>{{ displayed.source.unit_id }}</dd></div><div><dt>OGE 来源</dt><dd>{{ displayed.source.result_mode === 'verified_batch' ? displayed.source.batch_task_name : displayed.source.process_id }}</dd></div><div><dt>正类像元</dt><dd>{{ showNumber(displayed.source.positive_pixels) }}</dd></div><div v-if="displayed.candidate_scenario"><dt>整季定额</dt><dd>{{ displayed.candidate_scenario.quota_m3_per_mu }} m³/亩 · <a :href="displayed.candidate_scenario.quota_source_url" target="_blank" rel="noopener noreferrer">{{ displayed.candidate_scenario.quota_standard }}</a></dd></div><div v-if="displayed.reason"><dt>版本说明</dt><dd>{{ displayed.reason }}</dd></div></dl></details>
    </template>
    <p v-else>选择已完成的分析任务查看成果。<RouterLink to="/tasks">打开任务列表</RouterLink></p>
  </article>
</template>

<style scoped>
.oge-assessment { margin-bottom: 20px; padding: 22px; border: 1px solid var(--line); border-radius: 14px; background: #f4f7ee; }
header,.history-actions { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px; }
h3 { margin: 8px 0; color: #254f38; font-size: 20px; }
.history-actions label, select { font-size: 11px; color: #5d745b; }
select { margin-left: 8px; padding: 7px; border: 1px solid #ccd9c6; border-radius: 6px; background: #fff; }
.history-metrics { display: flex; flex-wrap: wrap; gap: 45px; margin: 18px 0; }
.history-metrics span { color: #7a8a70; font-size: 11px; }
.history-metrics strong { display: block; margin-top: 7px; color: #264f36; font-size: 24px; }
.history-metrics small { margin-left: 7px; font-size: 11px; font-weight: 400; }
details,p { font-size: 11px; color: #74866b; }
summary { cursor: pointer; }
dl { margin: 12px 0 0; }
dl div { display: grid; grid-template-columns: 100px minmax(0,1fr); gap: 15px; margin-top: 9px; }
dd { margin: 0; overflow-wrap: anywhere; }
.history-error { color: #a25c40; }
</style>
