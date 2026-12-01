<script setup lang="ts">
import 'ol/ol.css'

import { defaults as defaultControls, FullScreen, MousePosition, ScaleLine, ZoomSlider } from 'ol/control'
import { createStringXY } from 'ol/coordinate'
import { primaryAction } from 'ol/events/condition'
import Feature from 'ol/Feature'
import GeoJSON from 'ol/format/GeoJSON'
import DragBox from 'ol/interaction/DragBox'
import Draw, { createBox } from 'ol/interaction/Draw'
import Modify from 'ol/interaction/Modify'
import Translate from 'ol/interaction/Translate'
import Map from 'ol/Map'
import { fromLonLat } from 'ol/proj'
import { getArea } from 'ol/sphere'
import View from 'ol/View'
import TileLayer from 'ol/layer/Tile'
import VectorLayer from 'ol/layer/Vector'
import OSM from 'ol/source/OSM'
import VectorSource from 'ol/source/Vector'
import { Circle, Fill, Stroke, Style } from 'ol/style'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { imagerySource, sampleAreaId } from '@/lib/analysisData'
import type { ReferenceAreaFeatureCollection } from '@/types/api'
import type { AnalysisAreaMethod, AnalysisAreaSelection } from '@/types/map'

const props = defineProps<{
  collection: ReferenceAreaFeatureCollection | null
  initialSelection?: AnalysisAreaSelection | null
  taskSelection?: boolean
  preview?: boolean
  preferredAreaId?: string
}>()
const emit = defineEmits<{
  selection: [value: AnalysisAreaSelection | null]
  'editing-change': [value: boolean]
}>()

const mapElement = ref<HTMLDivElement | null>(null)
const coordinateElement = ref<HTMLDivElement | null>(null)
const boundaryVisible = ref(true)
const satelliteVisible = ref(true)
const preferred = computed(() => props.collection?.features.find((item) =>
  item.properties.area_id === (props.preferredAreaId || sampleAreaId),
) ?? props.collection?.features[0])
const activeDrawing = ref<AnalysisAreaMethod | null>(null)
const editing = ref<'draw' | 'vertices' | 'move' | null>(null)
const showDrawingTools = ref(false)
const draftSelection = ref<AnalysisAreaSelection | null>(null)
const editError = ref('')
const draftAreaLabel = computed(() => {
  const squareMetres = draftSelection.value?.area_square_metres
  if (squareMetres == null) return ''
  return squareMetres >= 1_000_000
    ? (squareMetres / 1_000_000).toLocaleString('zh-CN', { maximumFractionDigits: 2 }) + ' km²'
    : squareMetres.toLocaleString('zh-CN') + ' m²'
})
let draftMethod: 'rectangle' | 'polygon' = 'polygon'
let map: Map | undefined
let drawInteraction: Draw | undefined
let boxInteraction: DragBox | undefined
let modifyInteraction: Modify | undefined
let translateInteraction: Translate | undefined
const areaSource = new VectorSource()
const selectionSource = new VectorSource()
const draftSource = new VectorSource()
const streetLayer = new TileLayer({ source: new OSM(), visible: !satelliteVisible.value })
const satelliteLayer = new TileLayer({
  visible: satelliteVisible.value,
  source: imagerySource(),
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
const draftLayer = new VectorLayer({
  source: draftSource,
  style: new Style({
    fill: new Fill({ color: 'rgba(214, 168, 79, 0.18)' }),
    stroke: new Stroke({ color: '#f6ce63', width: 3 }),
  }),
})

function fromFeature(method: 'rectangle' | 'polygon', feature: Feature): AnalysisAreaSelection | null {
  const geometry = feature.getGeometry()
  if (!geometry || !['Polygon', 'MultiPolygon'].includes(geometry.getType())) return null
  const area = getArea(geometry, { projection: 'EPSG:3857' })
  if (!Number.isFinite(area) || area < 1) return null
  const wgs84Geometry = geometry.clone().transform('EPSG:3857', 'EPSG:4326')
  const geojson = new GeoJSON().writeGeometryObject(wgs84Geometry, { decimals: 9 }) as AnalysisAreaSelection['geometry']
  return {
    method,
    geometry: geojson,
    area_square_metres: Math.round(area),
    source_area_id: null,
  }
}

function publishSelection(method: 'rectangle' | 'polygon', feature: Feature) {
  const value = fromFeature(method, feature)
  if (!value) return
  renderInitialSelection(value)
  emit('selection', value)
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
  const source = !draftSource.isEmpty() ? draftSource : selectionSource
  if (!map || source.isEmpty()) return
  map.getView().fit(source.getExtent()!, {
    padding: props.preview ? [24, 28, 34, 28] : [58, 54, 62, 54],
    duration: props.preview ? 0 : 230,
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
  if (!props.initialSelection) fitReferenceArea()
}

function fitReferenceArea() {
  if (!draftSource.isEmpty() || !selectionSource.isEmpty()) {
    fitSelection()
    return
  }
  const extent = preferred.value ? areaSource.getFeatureById(preferred.value.id)?.getGeometry()?.getExtent() : undefined
  if (!map || !extent) return
  map.getView().fit(extent, {
    padding: [54, 54, 54, 54],
    duration: 350,
    maxZoom: 15,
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
  if (map && boxInteraction) map.removeInteraction(boxInteraction)
  drawInteraction = undefined
  boxInteraction = undefined
  activeDrawing.value = null
}

function stopEditing() {
  stopDrawing()
  if (map && modifyInteraction) map.removeInteraction(modifyInteraction)
  if (map && translateInteraction) map.removeInteraction(translateInteraction)
  modifyInteraction = undefined
  translateInteraction = undefined
}

function setEditing(mode: typeof editing.value) {
  const wasEditing = editing.value !== null
  editing.value = mode
  if (wasEditing !== (mode !== null)) emit('editing-change', mode !== null)
}

function cancelEdit() {
  stopEditing()
  draftSource.clear()
  draftSelection.value = null
  editError.value = ''
  showDrawingTools.value = false
  selectionLayer.setVisible(true)
  setEditing(null)
}

function stageDraft(feature: Feature) {
  draftSelection.value = fromFeature(draftMethod, feature)
  editError.value = draftSelection.value ? '' : '请选一个有面积的范围。'
}

function editBoundary(mode: 'vertices' | 'move' = 'vertices') {
  if (!map) return
  stopEditing()
  if (draftSource.isEmpty()) {
    const feature = selectionSource.getFeatures()[0]?.clone()
    if (!feature) return
    draftSource.addFeature(feature)
  }
  selectionLayer.setVisible(false)
  showDrawingTools.value = false
  const feature = draftSource.getFeatures()[0]
  draftMethod = mode === 'vertices' ? 'polygon' : draftMethod
  if (mode === 'vertices') {
    modifyInteraction = new Modify({
      source: draftSource,
      pixelTolerance: 12,
      style: new Style({
        image: new Circle({ radius: 6, fill: new Fill({ color: '#f6ce63' }), stroke: new Stroke({ color: '#263b30', width: 2 }) }),
      }),
    })
    modifyInteraction.on('modifyend', () => stageDraft(feature))
    map.addInteraction(modifyInteraction)
  } else {
    translateInteraction = new Translate({ layers: [draftLayer], hitTolerance: 4 })
    translateInteraction.on('translateend', () => stageDraft(feature))
    map.addInteraction(translateInteraction)
  }
  setEditing(mode)
}

function startBoundaryEdit() {
  draftMethod = props.initialSelection?.method === 'rectangle' ? 'rectangle' : 'polygon'
  editBoundary()
}

function applyEdit() {
  const value = draftSelection.value
  if (!value) return
  cancelEdit()
  renderInitialSelection(value)
  emit('selection', value)
}

function selectReferenceArea() {
  stopDrawing()
  const referencePayload = preferred.value
  if (referencePayload) {
    emit('selection', {
      method: 'reference_area',
      geometry: referencePayload.geometry,
      area_square_metres: referencePayload.properties.area_square_metres,
      source_area_id: referencePayload.properties.area_id,
    })
  }
}

function startDrawing(method: 'rectangle' | 'polygon') {
  if (!map) return
  if (props.taskSelection) {
    stopEditing()
    draftSource.clear()
    draftSelection.value = null
    editError.value = ''
    selectionLayer.setVisible(true)
    draftMethod = method
    setEditing('draw')
  } else stopDrawing()
  activeDrawing.value = method
  const completeDrawing = (feature: Feature) => {
    stopDrawing()
    if (!props.taskSelection) {
      publishSelection(method, feature)
      return
    }
    draftSource.addFeature(feature)
    selectionLayer.setVisible(false)
    stageDraft(feature)
    editBoundary('move')
  }
  if (props.taskSelection && method === 'rectangle') {
    boxInteraction = new DragBox({ className: 'scope-draw-box', condition: primaryAction, minArea: 64 })
    const interaction = boxInteraction
    interaction.on('boxend', () => completeDrawing(new Feature(interaction.getGeometry().clone())))
    map.addInteraction(interaction)
    return
  }
  drawInteraction = new Draw({
    type: method === 'rectangle' ? 'Circle' : 'Polygon',
    geometryFunction: method === 'rectangle' ? createBox() : undefined,
  })
  drawInteraction.on('drawend', (event) => completeDrawing(event.feature))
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
    layers: [streetLayer, satelliteLayer, boundaryLayer, selectionLayer, draftLayer],
    view: new View({ center: fromLonLat([114.32, 30.32]), zoom: 10 }),
    controls: props.preview ? defaultControls({ rotate: false }) : defaultControls({ rotate: false }).extend([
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
  fitSelection()
})

watch(() => props.collection, renderAreas, { deep: true })
watch(() => props.initialSelection, (selection) => {
  if (props.taskSelection) cancelEdit()
  else stopDrawing()
  renderInitialSelection(selection)
  if (props.preview || selection?.method === 'management_unit' || selection?.method === 'reference_area') fitSelection()
})
onBeforeUnmount(() => {
  if (props.taskSelection) cancelEdit()
  map?.setTarget(undefined)
})
</script>

<template>
  <div :class="{ 'scope-map-preview': preview }" @keydown.escape="taskSelection && cancelEdit()">
    <div v-if="taskSelection && !preview" class="scope-map-controls" aria-label="任务范围编辑工具">
      <div v-if="!editing" class="scope-map-actions">
        <button v-if="initialSelection" type="button" class="scope-map-action" @click="startBoundaryEdit">调整边界</button>
        <button type="button" class="scope-map-action" :aria-expanded="showDrawingTools" @click="showDrawingTools = !showDrawingTools">
          {{ initialSelection ? '在地图上另选' : '在地图上圈定' }}
        </button>
      </div>
      <div v-if="showDrawingTools && (!editing || editing === 'draw')" class="scope-map-actions">
        <button type="button" :aria-pressed="activeDrawing === 'rectangle'" @click="startDrawing('rectangle')">拖框选区</button>
        <button type="button" :aria-pressed="activeDrawing === 'polygon'" @click="startDrawing('polygon')">沿边界画线</button>
      </div>
      <div v-if="editing && editing !== 'draw'" class="scope-map-actions" aria-label="边界调整方式">
        <button type="button" :aria-pressed="editing === 'vertices'" @click="editBoundary('vertices')">调整边界点</button>
        <button type="button" :aria-pressed="editing === 'move'" @click="editBoundary('move')">移动整个范围</button>
      </div>
      <div v-if="editing" class="scope-map-actions">
        <button v-if="activeDrawing === 'polygon'" type="button" @click="drawInteraction?.removeLastPoint()">撤销上一点</button>
        <button v-if="activeDrawing === 'polygon'" type="button" @click="drawInteraction?.finishDrawing()">结束绘制</button>
        <button type="button" @click="cancelEdit">取消</button>
        <button v-if="editing !== 'draw'" class="scope-map-primary" type="button" :disabled="!draftSelection" @click="applyEdit">使用此范围</button>
      </div>
      <p v-if="editing" class="scope-map-instructions" role="status">
        {{ editError || (activeDrawing === 'rectangle'
          ? '按住鼠标拖出矩形，松开后查看范围。'
          : activeDrawing === 'polygon'
            ? '沿地块边缘至少点击三个点，再点「结束绘制」。'
            : editing === 'move'
              ? '按住黄色范围内部可整体移动，确认后点「使用此范围」。'
              : '把鼠标移到黄色边界，再拖动边界点。确认后点「使用此范围」。') }}
        <strong v-if="draftAreaLabel">拟选面积 {{ draftAreaLabel }}</strong>
      </p>
    </div>
    <div
      ref="mapElement"
      class="reference-map"
      :class="{ 'scope-map-drawing': activeDrawing }"
      :aria-label="preview ? '已选范围预览' : taskSelection ? '任务选区地图' : '分析范围地图'"
      tabindex="0"
    >
      <div v-if="!preview" class="map-toolbar" aria-label="地图工具">
        <button type="button" title="缩放至当前范围" @click="fitReferenceArea">⌖<span>定位到范围</span></button>
        <button type="button" title="切换卫星和街道底图" @click="toggleBasemap">▦<span>{{ satelliteVisible ? '切换街道图' : '切换卫星图' }}</span></button>
        <button v-if="!taskSelection" type="button" :class="{ 'is-muted': !boundaryVisible }" @click="toggleBoundary">◇<span>参考边界</span></button>
      </div>
      <div v-if="!taskSelection && !preview" class="analysis-toolbar" aria-label="分析范围工具">
        <span>分析范围</span>
        <button type="button" :disabled="!preferred" @click="selectReferenceArea">采用当前范围</button>
        <button type="button" :class="{ 'is-active': activeDrawing === 'rectangle' }" @click="startDrawing('rectangle')">矩形框选</button>
        <button type="button" :class="{ 'is-active': activeDrawing === 'polygon' }" @click="startDrawing('polygon')">绘制多边形</button>
        <button v-if="activeDrawing" type="button" class="is-light" @click="stopDrawing">取消绘制</button>
        <button v-else type="button" class="is-light" @click="clearSelection">清除选区</button>
      </div>
      <div v-if="!preview" ref="coordinateElement" class="map-coordinate" />
      <div v-if="!taskSelection && !preview" class="map-help">{{ activeDrawing === 'rectangle' ? '点击地图上的两个对角点完成框选' : activeDrawing === 'polygon' ? '依次点击边界顶点，双击结束' : '滚轮缩放 · 拖拽平移 · 双击放大' }}</div>
    </div>
  </div>
</template>

<style scoped>
.scope-map-controls {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 14px;
  padding: 10px 12px;
  background: #ebf0e5;
  border: 1px solid var(--line);
  border-radius: 8px;
  margin: 0 0 8px;
}
.scope-map-actions { display: flex; flex-wrap: wrap; gap: 7px; }
.scope-map-actions button {
  padding: 6px 10px;
  border: 1px solid #b9c8b8;
  border-radius: 7px;
  color: var(--green-950);
  background: #fff;
  cursor: pointer;
  font-size: 13px;
}
.scope-map-actions button:hover { background: #e3eddd; }
.scope-map-actions .scope-map-primary,
.scope-map-actions button[aria-pressed='true'] {
  color: #fff;
  background: var(--green-800);
  border-color: var(--green-800);
}
.scope-map-actions button:disabled { opacity: .55; cursor: default; }
.scope-map-instructions { flex-basis: 100%; margin: 2px 0 0; font-size: 12px; color: var(--muted); }
.scope-map-instructions strong { margin-inline-start: 9px; color: var(--green-950); }
.scope-map-drawing { cursor: crosshair; }
.reference-map :deep(.scope-draw-box) {
  border: 2px solid #f6ce63;
  background: rgba(246, 206, 99, .22);
  pointer-events: none !important;
}
.scope-map-preview .reference-map { height: clamp(180px, 29vh, 300px); border: 1px solid var(--line); border-radius: 8px; background: #dce7dd; }
</style>
