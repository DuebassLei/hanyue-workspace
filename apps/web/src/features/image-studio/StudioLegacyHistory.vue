<script setup>
import { onMounted, ref } from 'vue'
import { api } from '../../api/client'
import StudioHistoryThumbnail from './StudioHistoryThumbnail.vue'

const emit = defineEmits(['preview'])
const jobs = ref([])
const cursor = ref('')
const loading = ref(false)
const error = ref('')
const loaded = ref(false)
const category = ref('generation')
let refreshPending = false

function refresh() {
  if (loading.value) { refreshPending = true; return }
  return load(true)
}
defineExpose({ refresh })

async function load(reset = false) {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try {
    const next = reset ? '' : cursor.value
    const page = await api.get(`/ai/image-studio/history?category=${category.value}&limit=50${next ? `&cursor=${encodeURIComponent(next)}` : ''}`)
    const items = page.items || []
    jobs.value = reset ? items : [...jobs.value, ...items.filter(item => !jobs.value.some(old => old.id === item.id))]
    cursor.value = page.nextCursor || ''
    loaded.value = true
  } catch (err) {
    error.value = `任务加载失败：${err.message}`
  } finally {
    loading.value = false
    if (refreshPending) { refreshPending = false; void load(true) }
  }
}
function switchCategory(value) {
  if (loading.value || category.value === value) return
  category.value = value
  jobs.value = []; cursor.value = ''; loaded.value = false
  load(true)
}
const statusLabels = { queued: '等待中', running: '生成中', succeeded: '已完成', failed: '失败', cancelled: '已取消' }
function statusLabel(status) { return statusLabels[status] || status || '状态未知' }
function formatDate(value) {
  if (!value) return '时间未知'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN')
}
onMounted(() => load(true))
</script>

<template>
  <section class="history" aria-label="历史生图任务">
    <header class="history-header">
      <div><h3>历史生图任务</h3><p class="hint">回顾任务提示词与生成结果</p></div>
      <button class="history-action" type="button" :disabled="loading" @click="load(true)">刷新</button>
    </header>
    <div class="history-tabs" role="group" aria-label="任务类型">
      <button type="button" :class="{ active: category === 'generation' }" :aria-pressed="category === 'generation'" :disabled="loading" @click="switchCategory('generation')">生图任务</button>
      <button type="button" :class="{ active: category === 'processing' }" :aria-pressed="category === 'processing'" :disabled="loading" @click="switchCategory('processing')">旧版图片处理任务</button>
    </div>
    <p class="hint">生图任务展示提交时保存的提示词；旧版图片处理任务未记录生图提示词。素材详情可能已被修改。</p>
    <p v-if="error" class="history-error" role="alert">{{ error }}</p>
    <p v-if="loading" class="history-state" role="status">正在加载任务…</p>
    <p v-else-if="loaded && !jobs.length" class="history-state">当前已加载的任务中没有记录<span v-if="cursor">，可继续加载更早记录</span>。</p>
    <ol class="history-list">
      <li v-for="job in jobs" :key="job.id" class="history-item">
        <div class="job-header"><div><span class="job-status" :data-status="job.status">{{ statusLabel(job.status) }}</span><strong>{{ job.operation || '生图' }}</strong></div><time>{{ formatDate(job.createdAt) }}</time></div>
        <p class="job-id">任务 ID · {{ job.id }}</p>
        <p v-if="job.errorCode || job.errorMessage" class="history-error">错误：{{ job.errorCode }} {{ job.errorMessage }}</p>
        <div class="prompt"><span class="prompt-label">任务提交提示词快照</span><p>{{ job.prompt || '历史记录无可用提示词快照' }}</p></div>
        <div v-if="job.results?.length" class="results">
          <template v-for="result in job.results" :key="result.id">
            <button v-if="result.asset" class="result-card" type="button" :aria-label="`查看结果：${result.asset.originalName || result.id}`" @click="emit('preview', result.asset)">
              <StudioHistoryThumbnail :asset-id="result.asset.id" />
              <span class="result-name">{{ result.asset.originalName || result.id }}</span>
            </button>
            <span v-else class="result-unavailable">结果 {{ result.id }} 不可用，可能已删除或无权访问。</span>
          </template>
        </div>
        <p v-else class="hint">暂无结果素材。</p>
      </li>
    </ol>
    <button v-if="cursor" class="history-action more" type="button" :disabled="loading" @click="load()">{{ loading ? '加载中…' : '加载更早任务' }}</button>
  </section>
</template>

<style scoped>
.history { display: grid; gap: 14px; padding: 16px; border: 1px solid var(--color-border); border-radius: 12px; background: var(--color-surface); color: var(--color-text-primary); }
.history-header, .job-header { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.history-header h3 { margin: 0; font-size: 15px; }
.hint, .job-id, time { color: var(--color-text-muted); font-size: 12px; }
.hint { margin: 5px 0 0; line-height: 1.6; }
.history-tabs { display: flex; flex-wrap: wrap; gap: 6px; }
.history-tabs button, .history-action { padding: 7px 12px; border: 1px solid var(--color-border); border-radius: 7px; background: var(--color-surface); color: var(--color-text-secondary); cursor: pointer; }
.history-tabs button.active { border-color: var(--color-accent); color: var(--color-accent); }
button:disabled { cursor: wait; opacity: .6; }
button:focus-visible { outline: 2px solid var(--color-accent); outline-offset: 2px; }
.history-list { display: grid; gap: 10px; list-style: none; margin: 0; padding: 0; }
.history-item { padding: 14px; border: 1px solid var(--color-border); border-radius: 10px; overflow-wrap: anywhere; }
.job-header > div { display: flex; align-items: center; gap: 8px; }
.job-header strong { font-size: 13px; }
.job-status { padding: 3px 8px; border-radius: 99px; background: var(--color-surface-muted, var(--color-bg)); color: var(--color-text-secondary); font-size: 12px; }
.job-status[data-status="succeeded"] { color: var(--color-accent); }
.job-id { margin: 8px 0; }
.prompt { padding: 10px; border-radius: 7px; background: var(--color-surface-muted, var(--color-bg)); font-size: 13px; }
.prompt-label { color: var(--color-text-muted); font-size: 12px; }
.prompt p { margin: 5px 0 0; white-space: pre-wrap; line-height: 1.6; }
.results { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 12px; }
.result-card { display: grid; gap: 6px; width: 124px; padding: 6px; border: 1px solid var(--color-border); border-radius: 9px; background: var(--color-surface); color: var(--color-text-primary); text-align: left; cursor: pointer; }
.result-card:hover { border-color: var(--color-accent); }
.result-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 12px; }
.result-unavailable, .history-state { color: var(--color-text-muted); font-size: 13px; }
.history-error { color: var(--color-error, #c0392b); font-size: 13px; }
.more { justify-self: center; }
@media (max-width: 480px) { .history { padding: 12px; } .job-header { align-items: flex-start; flex-direction: column; gap: 6px; } }
</style>
