<script setup lang="ts">
import 'ol/ol.css'

import Feature from 'ol/Feature'
import GeoJSON from 'ol/format/GeoJSON'
import TileLayer from 'ol/layer/Tile'
import VectorLayer from 'ol/layer/Vector'
import Map from 'ol/Map'
import { fromLonLat } from 'ol/proj'
import OSM from 'ol/source/OSM'
import VectorSource from 'ol/source/Vector'
import { Fill, Stroke, Style } from 'ol/style'
import View from 'ol/View'
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { imagerySource } from '@/lib/analysisData'
import type { ManagementUnitFeature, ReferenceAreaFeature } from '@/types/api'

type MappedBoundary = ManagementUnitFeature | ReferenceAreaFeature

function boundaryId(boundary: MappedBoundary) {
  return 'unit_id' in boundary.properties ? boundary.properties.unit_id : boundary.properties.area_id
}

const props = withDefaults(defineProps<{
  unit?: MappedBoundary
  units?: ManagementUnitFeature[]
  references?: ReferenceAreaFeature[]
  selectedId?: string | null
  satellite?: boolean
  boundaries?: boolean
  reserveDetails?: boolean
}>(), { satellite: true, boundaries: true })
const emit = defineEmits<{ select: [id: string] }>()
const element = ref<HTMLDivElement | null>(null)
let map: Map | undefined
const source = new VectorSource()
const street = new TileLayer({ source: new OSM() })
const imagery = new TileLayer({ source: imagerySource() })
const selectedStyle = new Style({ fill: new Fill({ color: 'rgba(50, 206, 168, .25)' }), stroke: new Stroke({ color: '#33efdb', width: 4 }) })
const normalStyle = new Style({ fill: new Fill({ color: 'rgba(151, 196, 115, .17)' }), stroke: new Stroke({ color: '#ddedbc', width: 2 }) })
const boundaryLayer = new VectorLayer({ source, style: (feature) =>
  feature.get('boundary_id') === (props.selectedId ?? (props.unit && boundaryId(props.unit))) ? selectedStyle : normalStyle,
})

function fit(extent: number[], duration = 0) {
  const width = map?.getSize()?.[0] ?? 0
  const rightPadding = props.reserveDetails && window.matchMedia('(min-width: 681px)').matches
    ? 55 + Math.min(340, width * .43)
    : 45
  map?.getView().fit(extent, { padding: [45, rightPadding, 45, 45], maxZoom: 16, duration })
}

function renderUnits() {
  source.clear()
  const boundaries = props.unit ? [props.unit] : [...(props.units ?? []), ...(props.references ?? [])]
  const features = new GeoJSON().readFeatures({ type: 'FeatureCollection', features: boundaries }, {
    dataProjection: 'EPSG:4326', featureProjection: 'EPSG:3857',
  })
  features.forEach((feature) => feature.set('boundary_id', feature.get('unit_id') ?? feature.get('area_id')))
  source.addFeatures(features)
  const selected = features.find((feature) => feature.get('boundary_id') === props.selectedId)
  const extent = selected?.getGeometry()?.getExtent() ?? source.getExtent()
  if (features.length && extent) fit(extent)
  else if (map) {
    map.getView().setCenter(fromLonLat([114.32, 30.32]))
    map.getView().setZoom(10)
  }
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
    if (feature) emit('select', feature.get('boundary_id'))
  })
})

watch(() => [props.unit, props.units, props.references], renderUnits)
watch(() => props.selectedId, () => {
  boundaryLayer.changed()
  const geometry = source.getFeatures().find((feature) => feature.get('boundary_id') === props.selectedId)?.getGeometry()
  if (geometry) fit(geometry.getExtent(), 300)
})
watch(() => props.satellite, (value) => {
  imagery.setVisible(value)
  street.setVisible(!value)
}, { immediate: true })
watch(() => props.boundaries, (value) => boundaryLayer.setVisible(value), { immediate: true })
onBeforeUnmount(() => map?.setTarget(undefined))
</script>

<template>
  <div ref="element" class="business-result-map" aria-label="业务成果空间范围">
    <div v-if="unit" class="map-caption">{{ unit.properties.name }} · 第 {{ unit.properties.revision }} 版边界</div>
  </div>
</template>
