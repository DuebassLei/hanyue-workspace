<script setup>
import { onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { api, fetchBlobUrl } from '../../api/client'

const props = defineProps({
  modelId: { type: String, default: '' },
  subject: { type: String, default: '' },
  // 项目加载/提交期间主工作台会锁编辑，弹层在选择器之外渲染，必须自己再挡一次，
  // 否则加载期间选的风格会 makeDirty，并被随后的新项目静默覆盖或写进旧项目草稿。
  readOnly: { type: Boolean, default: false },
})
const emit = defineEmits(['close', 'select'])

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
const keyword = ref('')
const group = ref('')
const groups = ref([])
const items = shallowRef([])
const total = ref(0)
const page = ref(1)
const pages = ref(0)
const loading = ref(false)
const error = ref('')
const thumbs = shallowRef(new Map())
const colors = ref([])
const colorId = ref('')
const accentColorId = ref('')
const selected = shallowRef(null)
const composed = shallowRef(null)
const composedTheme = ref('')
const composedModelId = ref('')
const composing = ref(false)
const composeError = ref('')
const confirmError = ref('')
let composeSeq = 0
let stylesSeq = 0
let disposed = false
const objectUrls = []

function onKeydown(event) {
  if (event.key === 'Escape') emit('close')
  if (event.key !== 'Tab' || !panel.value) return
  const elements = focusableElements()
  const first = elements[0], last = elements[elements.length - 1]
  if (!first) { event.preventDefault(); panel.value.focus() }
  else if (event.shiftKey && (document.activeElement === first || !panel.value.contains(document.activeElement))) { event.preventDefault(); last.focus() }
  else if (!event.shiftKey && (document.activeElement === last || !panel.value.contains(document.activeElement))) { event.preventDefault(); first.focus() }
}
onMounted(async () => {
  previousFocus = document.activeElement
  window.addEventListener('keydown', onKeydown)
  document.addEventListener('focusin', onFocusIn)
  closeButton.value?.focus()
  await Promise.all([loadStyles(true), loadColors()])
})
onBeforeUnmount(() => {
  disposed = true
  window.removeEventListener('keydown', onKeydown)
  document.removeEventListener('focusin', onFocusIn)
  composeSeq++
  stylesSeq++
  objectUrls.forEach(url => URL.revokeObjectURL(url))
  if (previousFocus?.isConnected) previousFocus.focus()
})

async function loadColors() {
  try { colors.value = await api.get('/handdraw/colors') }
  catch (err) { confirmError.value = `主题色加载失败：${err.message}` }
}
async function loadStyles(reset = false) {
  if (reset) page.value = 1
  const seq = ++stylesSeq
  loading.value = true; error.value = ''
  try {
    const params = new URLSearchParams({ page: String(page.value), pageSize: '12' })
    if (keyword.value.trim()) params.set('q', keyword.value.trim())
    if (group.value) params.set('group', group.value)
    if (props.modelId) params.set('modelId', props.modelId)
    const data = await api.get(`/handdraw/styles?${params}`)
    if (seq !== stylesSeq) return
    items.value = data.items || []
    groups.value = data.groups || []
    total.value = data.total || 0
    pages.value = data.pages || 0
    await loadThumbs(data.items || [], seq)
  } catch (err) { if (seq === stylesSeq) error.value = `手绘风格加载失败：${err.message}` }
  finally { if (seq === stylesSeq) loading.value = false }
}
async function loadThumbs(styleItems, seq) {
  await Promise.all(styleItems.filter(item => item.referenceAvailable).map(async (item) => {
    if (thumbs.value.has(item.number)) return
    try {
      const url = await fetchBlobUrl(`/handdraw/styles/${item.number}/reference`)
      if (disposed || seq !== stylesSeq || thumbs.value.has(item.number)) {
        URL.revokeObjectURL(url)
        return
      }
      objectUrls.push(url)
      thumbs.value = new Map(thumbs.value).set(item.number, url)
    } catch (err) { /* 缩略图缺失不影响按文字风格选择 */ }
  }))
}
function thumb(number) { return thumbs.value.get(number) || '' }
function goPage(offset) {
  const target = page.value + offset
  if (target < 1 || (pages.value && target > pages.value)) return
  page.value = target; loadStyles()
}
function themeText() { return (props.subject || '').trim() || '自由创作' }
async function choose(item) {
  if (props.readOnly) return
  selected.value = item; composed.value = null; composeError.value = ''
  const seq = ++composeSeq
  composing.value = true
  const theme = themeText()
  const modelId = props.modelId || '__env__'
  try {
    const result = await api.post('/handdraw/compose', {
      styleNumber: item.number,
      theme,
      colorId: colorId.value || null,
      accentColorId: accentColorId.value || null,
      modelId: props.modelId || undefined,
    })
    if (seq !== composeSeq || modelId !== (props.modelId || '__env__')) return
    composed.value = result
    composedTheme.value = theme
    composedModelId.value = modelId
  } catch (err) { if (seq === composeSeq) composeError.value = err.message }
  finally { if (seq === composeSeq) composing.value = false }
}
watch([colorId, accentColorId, () => props.modelId], () => { if (selected.value) choose(selected.value) }, { flush: 'sync' })

function confirm() {
  if (props.readOnly || !composed.value || composedModelId.value !== (props.modelId || '__env__')) return
  emit('select', {
    modelId: composedModelId.value,
    styleNumber: composed.value.style.number,
    styleName: composed.value.style.generationName,
    promptZh: composed.value.promptZh,
    needReference: Boolean(composed.value.needReference),
    referenceAvailable: Boolean(composed.value.referenceAvailable),
    themeSnapshot: composedTheme.value,
    colorId: colorId.value || '',
    accentColorId: accentColorId.value || '',
  })
}
</script>

<template>
  <div class="overlay" @click.self="emit('close')">
    <div ref="panel" class="panel" role="dialog" aria-modal="true" aria-label="选择手绘风格" tabindex="-1">
      <header>
        <div><h3>手绘风格库</h3><p class="hint">风格来自内置手绘风格库，导出时请保留原作者署名（{{ total }} 个风格）。</p></div>
        <button ref="closeButton" type="button" @click="emit('close')">关闭</button>
      </header>
      <div class="filters">
        <label>关键词<input v-model="keyword" maxlength="60" placeholder="风格名、作者或编号" @keyup.enter="loadStyles(true)"></label>
        <label>分组<select v-model="group" @change="loadStyles(true)"><option value="">全部分组</option><option v-for="item in groups" :key="item.key" :value="item.key">{{ item.name || item.key }}（{{ item.count }}）</option></select></label>
        <button type="button" @click="loadStyles(true)">搜索</button>
      </div>
      <p v-if="error" class="alert" role="alert">{{ error }}</p>
      <p v-if="loading" class="hint">加载中…</p>
      <ul v-else class="styles">
        <li v-for="item in items" :key="item.number">
          <button type="button" class="style" :class="{ selected: selected?.number === item.number }" :disabled="readOnly" @click="choose(item)">
            <img v-if="thumb(item.number)" :src="thumb(item.number)" alt="" loading="lazy">
            <span v-else class="no-thumb">{{ item.referenceAvailable ? '参考图加载失败' : '无参考图' }}</span>
            <strong>{{ item.generationName }}</strong>
            <span class="hint">{{ item.number }} · {{ item.groupName }}</span>
            <span v-if="item.needReference" class="badge">需参考图</span>
          </button>
        </li>
      </ul>
      <div class="pager"><button type="button" :disabled="page <= 1 || loading" @click="goPage(-1)">上一页</button><span class="hint">{{ page }} / {{ pages || 1 }}</span><button type="button" :disabled="page >= pages || loading" @click="goPage(1)">下一页</button></div>
      <section v-if="selected" class="compose">
        <h4>{{ selected.generationName }}</h4>
        <div class="color-row">
          <label>主题色<select v-model="colorId" :disabled="readOnly"><option value="">不指定</option><option v-for="color in colors" :key="color.id" :value="color.id">{{ color.id }} · {{ color.nameZh }}</option></select></label>
          <label>点缀色<select v-model="accentColorId" :disabled="readOnly"><option value="">不指定</option><option v-for="color in colors" :key="color.id" :value="color.id">{{ color.id }} · {{ color.nameZh }}</option></select></label>
        </div>
        <p v-if="composing" class="hint">正在合成提示词…</p>
        <p v-if="composeError" class="alert" role="alert">{{ composeError }}</p>
        <template v-if="composed">
          <p class="hint">主题使用当前画面内容“{{ composedTheme }}”；提交前编辑画面内容会自动替换这里的主题句。</p>
          <p class="prompt">{{ composed.promptZh }}</p>
          <p v-if="composed.needReference && !composed.referenceAvailable" class="alert" role="alert">该风格需要参考图，但内置参考图文件缺失，提交会被拒绝。</p>
          <p v-else-if="composed.needReference" class="hint">该风格可能使用内置参考图；实际使用方式以所选模型能力和提交时的服务端预览为准。</p>
          <p v-if="confirmError" class="alert" role="alert">{{ confirmError }}</p>
          <button type="button" class="primary" :disabled="readOnly" @click="confirm">使用该风格</button>
        </template>
      </section>
    </div>
  </div>
</template>

<style scoped>
.overlay{position:fixed;inset:0;z-index:70;display:grid;place-items:center;padding:16px;background:rgba(0,0,0,.55);overflow:auto}
.panel{width:min(980px,100%);max-height:calc(100vh - 32px);overflow:auto;display:grid;gap:12px;padding:18px;border-radius:12px;background:var(--color-surface);color:var(--color-text-primary);border:1px solid var(--color-border)}
header{display:flex;justify-content:space-between;gap:12px;align-items:start}
h3,h4{margin:0}h4{font-size:14px}
.filters{display:grid;grid-template-columns:2fr 1fr auto;gap:10px;align-items:end}
label{display:grid;gap:5px;font-size:12px;color:var(--color-text-secondary)}
input,select{box-sizing:border-box;width:100%;border:1px solid var(--color-border);border-radius:7px;background:var(--color-surface);color:var(--color-text-primary);padding:8px;font:inherit}
button{border:1px solid var(--color-border);border-radius:7px;background:var(--color-surface);color:var(--color-text-primary);padding:8px 12px;cursor:pointer}
button:disabled{opacity:.5;cursor:not-allowed}
button.primary{background:var(--color-accent);color:var(--color-on-accent);border-color:var(--color-accent)}
.styles{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px;max-height:38vh;overflow:auto}
.style{display:grid;gap:5px;width:100%;text-align:left;padding:6px}
.style.selected{border-color:var(--color-accent)}
.style img,.no-thumb{width:100%;aspect-ratio:4/3;object-fit:cover;border-radius:5px;background:var(--color-bg)}
.no-thumb{display:grid;place-items:center;font-size:11px;color:var(--color-text-muted)}
.badge{justify-self:start;font-size:11px;border:1px solid var(--color-border);border-radius:999px;padding:1px 7px}
.pager{display:flex;gap:10px;align-items:center;justify-content:center}
.compose{display:grid;gap:8px;border-top:1px solid var(--color-border);padding-top:12px}
.color-row{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.prompt{white-space:pre-wrap;overflow-wrap:anywhere;background:var(--color-bg);border:1px solid var(--color-border);border-radius:8px;padding:10px;max-height:22vh;overflow:auto}
.alert{padding:10px;border:1px solid var(--color-border);border-radius:8px}
.hint{font-size:12px;color:var(--color-text-muted);margin:0}
@media(max-width:760px){.filters,.color-row{grid-template-columns:1fr}.styles{grid-template-columns:repeat(auto-fill,minmax(130px,1fr))}}
</style>
