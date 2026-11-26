<script setup>
import { shallowRef, watch } from 'vue'
import { fetchBlobUrl } from '../../api/client'

const props = defineProps({ assetId: { type: String, required: true } })
const url = shallowRef('')
const failed = shallowRef(false)
watch(() => props.assetId, (id, _, onCleanup) => {
  let cancelled = false
  url.value = ''; failed.value = false
  if (!id) { failed.value = true; return }
  fetchBlobUrl(`/assets/${encodeURIComponent(id)}/raw`).then(result => {
    if (cancelled) URL.revokeObjectURL(result)
    else url.value = result
  }).catch(() => { if (!cancelled) failed.value = true })
  onCleanup(() => { cancelled = true; if (url.value) URL.revokeObjectURL(url.value) })
}, { immediate: true })
</script>

<template>
  <span class="history-thumb">
    <img v-if="url && !failed" :src="url" alt="" loading="lazy" @error="failed = true">
    <span v-else>{{ failed ? '图片加载失败' : '图片加载中…' }}</span>
  </span>
</template>

<style scoped>
.history-thumb { display: grid; place-items: center; width: 100%; aspect-ratio: 1; overflow: hidden; border-radius: 7px; background: var(--color-surface-muted, var(--color-bg)); color: var(--color-text-muted); font-size: 12px; text-align: center; }
.history-thumb img { width: 100%; height: 100%; object-fit: cover; }
</style>
