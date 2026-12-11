<script setup lang="ts">
import 'ol/ol.css'
import Feature from 'ol/Feature'
import GeoJSON from 'ol/format/GeoJSON'
import ImageLayer from 'ol/layer/Image'
import TileLayer from 'ol/layer/Tile'
import VectorLayer from 'ol/layer/Vector'
import WebGLTileLayer from 'ol/layer/WebGLTile'
import type BaseLayer from 'ol/layer/Base'
import Map from 'ol/Map'
import { transformExtent } from 'ol/proj'
import ImageStatic from 'ol/source/ImageStatic'
import GeoTIFF from 'ol/source/GeoTIFF'
import OSM from 'ol/source/OSM'
import VectorSource from 'ol/source/Vector'
import XYZ from 'ol/source/XYZ'
import { Fill, Stroke, Style, Text } from 'ol/style'
import View from 'ol/View'
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { imagerySource } from '@/lib/analysisData'
import type { ReferenceAreaFeature } from '@/types/api'
import type { SpatialMask, SpatialUnitFeature } from '@/types/spatialWorkspace'

const props = withDefaults(defineProps<{
  units: SpatialUnitFeature[]
  boundary?: ReferenceAreaFeature
  selectedId?: string | null
  satellite?: boolean
  showUnits?: boolean
  showMask?: boolean
  maskOpacity?: number
  mask?: SpatialMask
}>(), { satellite: true, showUnits: true, showMask: true, maskOpacity: .72 })
const emit = defineEmits<{ select: [id: string]; maskError: [message: string] }>()
const element = ref<HTMLDivElement>()
let map: Map | undefined
let cropLayer: BaseLayer | undefined
let resizeObserver: ResizeObserver | undefined
let disposed = false
let geometrySignature = ''
const source = new VectorSource()
const boundarySource = new VectorSource()
const satellite = new TileLayer({ source: imagerySource() })
const street = new TileLayer({ source: new OSM() })
const motionAllowed = () => !window.matchMedia('(prefers-reduced-motion: reduce)').matches
const shades = { high: 'rgba(214,162,65,.26)', medium: 'rgba(84,146,111,.24)', low: 'rgba(83,140,161,.20)' }
const partitionLayer = new VectorLayer({ source, style: (feature) => {
  const selected = feature.get('unit_id') === props.selectedId
  const level = feature.get('attention_level') as keyof typeof shades
  return new Style({
    fill: new Fill({ color: selected ? 'rgba(255,244,197,.20)' : shades[level] ?? 'rgba(59,134,96,.15)' }),
    stroke: new Stroke({ color: selected ? '#ffe49b' : 'rgba(250,255,246,.82)', width: selected ? 4 : 1.5, lineDash: selected ? undefined : [7, 4] }),
    text: new Text({ text: feature.get('name'), font: '600 12px sans-serif', fill: new Fill({ color: '#fff' }), stroke: new Stroke({ color: '#173e2e', width: 4 }), overflow: false }),
  })
} })
const outline = new VectorLayer({ source: boundarySource, style: new Style({ stroke: new Stroke({ color: '#b7ebce', width: 2 }), fill: new Fill({ color: 'rgba(0,0,0,0)' }) }) })

function fitAll() {
  const extent = props.units.length ? source.getExtent() : boundarySource.getExtent()
  if (!extent || !extent.every(Number.isFinite)) return
  map?.getView().fit(extent, { padding: [65, 45, 55, 45], maxZoom: 15, duration: motionAllowed() ? 650 : 0 })
}
function render() {
  const reader = new GeoJSON()
  source.clear()
  source.addFeatures(reader.readFeatures({ type: 'FeatureCollection', features: props.units }, { dataProjection: 'EPSG:4326', featureProjection: 'EPSG:3857' }))
  boundarySource.clear()
  if (props.boundary) boundarySource.addFeatures(reader.readFeatures(props.boundary, { dataProjection: 'EPSG:4326', featureProjection: 'EPSG:3857' }))
  const signature = JSON.stringify([props.units.map((unit) => [unit.properties.unit_id, unit.geometry]), props.boundary?.geometry])
  if (signature !== geometrySignature) { geometrySignature = signature; fitAll() }
}
function select() {
  partitionLayer.changed()
  const feature = source.getFeatures().find((item) => item.get('unit_id') === props.selectedId)
  const extent = feature?.getGeometry()?.getExtent()
  if (!extent) return
  const view = map?.getView()
  view?.cancelAnimations()
  view?.fit(extent, { padding: [90, 85, 80, 85], maxZoom: 15, duration: motionAllowed() ? 850 : 0 })
}
function setMask() {
  if (!map) return
  if (cropLayer) { map.removeLayer(cropLayer); cropLayer.dispose(); cropLayer = undefined }
  if (!props.mask?.available) return
  const { url, tile_url, media_type, extent_wgs84, nodata } = props.mask
  const failed = () => { if (!disposed) emit('maskError', '种植范围图层加载失败，请刷新图层。') }
  if (tile_url) {
    const tiles = new XYZ({ url: tile_url, crossOrigin: 'anonymous' })
    tiles.on('tileloaderror', failed)
    cropLayer = new TileLayer({ source: tiles })
  } else if (url && (media_type?.includes('tiff') || /\.tiff?(\?|$)/i.test(url))) {
    const tiff = new GeoTIFF({ sources: [{ url, ...(nodata != null ? { nodata } : {}) }], normalize: false, interpolate: false, sourceOptions: { allowFullFile: true } })
    tiff.on('change', () => { if (tiff.getState() === 'error') failed() })
    cropLayer = new WebGLTileLayer({ source: tiff, style: { color: ['color', 62, 226, 150, ['case', ['all', ['>', ['band', 1], .5], ['<', ['band', 1], 1.5]], 1, 0]] } })
  } else if (url && extent_wgs84 && media_type?.startsWith('image/')) {
    const image = new ImageStatic({ url, imageExtent: transformExtent(extent_wgs84, 'EPSG:4326', 'EPSG:3857'), crossOrigin: 'anonymous', interpolate: false })
    image.on('imageloaderror', failed)
    cropLayer = new ImageLayer({ source: image })
  } else if (url && media_type?.includes('json')) {
    const vectors = new VectorSource({ url, format: new GeoJSON() })
    vectors.on('featuresloaderror', failed)
    cropLayer = new VectorLayer({ source: vectors, style: new Style({ fill: new Fill({ color: '#3ee296' }), stroke: new Stroke({ color: '#3ee296', width: .5 }) }) })
  }
  if (cropLayer) {
    cropLayer.setOpacity(props.maskOpacity)
    cropLayer.setVisible(props.showMask)
    map.getLayers().insertAt(2, cropLayer)
  }
}
onMounted(() => {
  map = new Map({ target: element.value, layers: [street, satellite, outline, partitionLayer], view: new View({ center: [13519500, 3756500], zoom: 12 }) })
  map.on('singleclick', (event) => {
    const hit = map?.forEachFeatureAtPixel(event.pixel, (item) => item as Feature, { layerFilter: (layer) => layer === partitionLayer })
    if (hit?.get('unit_id')) emit('select', hit.get('unit_id'))
  })
  map.on('pointermove', (event) => {
    if (element.value) element.value.style.cursor = map?.hasFeatureAtPixel(event.pixel, { layerFilter: (layer) => layer === partitionLayer }) ? 'pointer' : ''
  })
  resizeObserver = new ResizeObserver(() => map?.updateSize())
  if (element.value) resizeObserver.observe(element.value)
  render(); setMask()
})
watch(() => [props.units, props.boundary], render)
watch(() => props.selectedId, select)
watch(() => JSON.stringify(props.mask ?? null), setMask)
watch(() => props.satellite, (value) => { satellite.setVisible(value); street.setVisible(!value) }, { immediate: true })
watch(() => props.showUnits, (value) => partitionLayer.setVisible(value), { immediate: true })
watch(() => props.showMask, (value) => cropLayer?.setVisible(value))
watch(() => props.maskOpacity, (value) => cropLayer?.setOpacity(value))
onBeforeUnmount(() => { disposed = true; resizeObserver?.disconnect(); map?.getView().cancelAnimations(); map?.setTarget(undefined); map?.dispose() })
defineExpose({ fitAll })
</script>

<template><div ref="element" class="spatial-result-map" aria-label="悦来种植范围与分区参考需水地图" /></template>

<style scoped>
.spatial-result-map { width: 100%; min-height: 560px; height: 100%; background: #dce8dc; }
.spatial-result-map :deep(.ol-zoom) { top: 20px; left: 18px; }
.spatial-result-map :deep(.ol-control button) { background: #fff; color: #204d39; }
.spatial-result-map :deep(.ol-attribution) { max-width: 75%; font-size: 10px; }
@media (max-width: 680px) { .spatial-result-map { min-height: 420px; } }
</style>
