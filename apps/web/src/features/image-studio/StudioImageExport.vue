<script setup>
import { onBeforeUnmount, reactive, shallowRef, watch } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { api, fetchBlobUrl } from '../../api/client'
import { confirm } from '../../ui/feedback'
import { drawLayout } from './layoutRender.js'

const props = defineProps({ assetId: { type: String, required: true } })
let nextLayerId = 0
const layers = reactive([])
function addLayer() {
  if (layers.length >= 20) return
  layers.push({ id: nextLayerId++, text: '', position: 'bottom', color: '#ffffff', size: 5 })
}
function removeLayer(index) { layers.splice(index, 1) }
const layoutLoading = shallowRef(true)
const layoutSaving = shallowRef(false)
const layoutError = shallowRef('')
const layoutNotice = shallowRef('')
const layoutRevision = shallowRef(null)
const savedSnapshot = shallowRef(null)
const crop = shallowRef('original')
const snapshotLayers = () => layers.map(({ text, position, color, size }) => ({ text, position, color, size }))
const snapshotLayout = () => ({ layers: snapshotLayers(), crop: crop.value })
function hasUnsavedChanges() {
  return layoutSaving.value || (savedSnapshot.value !== null && savedSnapshot.value !== JSON.stringify(snapshotLayout()))
}
defineExpose({ hasUnsavedChanges })
const beforeUnload = event => {
  if (hasUnsavedChanges()) { event.preventDefault(); event.returnValue = '' }
}
window.addEventListener('beforeunload', beforeUnload)
onBeforeRouteLeave(async () => !hasUnsavedChanges() || await confirm('文字排版尚未保存，离开后修改将丢失。', '离开页面'))
let layoutEpoch = 0

watch(() => props.assetId, async id => {
  const current = ++layoutEpoch
  layers.splice(0)
  layoutRevision.value = null; savedSnapshot.value = null; crop.value = 'original'; layoutError.value = ''; layoutNotice.value = ''
  layoutLoading.value = true; layoutSaving.value = false
  try {
    const result = await api.get(`/ai/image-studio/assets/${encodeURIComponent(id)}/text-layout`)
    if (current !== layoutEpoch) return
    layoutRevision.value = result.revision
    layers.splice(0, layers.length, ...result.layers.map(layer => ({ ...layer, id: nextLayerId++ })))
    if (!layers.length && result.revision === 0) addLayer()
    crop.value = ['original', 'square', '4:5'].includes(result.crop) ? result.crop : 'original'
    savedSnapshot.value = JSON.stringify(snapshotLayout())
  } catch (err) {
    if (current === layoutEpoch) layoutError.value = `排版读取失败：${err.message}`
  } finally { if (current === layoutEpoch) layoutLoading.value = false }
}, { immediate: true })

async function saveLayout() {
  if (layoutLoading.value || layoutSaving.value || layoutRevision.value === null) return
  const current = layoutEpoch
  const snapshot = snapshotLayout()
  layoutSaving.value = true; layoutError.value = ''; layoutNotice.value = ''
  try {
    const result = await api.put(`/ai/image-studio/assets/${encodeURIComponent(props.assetId)}/text-layout`, { revision: layoutRevision.value, ...snapshot })
    if (current !== layoutEpoch) return
    layoutRevision.value = result.revision
    savedSnapshot.value = JSON.stringify(snapshot)
    layoutNotice.value = savedSnapshot.value === JSON.stringify(snapshotLayout()) ? '排版已保存。' : '提交时的排版已保存；之后的修改尚未保存。'
  } catch (err) { if (current === layoutEpoch) layoutError.value = `排版保存失败：${err.message}；当前编辑仍保留，请勿离开页面。` }
  finally { if (current === layoutEpoch) layoutSaving.value = false }
}
const canvas = shallowRef(null)
const loading = shallowRef(false)
const error = shallowRef('')
const exportError = shallowRef('')
let image = null
let objectUrl = ''
let epoch = 0

function draw() {
  if (!image || !canvas.value) return
  try { drawLayout(canvas.value, image, { crop: crop.value, layers }) }
  catch (err) { error.value = err.message || '画布绘制失败。' }
}

watch(() => props.assetId, async id => {
  const current = ++epoch
  image = null; error.value = ''; loading.value = true
  if (objectUrl) { URL.revokeObjectURL(objectUrl); objectUrl = '' }
  try {
    const url = await fetchBlobUrl(`/assets/${encodeURIComponent(id)}/raw`)
    if (current !== epoch) { URL.revokeObjectURL(url); return }
    objectUrl = url
    const loaded = new Image()
    await new Promise((resolve, reject) => { loaded.onload = resolve; loaded.onerror = () => reject(new Error('图片无法解码。')); loaded.src = url })
    if (current !== epoch) return
    if (!loaded.naturalWidth || !loaded.naturalHeight || loaded.naturalWidth > 8192 || loaded.naturalHeight > 8192 || loaded.naturalWidth * loaded.naturalHeight > 16000000) throw new Error('图片尺寸超过本地编辑限制（最长 8192 像素，最多 1600 万像素）。')
    image = loaded; draw()
  } catch (err) { if (current === epoch) error.value = err.message || '图片读取失败。' }
  finally { if (current === epoch) loading.value = false }
}, { immediate: true })
watch([layers, canvas, crop], draw, { deep: true, flush: 'post' })
onBeforeUnmount(() => { epoch++; layoutEpoch++; window.removeEventListener('beforeunload', beforeUnload); if (objectUrl) URL.revokeObjectURL(objectUrl) })

function download() {
  if (!image || !canvas.value || loading.value) return
  exportError.value = ''
  const current = epoch
  try { canvas.value.toBlob(blob => {
    if (current !== epoch) return
    if (!blob) { exportError.value = '导出失败，请重试。'; return }
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a'); link.href = url; link.download = 'image-studio-edited.png'
    document.body.appendChild(link); link.click(); link.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }, 'image/png') } catch { exportError.value = '导出失败，请重试。' }
}
</script>

<template>
  <details class="export-panel studio-disclosure">
    <summary>文字排版与下载</summary>
    <p>裁切及文字在浏览器处理，不修改原图；点击保存排版可跨设备恢复。导出的是处理后的 PNG，不是原图。</p>
    <label>居中裁切<select v-model="crop" aria-label="裁切比例" :disabled="layoutLoading || layoutRevision === null"><option value="original">原图比例</option><option value="square">方形 1:1</option><option value="4:5">竖图 4:5</option></select></label>
    <p v-if="layoutError" role="alert">{{ layoutError }}</p>
    <p v-if="layoutNotice" role="status">{{ layoutNotice }}</p>
    <p v-if="layoutLoading" role="status">正在读取排版…</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="exportError" role="alert">{{ exportError }}</p>
    <p v-if="loading" role="status">正在读取图片…</p>
    <fieldset v-for="(layer, index) in layers" :key="layer.id" :disabled="layoutLoading || layoutRevision === null">
      <legend>文字图层 {{ index + 1 }}</legend>
      <label>文字（单行，最多 120 字）<input v-model="layer.text" maxlength="120" type="text"></label>
      <label>位置<select v-model="layer.position"><option value="top">上方</option><option value="center">居中</option><option value="bottom">下方</option></select></label>
      <label>文字颜色<input v-model="layer.color" type="color"></label>
      <label>字号（图片短边百分比）<input v-model.number="layer.size" type="number" min="2" max="15" step="1"></label>
      <button type="button" @click="removeLayer(index)">删除图层</button>
    </fieldset>
    <button type="button" class="add-layer" :disabled="layoutLoading || layoutRevision === null || layers.length >= 20" @click="addLayer">添加文字图层</button>
    <button type="button" :disabled="layoutLoading || layoutSaving || layoutRevision === null" @click="saveLayout">{{ layoutSaving ? '保存中…' : '保存排版' }}</button>
    <canvas ref="canvas" class="preview" aria-label="文字叠加预览"></canvas>
    <button type="button" class="download" :disabled="loading || !!error" @click="download">下载编辑图 PNG</button>
  </details>
</template>

<style scoped>
.export-panel{margin:12px 0;padding:12px;border:1px solid var(--color-border);border-radius:8px}.export-panel label{display:block;margin:8px 0}.export-panel input,.export-panel select{margin-left:8px;max-width:220px}.preview{display:block;max-width:320px;width:100%;height:auto;margin:12px 0}
</style>
