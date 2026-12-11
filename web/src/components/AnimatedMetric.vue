<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
const props = withDefaults(defineProps<{ value: number; precision?: number }>(), { precision: 1 })
const current = ref(props.value)
let frame = 0
const label = computed(() => current.value.toLocaleString('zh-CN', { maximumFractionDigits: props.precision }))
watch(() => props.value, (target) => {
  cancelAnimationFrame(frame)
  if (!Number.isFinite(target)) return
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) { current.value = target; return }
  const start = current.value
  const begin = performance.now()
  function tick(now: number) {
    const progress = Math.min((now - begin) / 700, 1)
    current.value = start + (target - start) * (1 - (1 - progress) ** 3)
    if (progress < 1) frame = requestAnimationFrame(tick)
  }
  frame = requestAnimationFrame(tick)
})
onBeforeUnmount(() => cancelAnimationFrame(frame))
</script>
<template><span :aria-label="value.toLocaleString('zh-CN', { maximumFractionDigits: precision })">{{ label }}</span></template>
