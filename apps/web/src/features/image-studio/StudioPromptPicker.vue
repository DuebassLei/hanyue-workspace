<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { PROMPT_TYPE_OPTIONS } from './promptLibrary'

const props = defineProps({
  items: { type: Array, required: true }, categories: { type: Array, required: true },
  total: { type: Number, required: true }, loading: Boolean, error: { type: String, default: '' },
  keyword: { type: String, default: '' }, type: { type: String, default: '' }, category: { type: String, default: '' },
  canAppend: Boolean, readOnly: Boolean,
})
const emit = defineEmits(['close', 'apply', 'retry', 'update:keyword', 'update:type', 'update:category'])
const panel = ref(null)
const closeButton = ref(null)
let previousFocus = null
function apply(item, mode) {
  if (props.readOnly) return
  emit('apply', item, mode)
}
watch(() => props.readOnly, locked => { if (locked) emit('close') })
function onFocusIn(event) {
  if (panel.value && !panel.value.contains(event.target)) closeButton.value?.focus()
}
function onKeydown(event) {
  if (event.key === 'Escape') { event.preventDefault(); emit('close'); return }
  if (event.key !== 'Tab' || !panel.value) return
  const elements = [...panel.value.querySelectorAll('button, input, select, textarea, a[href], [tabindex]:not([tabindex="-1"])')]
    .filter(element => !element.disabled && !element.closest('[hidden], [inert]') && getComputedStyle(element).visibility !== 'hidden' && getComputedStyle(element).display !== 'none')
  const first = elements[0], last = elements[elements.length - 1]
  if (!first) { event.preventDefault(); panel.value.focus() }
  else if (event.shiftKey && (document.activeElement === first || !panel.value.contains(document.activeElement))) { event.preventDefault(); last.focus() }
  else if (!event.shiftKey && (document.activeElement === last || !panel.value.contains(document.activeElement))) { event.preventDefault(); first.focus() }
}
onMounted(() => {
  previousFocus = document.activeElement
  window.addEventListener('keydown', onKeydown)
  document.addEventListener('focusin', onFocusIn)
  closeButton.value?.focus()
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
  document.removeEventListener('focusin', onFocusIn)
  if (previousFocus?.isConnected) previousFocus.focus()
})
function typeLabel(value) { return PROMPT_TYPE_OPTIONS.find(option => option.value === value)?.label || value }
</script>

<template>
  <div class="prompt-backdrop" @click.self="emit('close')">
    <section ref="panel" class="prompt-dialog" role="dialog" aria-modal="true" aria-labelledby="prompt-picker-title" tabindex="-1">
      <header class="prompt-header">
        <div><h2 id="prompt-picker-title">提示词库</h2><p class="studio-hint">选择提示词替换或追加到当前画面描述。</p></div>
        <button ref="closeButton" type="button" class="studio-button" aria-label="关闭提示词库" @click="emit('close')">关闭</button>
      </header>
      <div class="prompt-filters">
        <label class="studio-label">关键词<input :value="keyword" maxlength="60" placeholder="标题、内容或标签" @input="emit('update:keyword', $event.target.value)"></label>
        <label class="studio-label">类型<select :value="type" @change="emit('update:type', $event.target.value)"><option v-for="option in PROMPT_TYPE_OPTIONS" :key="option.value" :value="option.value">{{ option.label }}</option></select></label>
        <label class="studio-label">分类<select :value="category" @change="emit('update:category', $event.target.value)"><option value="">全部分类</option><option v-for="item in categories" :key="item" :value="item">{{ item }}</option></select></label>
      </div>
      <div class="prompt-results">
        <p v-if="loading" class="studio-hint" role="status">提示词库加载中…</p>
        <div v-else-if="error"><p class="studio-alert" role="alert">{{ error }}</p><button type="button" class="studio-button" @click="emit('retry')">重试</button></div>
        <p v-else-if="!items.length" class="studio-hint">{{ total ? '没有匹配的提示词。' : '提示词库为空。' }}</p>
        <ul v-else class="prompt-list">
          <li v-for="item in items" :key="item.id" class="prompt-item">
            <div><strong>{{ item.title }}</strong><p class="studio-hint">{{ item.category }} · {{ typeLabel(item.promptType) }}</p><p class="prompt-content">{{ item.content }}</p></div>
            <div class="prompt-actions"><button type="button" class="studio-button" :disabled="readOnly" @click="apply(item, 'replace')">替换</button><button type="button" class="studio-button" :disabled="readOnly || !canAppend" @click="apply(item, 'append')">追加</button></div>
          </li>
        </ul>
      </div>
    </section>
  </div>
</template>

<style scoped>
.prompt-backdrop { position: fixed; inset: 0; z-index: 1000; display: grid; place-items: center; padding: 16px; background: rgb(0 0 0 / 55%); }
.prompt-dialog { width: min(760px, 100%); max-height: min(80vh, 800px); display: flex; flex-direction: column; gap: 16px; padding: 24px; overflow: auto; border: 1px solid var(--color-border-strong); border-radius: 16px; background: var(--color-surface); color: var(--color-text-primary); box-shadow: var(--shadow-lg); }
.prompt-header { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; }
.prompt-header h2 { margin: 0 0 6px; font-size: 20px; }
.prompt-filters { display: grid; grid-template-columns: 2fr 1fr 1fr; gap: 12px; }
.prompt-results { min-height: 100px; overflow: auto; }
.prompt-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 10px; }
.prompt-item { display: flex; justify-content: space-between; gap: 16px; padding: 14px; border: 1px solid var(--color-border); border-radius: 10px; }
.prompt-content { white-space: pre-wrap; overflow-wrap: anywhere; margin: 8px 0 0; }
.prompt-actions { display: flex; gap: 8px; align-items: flex-start; flex-shrink: 0; }
@media (max-width: 600px) { .prompt-dialog { padding: 16px; } .prompt-filters { grid-template-columns: 1fr; } .prompt-item { flex-direction: column; } }
</style>
