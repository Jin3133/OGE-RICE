import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import type { AnalysisAreaSelection } from '@/types/map'
import type { AnalysisTaskDraftResponse, QuotaScope, RiceSeason } from '@/types/api'

export interface TaskConfiguration {
  name: string
  analysisYear: number
  season: RiceSeason
  quotaScope: QuotaScope
  quotaRecordId: string
  quotaProvince: string
  quotaZone: string
  growthStage: string
  periodStart: string
  periodEnd: string
  quotaM3PerMu: number | null
  quotaSource: string
  quotaConfirmed: boolean
}

interface StoredTaskDraft {
  area: AnalysisAreaSelection | null
  configuration: TaskConfiguration
  submissionKey: string
  registered: { draftId: string; revision: number } | null
  base: { draftId: string; revision: number } | null
}

const storageKey = 'oge-rice.analysis-task-draft.v2'
const legacyStorageKey = 'oge-rice.analysis-task-draft.v1'

function defaultConfiguration(): TaskConfiguration {
  return {
    name: '',
    analysisYear: 2025,
    season: 'middle_rice',
    quotaScope: 'seasonal',
    quotaRecordId: '',
    quotaProvince: '42',
    quotaZone: 'jianghan_plain',
    growthStage: 'tillering',
    periodStart: '2025-08-16',
    periodEnd: '2025-10-05',
    quotaM3PerMu: null,
    quotaSource: '',
    quotaConfirmed: false,
  }
}

function loadDraft(): StoredTaskDraft {
  try {
    const value = localStorage.getItem(storageKey) ?? sessionStorage.getItem(storageKey)
    if (value) return JSON.parse(value) as StoredTaskDraft
    const legacyValue = localStorage.getItem(legacyStorageKey) ?? sessionStorage.getItem(legacyStorageKey)
    if (legacyValue) {
      const legacy = JSON.parse(legacyValue) as StoredTaskDraft
      return {
        ...legacy,
        configuration: {
          ...legacy.configuration,
          quotaM3PerMu: null,
          quotaSource: '',
          quotaConfirmed: false,
        },
        registered: null,
        submissionKey: crypto.randomUUID(),
      }
    }
    return { area: null, configuration: defaultConfiguration(), submissionKey: crypto.randomUUID(), registered: null, base: null }
  } catch {
    return { area: null, configuration: defaultConfiguration(), submissionKey: crypto.randomUUID(), registered: null, base: null }
  }
}

export const useTaskDraftStore = defineStore('taskDraft', () => {
  const stored = loadDraft()
  const area = ref<AnalysisAreaSelection | null>(stored.area)
  const configuration = ref<TaskConfiguration>({ ...defaultConfiguration(), ...stored.configuration })
  const savedAt = ref<Date | null>(null)
  const submissionKey = ref(stored.submissionKey || crypto.randomUUID())
  const registered = ref(stored.registered ?? null)
  const base = ref(stored.base ?? stored.registered ?? null)

  const areaMu = computed(() => {
    if (!area.value) return null
    return area.value.candidate_area_square_metres == null ? null : area.value.candidate_area_square_metres * 0.0015
  })
  const estimatedDemandM3 = computed(() => {
    if (areaMu.value === null || configuration.value.quotaM3PerMu === null) return null
    return areaMu.value * configuration.value.quotaM3PerMu
  })

  function persist() {
    localStorage.setItem(storageKey, JSON.stringify({
      area: area.value,
      configuration: configuration.value,
      submissionKey: submissionKey.value,
      registered: registered.value,
      base: base.value,
    }))
    savedAt.value = new Date()
  }

  function setArea(value: AnalysisAreaSelection | null, preserveLineage = false) {
    area.value = value
    registered.value = null
    if (!preserveLineage) base.value = null
    submissionKey.value = crypto.randomUUID()
    persist()
  }

  function saveConfiguration(value: TaskConfiguration) {
    configuration.value = { ...value }
    registered.value = null
    submissionKey.value = crypto.randomUUID()
    persist()
  }

  function markRegistered(draftId: string, revision: number) {
    registered.value = { draftId, revision }
    base.value = { draftId, revision }
    persist()
  }

  function invalidateRegistration() {
    if (!registered.value) return
    registered.value = null
    submissionKey.value = crypto.randomUUID()
    persist()
  }

  function restoreFromBackend(value: AnalysisTaskDraftResponse) {
    area.value = {
      method: value.area.method,
      geometry: value.area.geometry,
      area_square_metres: value.area_square_metres,
      source_area_id: value.area.source_area_id,
    }
    configuration.value = {
      ...defaultConfiguration(),
      name: value.name,
      quotaScope: value.quota_scope ?? "stage",
      quotaRecordId: value.quota_record_id ?? "",
      quotaProvince: "",
      quotaZone: "",
      analysisYear: value.analysis_year,
      season: value.season,
      growthStage: value.growth_stage_code,
      periodStart: value.analysis_start,
      periodEnd: value.analysis_end,
      quotaM3PerMu: value.quota_value_m3_per_mu,
      quotaSource: value.quota_source,
      quotaConfirmed: true,
    }
    registered.value = { draftId: value.draft_id, revision: value.revision }
    base.value = { draftId: value.draft_id, revision: value.revision }
    submissionKey.value = crypto.randomUUID()
    persist()
  }

  return {
    area, areaMu, configuration, estimatedDemandM3, savedAt, submissionKey, registered, base,
    setArea, saveConfiguration, markRegistered, invalidateRegistration, restoreFromBackend,
  }
})
