<script setup>
import { computed, onMounted, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { api, fetchBlobUrl } from '../../api/client'
import { createCatalogBrowser } from './catalogBrowser'

const props = defineProps({ kind: { type: String, required: true }, label: { type: String, required: true }, server: Boolean, items: { type: Array, default: () => [] }, readOnly: Boolean, currentId: { type: String, default: '' } })
const emit = defineEmits(['close', 'choose'])
const panel = ref(null)
const dialog = ref(null)
const state = reactive({})
const browser = createCatalogBrowser({ kind: props.kind, state, get: api.get, fetchImage: fetchBlobUrl, revoke: url => URL.revokeObjectURL(url) })
const query = ref('')
const visibleItems = computed(() => props.server ? state.items : props.items.filter(item => `${item.name || ''} ${item.prompt || ''}`.toLowerCase().includes(query.value.trim().toLowerCase())))
let timer
let previousFocus
function search() {
  clearTimeout(timer)
  if (props.server) timer = setTimeout(() => browser.search(query.value), 250)
}
function choose(item) { if (!props.readOnly) emit('choose', item) }
// A dialog teleported from a disabled fieldset does not inherit that lock.
// Close it when the workspace becomes busy so the next Escape belongs only to the current overlay.
watch(() => props.readOnly, locked => { if (locked) emit('close') })
onMounted(() => {
  previousFocus = document.activeElement
  dialog.value.showModal()
  if (props.server) browser.load()
})
onBeforeUnmount(() => {
  clearTimeout(timer)
  browser.dispose()
  const target = previousFocus
  queueMicrotask(() => { if (target?.isConnected) target.focus() })
})
</script>

<template>
  <Teleport to="body">
    <dialog ref="dialog" class="catalog-dialog" :aria-label="`选择${label}`" @keydown.esc.stop.prevent="emit('close')" @cancel.prevent="emit('close')" @click.self="emit('close')">
      <div ref="panel" class="catalog-panel">
        <header class="catalog-header">
          <div><h2>选择{{ label }}</h2><p>选择后可在工作台查看详情；预览图仅供参考，实际生成使用文字描述。</p></div>
          <button type="button" class="close" aria-label="关闭素材选择" @click="emit('close')">×</button>
        </header>
        <div class="catalog-controls"><label class="search"><span>搜索{{ label }}</span><input v-model="query" type="search" maxlength="100" placeholder="搜索名称或描述" @input="search"></label></div>
        <p v-if="readOnly" class="state" role="status">工作台正在加载或提交，暂不能更换素材。</p>
        <p v-if="state.loading" class="state" role="status">正在加载素材…</p>
        <div v-else-if="state.error" class="state" role="alert">素材加载失败：{{ state.error }} <button type="button" @click="browser.load(state.offset)">重试</button></div>
        <template v-else>
          <p v-if="state.notice" class="state">{{ state.notice }}</p>
          <div v-if="visibleItems.length" class="catalog-grid">
            <button v-for="item in visibleItems" :key="item.id" type="button" class="catalog-card" :class="{selected: item.id === currentId}" :disabled="readOnly" :aria-pressed="item.id === currentId" @click="choose(item)">
              <div v-if="item.thumbnailUrl" class="thumb"><img v-if="state.images[item.id]" :src="state.images[item.id]" alt="" loading="lazy"><span v-else>{{ state.imageErrors[item.id] ? '预览加载失败' : '预览加载中…' }}</span></div>
              <div v-else class="text-preview"><span>文字方案</span><strong>{{ item.name }}</strong><p>{{ item.prompt || '无文字描述' }}</p></div>
              <strong>{{ item.name }}</strong><span class="description">{{ item.prompt || '无文字描述' }}</span>
            </button>
          </div>
          <p v-else class="state">{{ query ? '没有找到匹配的素材，请尝试其他关键词。' : '当前分类暂无素材。' }}</p>
        </template>
        <footer v-if="server" class="catalog-footer"><span>{{ state.total ? state.offset + 1 : 0 }}–{{ Math.min(state.offset + state.items.length, state.total) }} / {{ state.total }}</span><div><button type="button" :disabled="state.loading || state.offset === 0" @click="browser.previous">上一页</button><button type="button" :disabled="state.loading || state.offset + state.limit >= state.total" @click="browser.next">下一页</button></div></footer>
      </div>
    </dialog>
  </Teleport>
</template>

<style scoped>
.catalog-dialog { width: min(900px, calc(100% - 32px)); max-width: 900px; max-height: min(760px, calc(100dvh - 32px)); padding: 0; border: 1px solid var(--color-border-strong); border-radius: 14px; color: var(--color-text-primary); background: var(--color-surface); box-shadow: var(--shadow-lg); }
.catalog-dialog::backdrop { background: var(--color-overlay); }
.catalog-panel { display: flex; flex-direction: column; max-height: min(760px, calc(100dvh - 32px)); }
.catalog-header { display: flex; justify-content: space-between; gap: 16px; padding: 20px 20px 12px; }
.catalog-header h2 { margin: 0; font-size: 18px; }
.catalog-header p { margin: 6px 0 0; font-size: 12px; color: var(--color-text-secondary); line-height: 1.5; }
.catalog-dialog button, .catalog-dialog input { font: inherit; color: var(--color-text-primary); }
.catalog-dialog button:focus-visible, .catalog-dialog input:focus-visible { outline: 2px solid var(--color-accent); outline-offset: 2px; }
.close { align-self: start; border: 0; border-radius: 6px; background: transparent; font-size: 24px !important; cursor: pointer; }
.catalog-controls { padding: 0 20px 12px; }
.search { display: grid; gap: 5px; color: var(--color-text-secondary); font-size: 13px; }
.search input { min-height: 40px; padding: 8px 10px; border: 1px solid var(--color-border-strong); border-radius: 8px; background: var(--color-surface); }
.catalog-grid { overflow: auto; display: grid; grid-template-columns: repeat(auto-fill, minmax(142px, 1fr)); gap: 10px; align-content: start; padding: 2px 20px 16px; }
.catalog-card { display: grid; align-content: start; gap: 6px; min-width: 0; padding: 8px; border: 1px solid var(--color-border); border-radius: 8px; background: var(--color-surface); text-align: left; cursor: pointer; }
.catalog-card:hover, .catalog-card.selected { border-color: var(--color-accent); background: var(--color-accent-soft); }
.catalog-card:disabled { opacity: .6; cursor: not-allowed; }
.catalog-card strong { overflow-wrap: anywhere; font-size: 13px; }
.description { display: -webkit-box; overflow: hidden; -webkit-line-clamp: 2; -webkit-box-orient: vertical; font-size: 12px; line-height: 1.45; color: var(--color-text-secondary); overflow-wrap: anywhere; }
.thumb { display: grid; place-items: center; aspect-ratio: 1; overflow: hidden; border-radius: 5px; background: var(--color-surface-muted); color: var(--color-text-secondary); font-size: 12px; text-align: center; }
.thumb img { width: 100%; height: 100%; object-fit: cover; }
.text-preview { aspect-ratio: 1; min-width: 0; display: flex; flex-direction: column; justify-content: center; gap: 6px; padding: 12px; overflow: hidden; border-radius: 5px; background: var(--color-surface-muted); }
.text-preview span { color: var(--color-accent); font-size: 11px; }
.text-preview strong { font-size: 14px; }
.text-preview p { display: -webkit-box; overflow: hidden; -webkit-line-clamp: 3; -webkit-box-orient: vertical; margin: 0; color: var(--color-text-secondary); font-size: 12px; line-height: 1.45; overflow-wrap: anywhere; }
.state { margin: 0; padding: 12px 20px; color: var(--color-text-secondary); font-size: 13px; }
.catalog-footer { display: flex; justify-content: space-between; gap: 10px; padding: 12px 20px; border-top: 1px solid var(--color-border); color: var(--color-text-secondary); font-size: 13px; }
.catalog-footer button, .state button { margin-left: 8px; padding: 6px 10px; border: 1px solid var(--color-border-strong); border-radius: 6px; background: var(--color-surface); cursor: pointer; }
.catalog-footer button:disabled { opacity: .5; cursor: not-allowed; }
@media (max-width: 480px) { .catalog-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
</style>
