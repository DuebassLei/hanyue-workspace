<script setup>
import { onBeforeUnmount, reactive, ref, watch } from 'vue'
import { api, fetchBlobUrl } from '../../api/client'
import { createCatalogBrowser } from './catalogBrowser'

const props = defineProps({ kind: { type: String, required: true } })
const state = reactive({})
const query = ref('')
let browser, timer
watch(() => props.kind, kind => {
  clearTimeout(timer)
  browser?.dispose()
  query.value = ''
  browser = createCatalogBrowser({ kind, state, get: api.get, fetchImage: fetchBlobUrl, revoke: url => URL.revokeObjectURL(url) })
  browser.load()
}, { immediate: true })
function search() { clearTimeout(timer); timer = setTimeout(() => browser.search(query.value), 250) }
onBeforeUnmount(() => { clearTimeout(timer); browser?.dispose() })
</script>

<template>
  <section class="catalog" aria-label="参考素材列表">
    <label class="search">搜索素材<input v-model="query" type="search" maxlength="100" placeholder="搜索名称或描述" @input="search"></label>
    <p v-if="state.notice" class="notice">{{ state.notice }}</p>
    <p v-if="state.loading" role="status">正在加载素材…</p>
    <p v-else-if="state.error" role="alert">加载失败：{{ state.error }} <button type="button" @click="browser.load(state.offset)">重试</button></p>
    <div v-else-if="state.items.length" class="grid">
      <article v-for="item in state.items" :key="item.id" class="card">
        <div class="thumb"><img v-if="state.images[item.id]" :src="state.images[item.id]" alt="" loading="lazy"><span v-else-if="item.thumbnailUrl">{{ state.imageErrors[item.id] ? '预览加载失败' : '预览加载中…' }}</span><div v-else class="text-preview"><small>文字方案</small><strong>{{ item.name }}</strong><p>{{ item.prompt || '暂无文字描述' }}</p></div></div>
        <div class="body"><strong>{{ item.name }}</strong><p>{{ item.prompt || '暂无文字描述' }}</p></div>
      </article>
    </div>
    <p v-else>{{ query ? '没有找到匹配的素材。' : '当前分类暂无素材。' }}</p>
    <footer><span>{{ state.total ? state.offset + 1 : 0 }}–{{ Math.min(state.offset + state.items.length, state.total) }} / {{ state.total }}</span><div><button type="button" :disabled="state.loading || !state.offset" @click="browser.previous">上一页</button><button type="button" :disabled="state.loading || state.offset + state.limit >= state.total" @click="browser.next">下一页</button></div></footer>
  </section>
</template>

<style scoped>
.catalog { display:grid; gap:16px; } .search { display:grid; gap:6px; max-width:420px; font-size:13px; color:var(--color-text-secondary); }
input, button { font:inherit; color:var(--color-text-primary); background:var(--color-surface); border:1px solid var(--color-border-strong); border-radius:8px; padding:9px 12px; }
button { cursor:pointer; } button:disabled { opacity:.5; cursor:not-allowed; } :is(button,input):focus-visible { outline:2px solid var(--color-accent); outline-offset:2px; }
.notice { margin:0; color:var(--color-text-secondary); font-size:12px; line-height:1.6; }
.grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(180px,1fr)); gap:14px; } .card { min-width:0; overflow:hidden; border:1px solid var(--color-border); border-radius:12px; background:var(--color-surface); }
.thumb { aspect-ratio:1; display:grid; place-items:center; background:var(--color-surface-muted); color:var(--color-text-secondary); font-size:13px; } .thumb img { width:100%; height:100%; object-fit:cover; }
.text-preview { display:grid; gap:8px; padding:16px; text-align:left; } .text-preview small { color:var(--color-accent); } .text-preview strong { color:var(--color-text-primary); overflow-wrap:anywhere; } .text-preview p { display:-webkit-box; -webkit-line-clamp:4; -webkit-box-orient:vertical; overflow:hidden; margin:0; line-height:1.5; overflow-wrap:anywhere; }
.body { padding:12px; } .body strong { overflow-wrap:anywhere; } .body p { display:-webkit-box; -webkit-line-clamp:3; -webkit-box-orient:vertical; overflow:hidden; overflow-wrap:anywhere; color:var(--color-text-secondary); font-size:12px; line-height:1.5; margin:7px 0 0; }
footer { display:flex; justify-content:space-between; align-items:center; gap:12px; color:var(--color-text-secondary); font-size:13px; } footer button + button { margin-left:8px; }
@media(max-width:480px) { .grid { grid-template-columns:repeat(2,minmax(0,1fr)); gap:10px; } }
</style>
