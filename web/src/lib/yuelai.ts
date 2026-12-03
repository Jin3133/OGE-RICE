import GeoJSON from 'ol/format/GeoJSON'
import { getArea } from 'ol/sphere'

import { yuelaiAreaId } from '@/lib/analysisData'
import type { ReferenceAreaFeature, YuelaiAssessment, YuelaiConfiguration } from '@/types/api'

export function yuelaiReferenceArea(value: YuelaiConfiguration | YuelaiAssessment): ReferenceAreaFeature {
  const geometry = new GeoJSON().readGeometry(value.geometry)!
  return {
    type: 'Feature',
    id: yuelaiAreaId,
    geometry: value.geometry,
    properties: {
      area_id: yuelaiAreaId,
      revision: 1,
      name: value.unit_name,
      area_type: 'technical_study_area',
      administrative_code: '320614',
      area_square_metres: getArea(geometry, { projection: 'EPSG:4326' }),
      quality_status: 'unverified',
      quality_statement: '已保存的悦来分析边界',
      source_title: '悦来灌区分析边界',
      source_url: null,
      quota_zone_code: 'tongnan_yangtze_plain',
      quota_zone_name: '通南沿江平原区',
      oge_unit_id: 'HGZ_YUELAI',
      boundary_role: 'reference_only',
    },
  }
}
