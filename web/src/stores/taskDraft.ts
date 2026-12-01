import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import type { AnalysisAreaSelection } from '@/types/map'
import type { AnalysisTaskDraftResponse, QuotaScope, RiceSeason } from '@/types/api'

export interface TaskConfiguration {
  name: string
  analysisYear: number
  season: RiceSeason
  seasonConfirmed?: boolean
  quotaScope: QuotaScope
  quotaRecordId: string
  quotaProvince: string
  quotaZone: string
  quotaRegionOverride?: boolean
  growthStage: string
  periodStart: string
  periodEnd: string
  quotaM3PerMu: number | null
  quotaSource: string
  quotaVersion?: string
  stageConfirmed?: boolean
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
const savedDraftKey = 'oge-rice.analysis-task-draft.saved'

function defaultConfiguration(): TaskConfiguration {
  return {
    name: '',
    analysisYear: new Date().getFullYear(),
    season: 'single_season_rice',
    seasonConfirmed: false,
    quotaScope: 'seasonal',
    quotaRecordId: '',
    quotaProvince: '',
    quotaZone: '',
    quotaRegionOverride: false,
    growthStage: '',
    periodStart: '',
    periodEnd: '',
    quotaM3PerMu: null,
    quotaSource: '',
    quotaVersion: '',
    stageConfirmed: false,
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
  const savedLocalDraft = ref<StoredTaskDraft | null>(null)
  try {
    const saved = localStorage.getItem(savedDraftKey)
    savedLocalDraft.value = saved ? JSON.parse(saved) : stored.area || stored.configuration.name ? stored : null
    if (!saved && savedLocalDraft.value) {
      localStorage.setItem(savedDraftKey, JSON.stringify(savedLocalDraft.value))
    }
  } catch {
    savedLocalDraft.value = null
  }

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

  function saveLocalDraft(value: TaskConfiguration) {
    saveConfiguration(value)
    const saved = {
      area: area.value,
      configuration: value,
      submissionKey: submissionKey.value,
      registered: registered.value,
      base: base.value,
    }
    localStorage.setItem(savedDraftKey, JSON.stringify(saved))
    savedLocalDraft.value = saved
  }

  function startNew() {
    area.value = null
    configuration.value = defaultConfiguration()
    registered.value = null
    base.value = null
    submissionKey.value = crypto.randomUUID()
    persist()
  }

  function restoreLocalDraft() {
    const saved = savedLocalDraft.value
    if (!saved) return
    area.value = saved.area
    configuration.value = { ...defaultConfiguration(), ...saved.configuration }
    registered.value = saved.registered
    base.value = saved.base
    submissionKey.value = saved.submissionKey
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
      display_name: value.area.display_name,
      geometry: value.area.geometry,
      area_square_metres: value.area_square_metres,
      source_area_id: value.area.source_area_id,
      management_unit_id: value.area.management_unit_id,
      management_unit_revision: value.area.management_unit_revision,
    }
    configuration.value = {
      ...defaultConfiguration(),
      name: value.name,
      analysisYear: value.analysis_year,
      season: value.season,
      seasonConfirmed: true,
      quotaScope: value.quota_scope ?? 'stage',
      quotaRecordId: value.quota_record_id ?? '',
      quotaRegionOverride: value.quota_region_override ?? false,
      growthStage: value.growth_stage_code,
      stageConfirmed: value.quota_scope !== 'seasonal',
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
    savedLocalDraft, saveLocalDraft, startNew, restoreLocalDraft,
  }
})
