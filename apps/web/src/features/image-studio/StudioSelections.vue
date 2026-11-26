<script setup>
import { computed, onBeforeUnmount, shallowRef, watch } from 'vue'
import { api } from '../../api/client'
import { pageOverrideValue } from './pageOverrides'
import StudioCatalogPicker from './StudioCatalogPicker.vue'
import StudioSelectionThumbnail from './StudioSelectionThumbnail.vue'

const props = defineProps({ catalogs: { type: Object, required: true }, selections: { type: Object, required: true }, overrides: { type: Object, required: true }, server: Boolean, readOnly: Boolean })
const emit = defineEmits(['select', 'override'])
const groups = [['pose', '基础姿势'], ['clothes', '服装'], ['portrait', '人像'], ['style', '画风'], ['color', '主题色'], ['layout', '版式']]
// Historical sceneStyle remains effective on the server; expose it until explicitly cleared.
const lookupGroups = [...groups, ['sceneStyle', '旧场景画风']]
const legacySceneStyle = computed(() => effective('sceneStyle'))
const activeKind = shallowRef('')
const resolved = shallowRef({})
const resolveErrors = shallowRef({})
const activeLabel = computed(() => groups.find(([kind]) => kind === activeKind.value)?.[1] || '')
let lookupEpoch = 0
watch(() => JSON.stringify([props.server, props.catalogs, props.selections, props.overrides]), async () => {
  const epoch = ++lookupEpoch
  if (activeKind.value) activeKind.value = ''
  const selections = lookupGroups.flatMap(([kind]) => [props.selections[kind], props.overrides[kind]].filter(value => value?.catalogId).map(value => ({ kind, ...value })))
  const results = await Promise.all(selections.map(async value => {
    try {
      const item = props.server
        ? await api.get(`/ai/image-studio/catalog/item?kind=${encodeURIComponent(value.kind)}&id=${encodeURIComponent(value.catalogId)}`)
        : (props.catalogs[value.kind] || []).find(item => item.id === value.catalogId)
      if (!item || item.id !== value.catalogId || item.prompt !== value.prompt) return { key: `${value.kind}:${value.catalogId}`, error: true }
      return { key: `${value.kind}:${value.catalogId}`, item }
    } catch { return { key: `${value.kind}:${value.catalogId}`, error: true } }
  }))
  if (epoch !== lookupEpoch) return
  resolved.value = Object.fromEntries(results.filter(result => result.item).map(result => [result.key, result.item]))
  resolveErrors.value = Object.fromEntries(results.filter(result => result.error).map(result => [result.key, true]))
}, { immediate: true })
onBeforeUnmount(() => { lookupEpoch++ })
function itemFor(kind, value) {
  if (!value?.catalogId) return null
  const item = resolved.value[`${kind}:${value.catalogId}`]
  if (item?.prompt === value.prompt) return item
  return (props.catalogs[kind] || []).find(row => row.id === value.catalogId && row.prompt === value.prompt) || null
}
function displayName(kind, value) {
  if (!value) return '未指定'
  return itemFor(kind, value)?.name || (value.catalogId ? '已选素材（名称不可用）' : '自定义描述')
}
function mode(kind) { return pageOverrideValue(props.overrides, kind) }
function effective(kind) { return mode(kind) === 'inherit' ? props.selections[kind] : props.overrides[kind] }
function open(kind) { if (!props.readOnly) activeKind.value = kind }
function choose(item) {
  if (props.readOnly || !activeKind.value) return
  const value = { prompt: item.prompt, catalogId: item.id }
  resolved.value = { ...resolved.value, [`${activeKind.value}:${item.id}`]: item }
  emit('override', activeKind.value, value)
  activeKind.value = ''
}
function clear(kind) { if (!props.readOnly) emit('override', kind, null) }
function restoreDefault(kind) { if (!props.readOnly) emit('override', kind, undefined) }
</script>

<template>
  <div class="selections">
    <article v-for="[kind, label] in groups" :key="kind" class="selection-group">
      <h3>{{ label }}</h3>
      <div class="selection-row">
        <StudioSelectionThumbnail :path="itemFor(kind, effective(kind))?.thumbnailUrl || ''" />
        <div class="selection-content">
          <strong>{{ displayName(kind, effective(kind)) }}</strong>
          <p v-if="effective(kind)?.prompt" class="selection-description">{{ effective(kind).prompt }}</p>
          <p v-if="resolveErrors[`${kind}:${effective(kind)?.catalogId}`]">素材信息未能恢复，已保留原文字描述。</p>
          <div v-if="kind === 'style' && legacySceneStyle" class="legacy-style">
            <strong>历史场景画风：{{ displayName('sceneStyle', legacySceneStyle) }}</strong>
            <p>{{ legacySceneStyle.prompt }}</p>
            <p>旧项目的场景画风仍会参与生成，可清除后仅使用上方画风。</p>
            <button type="button" :disabled="readOnly" @click="clear('sceneStyle')">清除历史场景画风</button>
            <button v-if="mode('sceneStyle') !== 'inherit' && selections.sceneStyle" type="button" :disabled="readOnly" @click="restoreDefault('sceneStyle')">恢复历史场景画风默认值</button>
          </div>
          <button v-if="kind === 'style' && !legacySceneStyle && mode('sceneStyle') !== 'inherit' && selections.sceneStyle" type="button" :disabled="readOnly" @click="restoreDefault('sceneStyle')">恢复历史场景画风默认值</button>
          <div class="selection-actions">
            <button type="button" :disabled="readOnly" @click="open(kind)">{{ effective(kind) ? '更换' : '选择' }}{{ label }}</button>
            <button v-if="effective(kind)" type="button" :disabled="readOnly" @click="clear(kind)">清除</button>
            <button v-if="mode(kind) !== 'inherit' && selections[kind]" type="button" :disabled="readOnly" @click="restoreDefault(kind)">恢复项目默认</button>
          </div>
        </div>
      </div>
    </article>
    <StudioCatalogPicker v-if="activeKind" :key="activeKind" :kind="activeKind" :label="activeLabel" :server="server" :items="catalogs[activeKind] || []" :read-only="readOnly" :current-id="effective(activeKind)?.catalogId || ''" @close="activeKind = ''" @choose="choose" />
  </div>
</template>

<style scoped>
.selections { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.selection-group { min-width: 0; padding: 12px; border: 1px solid var(--color-border); border-radius: 8px; }
.selection-group h3 { margin: 0 0 10px; font-size: 14px; }
.selection-row { display: grid; grid-template-columns: 56px minmax(0, 1fr); gap: 10px; align-items: start; padding-block: 8px; }
.selection-content { display: grid; gap: 4px; min-width: 0; }
.selection-content strong { font-size: 13px; overflow-wrap: anywhere; }
.selection-content p { margin: 0; color: var(--color-text-secondary); font-size: 12px; line-height: 1.5; overflow-wrap: anywhere; }
.selection-description { display: -webkit-box; overflow: hidden; -webkit-box-orient: vertical; -webkit-line-clamp: 3; }
.selection-actions { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 4px; }
.selection-actions button, .selection-content > button, .legacy-style button { padding: 5px 8px; border: 1px solid var(--color-border-strong); border-radius: 6px; color: var(--color-text-primary); background: var(--color-surface); cursor: pointer; }
.legacy-style { display: grid; gap: 4px; padding: 8px; border: 1px solid var(--color-border); border-radius: 6px; }
.legacy-style button { justify-self: start; }
.selection-actions button:focus-visible { outline: 2px solid var(--color-accent); outline-offset: 2px; }
.selection-actions button:disabled { opacity: .6; cursor: not-allowed; }
@media (max-width: 700px) { .selections { grid-template-columns: 1fr; } }
</style>
