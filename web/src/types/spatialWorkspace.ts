import type { ReferenceAreaFeature, YuelaiQuota } from '@/types/api'

export interface SpatialUnitFeature {
  type: 'Feature'
  geometry: ReferenceAreaFeature['geometry']
  properties: {
    unit_id: string
    name: string
    positive_pixels: number
    observed_pixels: number
    pixel_area_m2: number
    candidate_area_mu: number
    reference_demand_m3?: number | null
    demand_share?: number | null
    attention_level?: 'high' | 'medium' | 'low' | null
  }
}

export interface SpatialMask {
  available: boolean
  url?: string | null
  tile_url?: string | null
  record_id?: string | number | null
  media_type?: string | null
  nodata?: number | null
  crs?: string | null
  extent_wgs84?: [number, number, number, number] | null
}

export interface SpatialOperation {
  operation_id: string
  status: 'queued' | 'running' | 'succeeded' | 'failed'
  process_id?: string | null
  error_message?: string | null
}

export interface SpatialWorkspaceResponse {
  revision?: number | null
  updated_at?: string | null
  can_run?: boolean
  status: 'ready' | 'processing' | 'available'
  message: string
  manifest_version?: string | null
  source?: {
    process_id?: string | null
    raster_source_process_id?: string | null
    source_process_id?: string | null
    service_name?: string | null
    coverage_id?: string | null
    analysis_date?: string | null
    boundary_version?: string | null
  } | null
  mask: SpatialMask
  units: { type: 'FeatureCollection'; features: SpatialUnitFeature[] }
  available_units?: { type: 'FeatureCollection'; features: SpatialUnitFeature[] }
  selected_unit_ids?: string[]
  metrics: { candidate_area_mu: number; reference_demand_m3: number; unit_count: number; high_count: number }
  quota_options: YuelaiQuota[]
  quota_record_id?: string | null
  current_operation: SpatialOperation | null
  calculation?: Record<string, unknown> | null
  versions?: Array<{ revision: number; updated_at: string; quota_record_id: string; metrics: Record<string, number> }>
}
