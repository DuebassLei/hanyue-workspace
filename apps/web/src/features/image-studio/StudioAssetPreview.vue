<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { api, downloadAuthenticated } from '../../api/client'
import { assetSummary } from './assetGallery'

const props = defineProps({ asset: { type: Object, required: true }, readOnly: { type: Boolean, default: false } })
const emit = defineEmits(['close', 'apply', 'saved'])

const closeButton = ref(null)
const panel = ref(null)
let previousFocus = null

function focusableElements() {
  return [...panel.value.querySelectorAll('a[href], button, input, select, textarea, [tabindex]:not([tabindex="-1"])')]
    .filter(element => !element.disabled && !element.closest('[hidden], [inert]') && getComputedStyle(element).visibility !== 'hidden' && getComputedStyle(element).display !== 'none')
}
function onFocusIn(event) {
  if (panel.value && !panel.value.contains(event.target)) closeButton.value?.focus()
}
const downloading = ref(false)
const interrogating = ref(false)
const interrogateText = ref('')
const interrogateError = ref('')
const actionError = ref('')
const copied = ref('')
const currentPrompt = ref(props.asset.prompt ?? null)
const savingPrompt = ref(false)
const saveNotice = ref('')
const saveError = ref('')

function onKeydown(event) {
  if (event.key === 'Escape') emit('close')
  if (event.key !== 'Tab' || !panel.value) return
  const elements = focusableElements()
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

function fileName() {
  const original = props.asset.originalName || 'image.png'
  return original.includes('.') ? original : `${original}.png`
}
async function download() {
  if (downloading.value) return
  downloading.value = true; actionError.value = ''
  try { await downloadAuthenticated(`/assets/${encodeURIComponent(props.asset.id)}/raw`, fileName()) }
  catch (err) { actionError.value = `下载失败：${err.message || '请稍后重试'}` }
  finally { downloading.value = false }
}
async function interrogate() {
  if (props.readOnly || interrogating.value || savingPrompt.value) return
  interrogating.value = true; interrogateError.value = ''; interrogateText.value = ''; saveNotice.value = ''; saveError.value = ''
  try {
    const result = await api.post('/ai/image-interrogate', { assetId: props.asset.id, saveToAsset: false })
    interrogateText.value = result.prompt || ''
    if (!interrogateText.value) interrogateError.value = '反推结果为空，请稍后重试。'
  } catch (err) { interrogateError.value = err.message || '反推失败，请检查文本模型是否已配置' }
  finally { interrogating.value = false }
}
async function saveInterrogation() {
  if (props.readOnly || savingPrompt.value || !interrogateText.value) return
  savingPrompt.value = true; saveError.value = ''; saveNotice.value = ''
  try {
    const result = await api.put(`/ai/image-studio/assets/${encodeURIComponent(props.asset.id)}/interrogation`, {
      prompt: interrogateText.value, expectedPrompt: currentPrompt.value,
    })
    currentPrompt.value = result.prompt
    emit('saved', { assetId: props.asset.id, prompt: result.prompt })
    saveNotice.value = '已保存到素材提示词。'
  } catch (err) {
    saveError.value = err.message || '保存失败，请稍后重试。'
  } finally { savingPrompt.value = false }
}
async function copy(text) {
  if (!text) return
  try {
    await navigator.clipboard.writeText(text)
    copied.value = text
    setTimeout(() => { if (copied.value === text) copied.value = '' }, 2000)
  } catch (err) {
    actionError.value = '浏览器不允许写入剪贴板，请手动选择文本复制。'
  }
}
</script>

<template>
  <div class="overlay" @click.self="emit('close')">
    <div ref="panel" class="panel" role="dialog" aria-modal="true" aria-label="生成结果详情" tabindex="-1">
      <header><h3>{{ asset.originalName || '生成结果' }}</h3><button ref="closeButton" type="button" class="close" aria-label="关闭详情" @click="emit('close')">关闭</button></header>
      <img v-if="asset.url" :src="asset.url" :alt="asset.originalName || '生成结果'" class="preview">
      <p class="hint">{{ assetSummary(asset) }}</p>
      <p v-if="actionError" class="alert" role="alert">{{ actionError }}</p>
      <div class="buttons"><button type="button" :disabled="downloading" @click="download">{{ downloading ? '下载中…' : '下载原图' }}</button></div>
      <section v-if="currentPrompt">
        <h4>素材提示词</h4>
        <p class="prompt">{{ currentPrompt }}</p>
        <button type="button" @click="copy(currentPrompt)">{{ copied === currentPrompt ? '已复制' : '复制提示词' }}</button>
      </section>
      <section>
        <h4>反推提示词</h4>
        <p class="hint">调用已配置的视觉文本模型描述这张图，可能产生费用。反推不会自动修改素材；点击保存会替换素材现有提示词。</p>
        <div class="buttons"><button type="button" :disabled="readOnly || interrogating || savingPrompt || !asset.id" @click="interrogate">{{ interrogating ? '反推中…' : '反推提示词' }}</button></div>
        <p v-if="interrogateError" class="alert" role="alert">{{ interrogateError }}</p>
        <template v-if="interrogateText">
          <p class="prompt">{{ interrogateText }}</p>
          <button type="button" :disabled="readOnly || savingPrompt" @click="saveInterrogation">{{ savingPrompt ? '保存中…' : '保存为素材提示词（替换现有提示词）' }}</button>
          <p v-if="saveError" class="alert" role="alert">{{ saveError }}</p>
          <p v-if="saveNotice" role="status">{{ saveNotice }}</p>
          <div class="buttons"><button type="button" @click="copy(interrogateText)">{{ copied === interrogateText ? '已复制' : '复制反推结果' }}</button><button type="button" :disabled="readOnly" @click="emit('apply', { text: interrogateText, mode: 'replace' })">替换画面内容</button><button type="button" :disabled="readOnly" @click="emit('apply', { text: interrogateText, mode: 'append' })">追加到画面内容</button></div>
        </template>
      </section>
    </div>
  </div>
</template>

<style scoped>
.overlay{position:fixed;inset:0;z-index:60;display:grid;place-items:center;padding:16px;background:rgba(0,0,0,.55);overflow:auto}
.panel{width:min(880px,100%);max-height:calc(100vh - 32px);overflow:auto;display:grid;gap:12px;padding:18px;border-radius:12px;background:var(--color-surface);color:var(--color-text-primary);border:1px solid var(--color-border)}
header{display:flex;align-items:center;justify-content:space-between;gap:10px}
h3,h4{margin:0}h4{font-size:14px;margin-bottom:6px}
.preview{width:100%;max-height:52vh;object-fit:contain;border-radius:8px;background:var(--color-bg)}
.prompt{white-space:pre-wrap;overflow-wrap:anywhere;background:var(--color-bg);border:1px solid var(--color-border);border-radius:8px;padding:10px;margin:6px 0}
.buttons{display:flex;gap:8px;flex-wrap:wrap}
button{border:1px solid var(--color-border);border-radius:7px;background:var(--color-surface);color:var(--color-text-primary);padding:8px 13px;cursor:pointer}
button:disabled{opacity:.5;cursor:not-allowed}
.alert{padding:10px;border:1px solid var(--color-border);border-radius:8px}
.hint{font-size:12px;color:var(--color-text-muted)}
</style>
