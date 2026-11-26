<script setup>
import { shallowRef, watch } from 'vue'
import { fetchBlobUrl } from '../../api/client'

const props = defineProps({ path: { type: String, default: '' }, alt: { type: String, default: '' } })
const url = shallowRef('')
const failed = shallowRef(false)
watch(() => props.path, (path, _, onCleanup) => {
  let cancelled = false
  url.value = ''; failed.value = false
  if (typeof path !== 'string' || !/^\/ai\/image-studio\/catalog\/thumbnail\/[A-Za-z0-9_-]+$/.test(path)) return
  fetchBlobUrl(path).then(result => {
    if (cancelled) URL.revokeObjectURL(result)
    else url.value = result
  }).catch(() => { if (!cancelled) failed.value = true })
  onCleanup(() => { cancelled = true; if (url.value) URL.revokeObjectURL(url.value) })
}, { immediate: true })
</script>

<template>
  <div class="selection-thumb">
    <img v-if="url" :src="url" :alt="alt">
    <span v-else>{{ failed ? '预览加载失败' : path ? '预览加载中…' : '暂无预览图' }}</span>
  </div>
</template>

<style scoped>
.selection-thumb { display: grid; place-items: center; width: 100%; aspect-ratio: 1; overflow: hidden; border-radius: 6px; background: var(--color-surface-muted); color: var(--color-text-secondary); font-size: 12px; text-align: center; }
.selection-thumb img { display: block; width: 100%; height: 100%; object-fit: cover; }
</style>
