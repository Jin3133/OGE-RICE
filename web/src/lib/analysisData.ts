import XYZ from 'ol/source/XYZ'

export const sampleAreaId = 'oge.jiangxia.1km'
export const yuelaiAreaId = 'oge.yuelai.analysis.v1'
export const quotaProvinces = [
  ['42', '湖北省'], ['32', '江苏省'], ['43', '湖南省'], ['36', '江西省'], ['33', '浙江省'],
] as const
export const riceSeasons = [
  ['middle_rice', '中稻'], ['early_rice', '早稻'], ['late_rice', '晚稻'], ['single_season_rice', '单季稻'],
] as const
export const riceSeasonName = (value: string) => riceSeasons.find(([code]) => code === value)?.[1] ?? '水稻'
export const irrigationMethodName = (value: string) => ({
  flooding: '淹灌', shallow_storage: '浅灌适蓄', intermittent: '间歇灌溉',
  general: '通用值', pipe_conveyance: '管道输水',
}[value] ?? value)
export const showNumber = (value: number) => value.toLocaleString('zh-CN', { maximumFractionDigits: 2 })
export const imagerySource = () => new XYZ({
  url: 'https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2024_3857/default/g/{z}/{y}/{x}.jpg',
  attributions: '<a href="https://cloudless.eox.at" target="_blank" rel="noopener">EOxCloudless</a> by <a href="https://eox.at" target="_blank" rel="noopener">EOX IT Services GmbH</a> (Contains modified Copernicus Sentinel data 2024)',
  attributionsCollapsible: false,
  crossOrigin: 'anonymous',
  maxZoom: 14,
})
