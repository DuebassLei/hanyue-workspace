<script setup>
import { onMounted, ref } from 'vue'
import { api } from '../../api/client'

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
onMounted(() => load(true))
</script>

<template>
  <section class="history" aria-label="历史生图任务">
    <header class="history-header">
      <h3>历史生图任务</h3>
      <button type="button" :disabled="loading" @click="load(true)">刷新</button>
    </header>
    <div class="results" aria-label="任务类型"><button type="button" :disabled="loading || category === 'generation'" @click="switchCategory('generation')">生图任务</button><button type="button" :disabled="loading || category === 'processing'" @click="switchCategory('processing')">旧版图片处理任务</button></div>
    <p class="hint">生图任务展示提交时保存的提示词；旧版图片处理任务未记录生图提示词。素材详情可能已被修改。</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="loaded && !jobs.length">当前已加载的任务中没有生图记录<span v-if="cursor">，可继续加载更早记录</span>。</p>
    <ol class="history-list">
      <li v-for="job in jobs" :key="job.id" class="history-item">
        <strong>{{ job.status }}</strong> · {{ job.operation || '生图' }} · {{ job.createdAt || '时间未知' }} · {{ job.id }}
        <p v-if="job.errorCode || job.errorMessage">错误：{{ job.errorCode }} {{ job.errorMessage }}</p>
        <p class="prompt">任务提交提示词快照：{{ job.prompt || '历史记录无可用提示词快照' }}</p>
        <div v-if="job.results.length" class="results">
          <template v-for="result in job.results" :key="result.id">
            <button v-if="result.asset" type="button" @click="emit('preview', result.asset)">查看结果：{{ result.asset.originalName || result.id }}</button>
            <span v-else>结果 {{ result.id }} 不可用，可能已删除或无权访问。</span>
          </template>
        </div>
        <p v-else>暂无结果素材。</p>
      </li>
    </ol>
    <button v-if="cursor" type="button" :disabled="loading" @click="load()">{{ loading ? '加载中…' : '加载更早任务' }}</button>
    <p v-else-if="loading">加载中…</p>
  </section>
</template>

<style scoped>
.history { padding: 1rem; border: 1px solid var(--border, #ddd); border-radius: 12px; }
.history-header { display: flex; align-items: center; justify-content: space-between; gap: 1rem; }
.hint { color: var(--text-muted, #666); font-size: .85rem; }
.history-list { padding-left: 1.25rem; }
.history-item { padding: .75rem 0; border-bottom: 1px solid var(--border, #ddd); overflow-wrap: anywhere; }
.prompt { white-space: pre-wrap; }
.results { display: flex; flex-wrap: wrap; gap: .5rem; }
</style>
