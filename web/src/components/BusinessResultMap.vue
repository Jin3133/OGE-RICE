<script setup lang="ts">
import 'ol/ol.css'

import Feature from 'ol/Feature'
import GeoJSON from 'ol/format/GeoJSON'
import TileLayer from 'ol/layer/Tile'
import VectorLayer from 'ol/layer/Vector'
import Map from 'ol/Map'
import { fromLonLat } from 'ol/proj'
import OSM from 'ol/source/OSM'
import XYZ from 'ol/source/XYZ'
import VectorSource from 'ol/source/Vector'
import { Fill, Stroke, Style } from 'ol/style'
import View from 'ol/View'
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'

import type { ManagementUnitFeature } from '@/types/api'

const props = defineProps<{
  unit?: ManagementUnitFeature
  units?: ManagementUnitFeature[]
  selectedId?: string | null
  satellite?: boolean
  boundaries?: boolean
}>()
const emit = defineEmits<{ select: [id: string] }>()
const element = ref<HTMLDivElement | null>(null)
let map: Map | undefined
const source = new VectorSource()
const street = new TileLayer({ source: new OSM() })
const imagery = new TileLayer({ source: new XYZ({
  url: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
  attributions: 'Tiles © Esri',
}) })
const selectedStyle = new Style({ fill: new Fill({ color: 'rgba(50, 206, 168, .25)' }), stroke: new Stroke({ color: '#33efdb', width: 4 }) })
const normalStyle = new Style({ fill: new Fill({ color: 'rgba(151, 196, 115, .17)' }), stroke: new Stroke({ color: '#ddedbc', width: 2 }) })
const boundaryLayer = new VectorLayer({ source, style: (feature) =>
  feature.get('unit_id') === (props.selectedId ?? props.unit?.properties.unit_id) ? selectedStyle : normalStyle,
})

function renderUnits() {
  source.clear()
  const units = props.units ?? (props.unit ? [props.unit] : [])
  const features = new GeoJSON().readFeatures({ type: 'FeatureCollection', features: units }, {
    dataProjection: 'EPSG:4326', featureProjection: 'EPSG:3857',
  })
  source.addFeatures(features)
  if (features.length) map?.getView().fit(source.getExtent()!, { padding: [45, 45, 45, 45], maxZoom: 13 })
}

onMounted(() => {
  map = new Map({
    target: element.value!,
    layers: [street, imagery, boundaryLayer],
    view: new View({ center: fromLonLat([114.32, 30.32]), zoom: 10 }),
  })
  renderUnits()
  map.on('singleclick', (event) => {
    const feature = map?.forEachFeatureAtPixel(event.pixel, (item) => item as Feature)
    if (feature) emit('select', feature.get('unit_id'))
  })
})

watch(() => [props.unit, props.units], renderUnits)
watch(() => props.selectedId, () => {
  boundaryLayer.changed()
  const geometry = source.getFeatures().find((feature) => feature.get('unit_id') === props.selectedId)?.getGeometry()
  if (geometry) map?.getView().fit(geometry.getExtent(), { padding: [42, 42, 42, 42], maxZoom: 13, duration: 300 })
})
watch(() => props.satellite, (value) => imagery.setVisible(Boolean(value)), { immediate: true })
watch(() => props.boundaries, (value) => boundaryLayer.setVisible(value !== false), { immediate: true })
onBeforeUnmount(() => map?.setTarget(undefined))
</script>

<template>
  <div ref="element" class="business-result-map" aria-label="业务成果空间范围">
    <div v-if="unit" class="map-caption">{{ unit.properties.name }} · 第 {{ unit.properties.revision }} 版边界</div>
  </div>
</template>
