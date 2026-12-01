export type AnalysisAreaMethod = 'reference_area' | 'management_unit' | 'rectangle' | 'polygon'

export interface AnalysisAreaSelection {
  method: AnalysisAreaMethod
  display_name?: string | null
  geometry: {
    type: 'Polygon' | 'MultiPolygon'
    coordinates: number[][][] | number[][][][]
  }
  area_square_metres: number
  source_area_id: string | null
  management_unit_id?: string | null
  management_unit_revision?: number | null
  candidate_area_square_metres?: number | null
}
