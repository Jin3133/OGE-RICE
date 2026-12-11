import type {
  ApiErrorResponse,
  AnalysisTaskDraftCreate,
  AnalysisTaskDraftCollection,
  AnalysisTaskDraftResponse,
  AnalysisTaskDraftRevisionCreate,
  AgronomyRecommendationResponse,
  BusinessResultCollection,
  HealthResponse,
  IrrigationQuotaLookup,
  GeoreferencingFitRequest,
  GeoreferencingFitResponse,
  GeoreferencingSuggestionResponse,
  ManagementUnitCreate,
  ManagementUnitFeature,
  ManagementUnitFeatureCollection,
  ModelPipelineCreate,
  ModelPipelineOperationResponse,
  OgeAssessment,
  OgeAssessmentConfirmation,
  OgeLiveOperation,
  OgeLiveStatus,
  ReferenceAreaFeatureCollection,
  RiceSeason,
  TaskScopeRecommendation,
  YuelaiAssessment,
  YuelaiAssessmentFeedback,
  YuelaiConfiguration,
} from '@/types/api'
import type { AnalysisAreaSelection } from '@/types/map'
import type { SpatialWorkspaceResponse, SpatialOperation } from '@/types/spatialWorkspace'

export class ApiRequestError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly requestId?: string,
  ) {
    super(message)
    this.name = 'ApiRequestError'
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: {
      Accept: 'application/json',
      ...init?.headers,
    },
  })
  if (!response.ok) {
    let message = `请求失败（${response.status}）`
    let requestId: string | undefined
    try {
      const payload = (await response.json()) as ApiErrorResponse
      message = payload.error.message
      requestId = payload.error.request_id
    } catch {
      // Non-JSON upstream failures retain the stable fallback message.
    }
    throw new ApiRequestError(message, response.status, requestId)
  }
  return (await response.json()) as T
}

const ogeAssessmentPath = '/api/v1/oge/assessments/jiangxia-v3'
const yuelaiAssessmentPath = '/api/v1/oge/assessments/yuelai-v5'

const yuelaiQuery = (draftId?: string) => draftId ? `?draft_id=${encodeURIComponent(draftId)}` : ''

export const api = {
  spatialWorkspace: (revision?: number) => request<SpatialWorkspaceResponse>('/api/v1/spatial-workspace/current' + (revision ? `?revision=${revision}` : '')),
  runSpatialWorkspace: (quota_record_id: string, idempotencyKey: string, unit_ids?: string[]) => request<SpatialOperation>('/api/v1/spatial-workspace/runs', {
    method: 'POST', headers: { 'Content-Type': 'application/json', 'Idempotency-Key': idempotencyKey },
    body: JSON.stringify({ quota_record_id, ...(unit_ids ? { unit_ids } : {}) }),
  }),
  health: () => request<HealthResponse>('/api/v1/health/ready'),
  referenceAreas: () =>
    request<ReferenceAreaFeatureCollection>('/api/v1/reference-areas'),
  createTaskDraft: (payload: AnalysisTaskDraftCreate, idempotencyKey: string) =>
    request<AnalysisTaskDraftResponse>('/api/v1/analysis-task-drafts', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Idempotency-Key': idempotencyKey,
      },
      body: JSON.stringify(payload),
    }),
  taskDrafts: () => request<AnalysisTaskDraftCollection>('/api/v1/analysis-task-drafts'),
  managementUnits: () => request<ManagementUnitFeatureCollection>('/api/v1/management-units'),
  businessResults: () => request<BusinessResultCollection>('/api/v1/business-results'),
  ogeAssessment: () => request<OgeAssessment | null>(ogeAssessmentPath),
  confirmOgeAssessment: (payload: OgeAssessmentConfirmation) =>
    request<OgeAssessment>(ogeAssessmentPath, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  ogeAssessmentVersions: () => request<OgeAssessment[]>(`${ogeAssessmentPath}/versions`),
  ogeLiveStatus: () => request<OgeLiveStatus>(`${ogeAssessmentPath}/runs/latest`),
  launchOgeLiveRun: (key: string) => request<OgeLiveOperation>(`${ogeAssessmentPath}/runs`, {
    method: 'POST',
    headers: { 'Idempotency-Key': key },
  }),
  yuelaiConfiguration: (draftId?: string) => request<YuelaiConfiguration>(`${yuelaiAssessmentPath}/configuration${yuelaiQuery(draftId)}`),
  yuelaiAssessment: (draftId?: string) => request<YuelaiAssessment | null>(`${yuelaiAssessmentPath}${yuelaiQuery(draftId)}`),
  yuelaiAssessmentVersions: (draftId?: string) => request<YuelaiAssessment[]>(`${yuelaiAssessmentPath}/versions${yuelaiQuery(draftId)}`),
  yuelaiLiveStatus: (draftId?: string) => request<OgeLiveStatus>(`${yuelaiAssessmentPath}/runs/latest${yuelaiQuery(draftId)}`),
  yuelaiTaskRuns: () => request<OgeLiveOperation[]>(`${yuelaiAssessmentPath}/task-runs`),
  launchYuelaiLiveRun: (key: string, task?: { draft_id: string; expected_revision: number }) => request<OgeLiveOperation>(`${yuelaiAssessmentPath}/runs`, {
    method: 'POST',
    headers: { 'Idempotency-Key': key, ...(task ? { 'Content-Type': 'application/json' } : {}) },
    ...(task ? { body: JSON.stringify(task) } : {}),
  }),
  updateYuelaiAssessment: (payload: YuelaiAssessmentFeedback, draftId?: string) => request<OgeLiveOperation | YuelaiAssessment>(`${yuelaiAssessmentPath}${yuelaiQuery(draftId)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  }),
  businessResultVersions: (taskId: string) => request<BusinessResultCollection>(`/api/v1/business-results/${encodeURIComponent(taskId)}/versions`),
  modelPipelineOperations: () => request<{ items: ModelPipelineOperationResponse[]; enabled?: boolean }>('/api/v1/model-pipeline-operations'),
  createModelPipelineOperation: (payload: ModelPipelineCreate, idempotencyKey: string) =>
    request<ModelPipelineOperationResponse>('/api/v1/model-pipeline-operations', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Idempotency-Key': idempotencyKey,
      },
      body: JSON.stringify(payload),
    }),
  modelPipelineOperation: (operationId: string) =>
    request<ModelPipelineOperationResponse>(
      `/api/v1/model-pipeline-operations/${encodeURIComponent(operationId)}`,
    ),
  irrigationQuotas: (query: Record<string, string>, signal?: AbortSignal) =>
    request<IrrigationQuotaLookup>('/api/v1/agronomy/irrigation-quotas?' + new URLSearchParams(query), { signal }),
  scopeRecommendation: (payload: {
    geometry: AnalysisAreaSelection['geometry']
    start_date: string | null
    end_date: string | null
    season: RiceSeason
  }, signal: AbortSignal) => request<TaskScopeRecommendation>('/api/v1/agronomy/scope-recommendation', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal,
  }),
  agronomyRecommendation: (analysisDate: string, administrativeCode = '320614') =>
    request<AgronomyRecommendationResponse>(
      `/api/v1/agronomy/recommendation?analysis_date=${encodeURIComponent(analysisDate)}&administrative_code=${encodeURIComponent(administrativeCode)}`,
    ),
  createManagementUnit: (payload: ManagementUnitCreate, idempotencyKey: string) =>
    request<ManagementUnitFeature>('/api/v1/management-units', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Idempotency-Key': idempotencyKey,
      },
      body: JSON.stringify(payload),
    }),
  createTaskDraftRevision: (
    draftId: string,
    payload: AnalysisTaskDraftRevisionCreate,
    idempotencyKey: string,
  ) => request<AnalysisTaskDraftResponse>(`/api/v1/analysis-task-drafts/${draftId}/versions`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'Idempotency-Key': idempotencyKey,
    },
    body: JSON.stringify(payload),
  }),
  fitGeoreferencing: (payload: GeoreferencingFitRequest) =>
    request<GeoreferencingFitResponse>('/api/v1/georeferencing/fit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  suggestGeoreferencing: (image: File, extent: [number, number, number, number]) => {
    const body = new FormData()
    body.append('source_image', image)
    body.append('west', String(extent[0]))
    body.append('south', String(extent[1]))
    body.append('east', String(extent[2]))
    body.append('north', String(extent[3]))
    body.append('maximum_points', '12')
    return request<GeoreferencingSuggestionResponse>('/api/v1/georeferencing/suggest', {
      method: 'POST',
      body,
    })
  },
}
