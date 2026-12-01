<script setup lang="ts">
import 'ol/ol.css'

import { defaults as defaultControls, FullScreen, MousePosition, ScaleLine, ZoomSlider } from 'ol/control'
import { createStringXY } from 'ol/coordinate'
import Feature from 'ol/Feature'
import GeoJSON from 'ol/format/GeoJSON'
import Draw, { createBox } from 'ol/interaction/Draw'
import Map from 'ol/Map'
import { fromLonLat } from 'ol/proj'
import { getArea } from 'ol/sphere'
import View from 'ol/View'
import TileLayer from 'ol/layer/Tile'
import VectorLayer from 'ol/layer/Vector'
import OSM from 'ol/source/OSM'
import XYZ from 'ol/source/XYZ'
import VectorSource from 'ol/source/Vector'
import { Fill, Stroke, Style } from 'ol/style'
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'

import type { ReferenceAreaFeatureCollection } from '@/types/api'
import type { AnalysisAreaMethod, AnalysisAreaSelection } from '@/types/map'

const props = defineProps<{
  collection: ReferenceAreaFeatureCollection | null
  initialSelection?: AnalysisAreaSelection | null
  taskSelection?: boolean
}>()
const emit = defineEmits<{ selection: [value: AnalysisAreaSelection | null] }>()

const mapElement = ref<HTMLDivElement | null>(null)
const coordinateElement = ref<HTMLDivElement | null>(null)
const boundaryVisible = ref(true)
const satelliteVisible = ref(!props.taskSelection)
const activeDrawing = ref<AnalysisAreaMethod | null>(null)
let map: Map | undefined
let drawInteraction: Draw | undefined
const areaSource = new VectorSource()
const selectionSource = new VectorSource()
const streetLayer = new TileLayer({ source: new OSM(), visible: !satelliteVisible.value })
const satelliteLayer = new TileLayer({
  visible: satelliteVisible.value,
  source: new XYZ({
    url: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
    attributions: 'Tiles © Esri',
    crossOrigin: 'anonymous',
  }),
})
const boundaryLayer = new VectorLayer({
  source: areaSource,
  style: new Style({
    fill: new Fill({ color: 'rgba(214, 168, 79, 0.18)' }),
    stroke: new Stroke({ color: '#d09b35', width: 3 }),
  }),
})
const selectionLayer = new VectorLayer({
  source: selectionSource,
  style: new Style({
    fill: new Fill({ color: 'rgba(47, 123, 173, 0.20)' }),
    stroke: new Stroke({ color: '#267ca8', width: 3, lineDash: [8, 5] }),
  }),
})

function publishSelection(method: 'rectangle' | 'polygon', feature: Feature) {
  const geometry = feature.getGeometry()
  if (!geometry) return
  const area = Math.round(getArea(geometry, { projection: 'EPSG:3857' }))
  if (area <= 0) return
  selectionSource.clear()
  selectionSource.addFeature(feature)
  const wgs84Geometry = geometry.clone().transform('EPSG:3857', 'EPSG:4326')
  const geojson = new GeoJSON().writeGeometryObject(wgs84Geometry) as AnalysisAreaSelection['geometry']
  emit('selection', {
    method,
    geometry: geojson,
    area_square_metres: area,
    source_area_id: null,
  })
}

function renderInitialSelection(selection: AnalysisAreaSelection | null | undefined) {
  selectionSource.clear()
  if (!selection) return
  const feature = new GeoJSON().readFeature(
    { type: 'Feature', geometry: selection.geometry, properties: {} },
    { dataProjection: 'EPSG:4326', featureProjection: 'EPSG:3857' },
  ) as Feature
  selectionSource.addFeature(feature)
}

function fitSelection() {
  if (!map || selectionSource.isEmpty()) return
  map.getView().fit(selectionSource.getExtent()!, {
    padding: [64, 54, 64, 54],
    duration: 350,
    maxZoom: 15,
  })
}

function renderAreas(collection: ReferenceAreaFeatureCollection | null) {
  areaSource.clear()
  if (!collection?.features.length) return
  const features = new GeoJSON().readFeatures(collection, {
    dataProjection: 'EPSG:4326',
    featureProjection: 'EPSG:3857',
  })
  areaSource.addFeatures(features)
  if (props.initialSelection) return
  map?.getView().fit(areaSource.getExtent()!, {
    padding: [54, 54, 54, 54],
    duration: 450,
    maxZoom: 11,
  })
}

function fitReferenceArea() {
  if (props.taskSelection && !selectionSource.isEmpty()) {
    fitSelection()
    return
  }
  if (!map || areaSource.isEmpty()) return
  map.getView().fit(areaSource.getExtent()!, {
    padding: [54, 54, 54, 54],
    duration: 350,
    maxZoom: 11,
  })
}

function toggleBoundary() {
  boundaryVisible.value = !boundaryVisible.value
  boundaryLayer.setVisible(boundaryVisible.value)
}

function toggleBasemap() {
  satelliteVisible.value = !satelliteVisible.value
  satelliteLayer.setVisible(satelliteVisible.value)
  streetLayer.setVisible(!satelliteVisible.value)
}

function stopDrawing() {
  if (map && drawInteraction) map.removeInteraction(drawInteraction)
  drawInteraction = undefined
  activeDrawing.value = null
}

function selectReferenceArea() {
  stopDrawing()
  const reference = areaSource.getFeatures()[0]
  if (!reference) return
  const selected = reference.clone()
  selectionSource.clear()
  selectionSource.addFeature(selected)
  const referencePayload = props.collection?.features[0]
  if (referencePayload) {
    emit('selection', {
      method: 'reference_area',
      geometry: referencePayload.geometry,
      area_square_metres: referencePayload.properties.area_square_metres,
      source_area_id: referencePayload.properties.area_id,
    })
  }
  fitReferenceArea()
}

function startDrawing(method: 'rectangle' | 'polygon') {
  if (!map) return
  stopDrawing()
  activeDrawing.value = method
  drawInteraction = new Draw({
    type: method === 'rectangle' ? 'Circle' : 'Polygon',
    geometryFunction: method === 'rectangle' ? createBox() : undefined,
  })
  drawInteraction.on('drawend', (event) => {
    publishSelection(method, event.feature)
    stopDrawing()
  })
  map.addInteraction(drawInteraction)
}

function clearSelection() {
  stopDrawing()
  selectionSource.clear()
  emit('selection', null)
}

onMounted(() => {
  map = new Map({
    target: mapElement.value!,
    layers: [streetLayer, satelliteLayer, boundaryLayer, selectionLayer],
    view: new View({ center: fromLonLat([114.32, 30.32]), zoom: 10 }),
    controls: defaultControls({ rotate: false }).extend([
      new ZoomSlider(),
      new ScaleLine({ units: 'metric', bar: true, steps: 4, text: true }),
      new FullScreen(),
      new MousePosition({
        coordinateFormat: createStringXY(5),
        projection: 'EPSG:4326',
        target: coordinateElement.value!,
        placeholder: '经纬度 —',
      }),
    ]),
  })
  renderAreas(props.collection)
  renderInitialSelection(props.initialSelection)
  if (props.taskSelection) fitSelection()
})

watch(() => props.collection, renderAreas, { deep: true })
watch(() => props.initialSelection, (selection) => {
  stopDrawing()
  renderInitialSelection(selection)
  if (selection?.method === 'management_unit') fitSelection()
})
onBeforeUnmount(() => map?.setTarget(undefined))
</script>

<template>
  <div ref="mapElement" class="reference-map" :aria-label="taskSelection ? '任务选区地图' : '江夏区真实地图参考范围'">
    <div class="map-toolbar" aria-label="地图工具">
      <button type="button" title="缩放至当前范围" @click="fitReferenceArea">⌖<span>适配范围</span></button>
      <button type="button" @click="toggleBasemap">▦<span>{{ satelliteVisible ? '切换街道图' : '切换卫星图' }}</span></button>
      <button type="button" :class="{ 'is-muted': !boundaryVisible }" @click="toggleBoundary">◇<span>参考边界</span></button>
    </div>
    <div class="analysis-toolbar" aria-label="分析范围工具">
      <span>{{ taskSelection ? '地图绘制' : '分析范围' }}</span>
      <button v-if="!taskSelection" type="button" @click="selectReferenceArea">采用江夏区</button>
      <button type="button" :class="{ 'is-active': activeDrawing === 'rectangle' }" @click="startDrawing('rectangle')">矩形框选</button>
      <button type="button" :class="{ 'is-active': activeDrawing === 'polygon' }" @click="startDrawing('polygon')">绘制多边形</button>
      <button v-if="activeDrawing" type="button" class="is-light" @click="stopDrawing">取消绘制</button>
      <button v-else type="button" class="is-light" @click="clearSelection">清除选区</button>
    </div>
    <div ref="coordinateElement" class="map-coordinate" />
    <div class="map-help">{{ activeDrawing === 'rectangle' ? '点击地图上的两个对角点完成框选' : activeDrawing === 'polygon' ? '依次点击边界顶点，双击结束' : '滚轮缩放 · 拖拽平移 · 双击放大' }}</div>
  </div>
</template>
