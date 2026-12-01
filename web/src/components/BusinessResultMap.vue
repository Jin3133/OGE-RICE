<script setup lang="ts">
import 'ol/ol.css'

import Feature from 'ol/Feature'
import GeoJSON from 'ol/format/GeoJSON'
import TileLayer from 'ol/layer/Tile'
import VectorLayer from 'ol/layer/Vector'
import Map from 'ol/Map'
import VectorSource from 'ol/source/Vector'
import { Fill, Stroke, Style } from 'ol/style'
import View from 'ol/View'
import { onBeforeUnmount, onMounted, ref } from 'vue'

import { imagerySource } from '@/lib/analysisData'
import type { ManagementUnitFeature, ReferenceAreaFeature } from '@/types/api'

const props = defineProps<{ unit: ManagementUnitFeature | ReferenceAreaFeature }>()
const element = ref<HTMLDivElement | null>(null)
let map: Map | undefined

onMounted(() => {
  const feature = new GeoJSON().readFeature(props.unit, {
    dataProjection: 'EPSG:4326',
    featureProjection: 'EPSG:3857',
  }) as Feature
  const source = new VectorSource({ features: [feature] })
  map = new Map({
    target: element.value!,
    layers: [
      new TileLayer({ source: imagerySource() }),
      new VectorLayer({
        source,
        style: new Style({
          fill: new Fill({ color: 'rgba(248, 196, 82, .16)' }),
          stroke: new Stroke({ color: '#ffdf86', width: 3 }),
        }),
      }),
    ],
    view: new View({ center: [0, 0], zoom: 2 }),
  })
  const geometry = feature.getGeometry()
  if (geometry) {
    map.getView().fit(geometry.getExtent(), { padding: [42, 42, 42, 42], maxZoom: 16 })
  }
})

onBeforeUnmount(() => map?.setTarget(undefined))
</script>

<template>
  <div ref="element" class="business-result-map" aria-label="业务成果空间范围">
    <div class="map-caption">{{ unit.properties.name }} · 分析范围</div>
  </div>
</template>
