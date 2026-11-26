<script setup>
import { computed, reactive, watch } from 'vue'
import { api } from '../../api/client'
import { pageOverrideValue } from './pageOverrides'
import StudioCatalogBrowser from './StudioCatalogBrowser.vue'
const props = defineProps({ catalogs: { type: Object, required: true }, selections: { type: Object, required: true }, overrides: { type: Object, required: true }, server: { type: Boolean, default: false } })
const emit = defineEmits(['select', 'override'])
const groups = [
  ['pose', '基础姿势'], ['clothes', '服装'], ['portrait', '人像'], ['style', '主体画风'],
  ['sceneStyle', '场景画风'], ['color', '主题色'], ['layout', '版式'],
]
const searches = reactive({})
const serverItems = reactive({})
const retained = reactive({})
const resolved = reactive({})
let lookupEpoch = 0
watch(() => JSON.stringify([props.server, props.selections, props.overrides]), async () => {
  const epoch = ++lookupEpoch
  if (!props.server) return
  const pairs = groups.flatMap(([kind]) => [props.selections[kind], props.overrides[kind]].filter(value => value?.catalogId).map(value => ({ kind, ...value })))
  const results = await Promise.all(pairs.map(async ({ kind, catalogId, prompt }) => {
    try {
      const item = await api.get(`/ai/image-studio/catalog/item?kind=${encodeURIComponent(kind)}&id=${encodeURIComponent(catalogId)}`)
      return item.id === catalogId && item.prompt === prompt ? { kind, item } : null
    } catch { return null }
  }))
  if (epoch !== lookupEpoch) return
  for (const [kind] of groups) resolved[kind] = results.filter(result => result?.kind === kind).map(result => result.item)
}, { immediate: true })
function matchesSelection(item, selection) {
  return !!selection && item.prompt === selection.prompt && (!selection.catalogId || item.id === selection.catalogId)
}
function isSelected(kind, item) {
  return matchesSelection(item, props.selections[kind]) || matchesSelection(item, props.overrides[kind])
}
function catalogItems(kind) {
  if (!props.server) return props.catalogs[kind] || []
  const items = serverItems[kind] || []
  const extra = [...(retained[kind] || []), ...(resolved[kind] || [])].filter(item => isSelected(kind, item) && !items.some(row => row.id === item.id))
  return [...extra.filter((item, index) => extra.findIndex(row => row.id === item.id) === index), ...items]
}
function receiveItems(kind, items) {
  const old = catalogItems(kind)
  retained[kind] = old.filter(item => isSelected(kind, item))
  serverItems[kind] = items
}
const filteredChoices = computed(() => Object.fromEntries(groups.map(([kind]) => {
  const query = props.server ? '' : (searches[kind] || '').trim().toLocaleLowerCase()
  const choices = catalogItems(kind)
  return [kind, choices.filter(item => !query || (item.name || '').toLocaleLowerCase().includes(query))]
})))
function visibleChoices(kind, selected) {
  const matches = filteredChoices.value[kind]
  const current = catalogItems(kind).find(item => item.id === selected)
  return current && !matches.some(item => item.id === current.id) ? [current, ...matches] : matches
}
function choose(kind, event) {
  const item = catalogItems(kind).find((row) => row.id === event.target.value)
  emit('select', kind, item ? { prompt: item.prompt, catalogId: item.id } : null)
}
function chooseOverride(kind, event) {
  const value = event.target.value
  if (value === 'inherit') return emit('override', kind, undefined)
  if (value === 'disabled') return emit('override', kind, null)
  const item = catalogItems(kind).find(row => row.id === value)
  if (item) emit('override', kind, { prompt: item.prompt, catalogId: item.id })
}
function defaultChoice(kind) {
  if (!props.selections[kind]) return ''
  return catalogItems(kind).find(item => matchesSelection(item, props.selections[kind]))?.id || '__custom__'
}
function overrideChoice(kind) {
  const mode = pageOverrideValue(props.overrides, kind)
  if (mode !== 'custom') return mode
  return catalogItems(kind).find(item => matchesSelection(item, props.overrides[kind]))?.id || '__custom__'
}
</script>

<template>
  <div class="selections">
    <div v-for="[kind, label] in groups" :key="kind" class="field">
      <StudioCatalogBrowser v-if="server" :kind="kind" :label="label" @items="receiveItems(kind, $event)" />
      <label v-else>
        <span>{{ label }} · 搜索选项</span>
        <input v-model="searches[kind]" type="search" placeholder="搜索选项名称">
      </label>
      <label>
      <span>{{ label }} · 默认</span>
      <select :value="defaultChoice(kind)" @change="choose(kind, $event)">
        <option value="">不指定</option>
        <option v-if="defaultChoice(kind) === '__custom__'" value="__custom__" disabled>自定义描述</option>
        <option v-for="item in visibleChoices(kind, defaultChoice(kind))" :key="item.id" :value="item.id">{{ item.name }}</option>
      </select>
      </label>
      <label>
      <span>{{ label }} · 本页</span>
      <select :value="overrideChoice(kind)" @change="chooseOverride(kind, $event)">
        <option value="inherit">沿用默认</option>
        <option value="disabled">本页不使用</option>
        <option v-if="overrideChoice(kind) === '__custom__'" value="__custom__" disabled>自定义描述</option>
        <option v-for="item in visibleChoices(kind, overrideChoice(kind))" :key="item.id" :value="item.id">{{ item.name }}</option>
      </select>
      </label>
    </div>
  </div>
</template>

<style scoped>
.selections{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}.field{display:grid;gap:5px;color:var(--color-text-secondary);font-size:13px}.field label{display:grid;gap:5px}.field select,.field input{width:100%;min-width:0;padding:9px;border:1px solid var(--color-border);border-radius:7px;background:var(--color-surface);color:var(--color-text-primary)}@media(max-width:600px){.selections{grid-template-columns:1fr}}
</style>
