<script setup>
import { onBeforeUnmount, reactive, watch } from 'vue'
import { api, fetchBlobUrl } from '../../api/client'
import { createCatalogBrowser } from './catalogBrowser'

const props = defineProps({ kind: { type: String, required: true }, label: { type: String, required: true } })
const emit = defineEmits(['items'])
const state = reactive({})
const browser = createCatalogBrowser({ kind: props.kind, state, get: api.get, fetchImage: fetchBlobUrl, revoke: url => URL.revokeObjectURL(url) })
let timer
watch(() => state.items, items => emit('items', items), { immediate: true })
function search(event) {
  const value = event.target.value
  clearTimeout(timer)
  timer = setTimeout(() => browser.search(value), 250)
}
browser.load()
onBeforeUnmount(() => { clearTimeout(timer); browser.dispose() })
</script>

<template>
  <div class="catalog-browser">
    <label class="search-label"><span>{{ label }} · 搜索选项</span><input type="search" maxlength="100" placeholder="搜索全部素材" @input="search"></label>
    <p v-if="state.error" role="alert">{{ state.error }} <button type="button" @click="browser.load(state.offset)">重试</button></p>
    <p v-else-if="state.loading" role="status">正在加载素材…</p>
    <p v-else-if="!state.total">没有匹配素材</p>
    <p v-if="state.notice" class="catalog-notice">{{ state.notice }}</p>
    <div v-if="state.items.some(item => item.thumbnailUrl)" class="thumbnails" aria-label="素材缩略图">
      <figure v-for="item in state.items.filter(item => item.thumbnailUrl)" :key="item.id">
        <img v-if="state.images[item.id]" :src="state.images[item.id]" :alt="item.name">
        <span v-else>{{ state.imageErrors[item.id] ? '图片加载失败' : '加载中…' }}</span>
        <figcaption>{{ item.name }}</figcaption>
      </figure>
    </div>
    <div class="pager"><button type="button" :disabled="state.loading || state.offset === 0" @click="browser.previous">上一页</button><span>{{ state.total ? state.offset + 1 : 0 }}–{{ Math.min(state.offset + state.items.length, state.total) }} / {{ state.total }}</span><button type="button" :disabled="state.loading || state.offset + state.limit >= state.total" @click="browser.next">下一页</button></div>
  </div>
</template>

<style scoped>
.catalog-browser,.search-label{display:grid;gap:6px}.search-label input{width:100%;min-width:0;padding:9px;border:1px solid var(--color-border);border-radius:7px;background:var(--color-surface);color:var(--color-text-primary)}.pager{display:flex;align-items:center;gap:8px}.pager button{cursor:pointer}.pager button:disabled{cursor:default;opacity:.5}.thumbnails{display:flex;gap:8px;overflow-x:auto}.thumbnails figure{flex:0 0 76px;margin:0;text-align:center;overflow-wrap:anywhere}.thumbnails img{width:76px;height:76px;object-fit:cover;border-radius:6px}.thumbnails span{display:grid;place-items:center;width:76px;height:76px;background:var(--color-bg);font-size:11px}
</style>
