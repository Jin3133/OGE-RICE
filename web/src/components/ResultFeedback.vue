<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { stageLabel, stages } from '@/services/taskLabels'
import type { BusinessUnitResult } from '@/types/api'

const props = defineProps<{ unit: BusinessUnitResult }>()
const emit = defineEmits<{ close: [] }>()
const dialog = ref<HTMLDialogElement | null>(null)
const modes = { stage: '阶段调整', quota: '定额调整', boundary: '边界问题', candidate: '识别疑点' } as const
const mode = ref<keyof typeof modes>('stage')
const stage = ref(props.unit.growth_stage)
const quota = ref<number | null>(null)
const reason = ref('')
const showComparison = ref(false)
const expectedDemand = computed(() => typeof quota.value === 'number' && quota.value > 0 ? quota.value * props.unit.candidate_area_mu : null)
const demand = (value: number | null) => value === null ? '—' : value.toLocaleString('zh-CN', { maximumFractionDigits: 2 }) + ' m³'

onMounted(() => dialog.value?.showModal())
</script>

<template>
  <dialog ref="dialog" class="task-draft-picker feedback-dialog" aria-labelledby="feedback-title" @close="emit('close')">
    <div class="task-draft-picker-heading"><h3 id="feedback-title">{{ showComparison ? '查看修正前后' : '填写反馈' }}</h3><button type="button" class="save-local" autofocus @click="dialog?.close()">关闭</button></div>
    <p>{{ unit.unit_name }} · {{ unit.unit_id }}</p>
    <p class="screen-notice">反馈预览仅用于核对修改，当前成果保持原版本。</p>
    <template v-if="!showComparison">
      <div class="filter-pills draft-tabs" aria-label="反馈类型">
        <button v-for="(label, key) in modes" :key="key" type="button" :aria-pressed="mode === key" @click="mode = key">{{ label }}</button>
      </div>
      <dl v-if="mode === 'stage' || mode === 'quota'" class="review-list">
        <div><dt>{{ mode === 'stage' ? '原生育阶段' : '原定额' }}</dt><dd>{{ mode === 'stage' ? stageLabel(unit.growth_stage) : unit.irrigation_quota_m3_per_mu == null ? '—' : unit.irrigation_quota_m3_per_mu + ' m³/亩' }}</dd></div>
      </dl>
      <label v-if="mode === 'stage'" class="field-row"><span>新生育阶段</span><select v-model="stage"><option v-if="!stages.some(([code]) => code === unit.growth_stage)" :value="unit.growth_stage">{{ stageLabel(unit.growth_stage) }}</option><option v-for="[value, label] in stages" :key="value" :value="value">{{ label }}</option></select></label>
      <label v-if="mode === 'quota'" class="field-row"><span>新定额（m³/亩）</span><input v-model.number="quota" type="number" min="0.01" step="0.01" /></label>
      <label class="field-row"><span>修改原因</span><textarea v-model.trim="reason" rows="4" maxlength="500" /></label>
      <footer class="wizard-actions"><button type="button" class="save-draft" :disabled="!reason || (mode === 'stage' && stage === unit.growth_stage) || (mode === 'quota' && expectedDemand === null)" @click="showComparison = true">预览修改</button></footer>
    </template>
    <template v-else>
      <table class="line-table">
        <thead><tr><th>指标</th><th>原成果</th><th>拟调整</th></tr></thead>
        <tbody>
          <tr v-if="mode === 'stage'"><th>生育阶段</th><td>{{ stageLabel(unit.growth_stage) }}</td><td>{{ stageLabel(stage) }}</td></tr>
          <tr v-if="mode === 'quota'"><th>阶段定额</th><td>{{ unit.irrigation_quota_m3_per_mu ?? '—' }}</td><td>{{ quota }} m³/亩</td></tr>
          <tr v-if="mode === 'stage' || mode === 'quota'"><th>参考需水</th><td>{{ demand(unit.reference_irrigation_demand_m3) }}</td><td>{{ mode === 'quota' ? demand(expectedDemand) : '待重新核验定额' }}</td></tr>
        </tbody>
      </table>
      <p><strong>{{ modes[mode] }}</strong> · {{ reason }}</p>
      <footer class="wizard-actions"><button type="button" class="save-local" @click="showComparison = false">返回修改</button></footer>
    </template>
  </dialog>
</template>
