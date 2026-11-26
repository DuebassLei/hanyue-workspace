<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { NButton, NInput, NModal, NSelect } from 'naive-ui'
import { api } from '../../api/client'
import TopicIdeaForm from './TopicIdeaForm.vue'
import TopicIdeaList from './TopicIdeaList.vue'

const items = ref([])
const loading = ref(true)
const loadingMore = ref(false)
const nextCursor = ref('')
const saving = ref(false)
const busyId = ref('')
const error = ref('')
const query = ref('')
const track = ref('')
const status = ref('')
const favoritesOnly = ref(false)
const editing = ref(null)
const formOpen = ref(false)
const tracks = ref([])
let listRequestId = 0

const trackOptions = computed(() => [
  { label: '全部赛道', value: '' },
  ...tracks.value.map((value) => ({ label: value, value })),
])
const statusOptions = [
  { label: '全部进度', value: '' },
  { label: '新选题', value: 'new' },
  { label: '调研中', value: 'developing' },
  { label: '准备创作', value: 'ready' },
  { label: '已归档', value: 'archived' },
]
const visibleItems = computed(() => {
  const needle = query.value.trim().toLocaleLowerCase()
  return items.value
    .filter((item) => !favoritesOnly.value || item.favorite)
    .filter((item) => !track.value || item.track === track.value)
    .filter((item) => !status.value || item.status === status.value)
    .filter((item) => !needle || [item.title, item.summary, item.track, ...(item.tags || [])].filter(Boolean).join(' ').toLocaleLowerCase().includes(needle))
    .sort((a, b) => Number(Boolean(b.favorite)) - Number(Boolean(a.favorite)) || String(b.updatedAt || '').localeCompare(String(a.updatedAt || '')))
})

function listPath(cursor = '') {
  const params = new URLSearchParams({ limit: '50' })
  if (query.value.trim()) params.set('q', query.value.trim())
  if (track.value) params.set('track', track.value)
  if (status.value) params.set('status', status.value)
  if (favoritesOnly.value) params.set('favorite', 'true')
  if (cursor) params.set('cursor', cursor)
  return `/topic-ideas?${params}`
}

async function loadIdeas() {
  const requestId = ++listRequestId
  loading.value = true
  error.value = ''
  nextCursor.value = ''
  try {
    const page = await api.getPage(listPath())
    if (requestId !== listRequestId) return
    items.value = Array.isArray(page?.data?.items) ? page.data.items : []
    tracks.value = [...new Set([...tracks.value, ...items.value.map((item) => item.track).filter(Boolean)])].sort()
    nextCursor.value = page?.nextCursor || ''
  } catch (err) {
    if (requestId === listRequestId) error.value = err.message || '选题加载失败'
  } finally {
    if (requestId === listRequestId) loading.value = false
  }
}

async function loadMore() {
  if (loading.value || loadingMore.value || !nextCursor.value) return
  const requestId = listRequestId
  const cursor = nextCursor.value
  loadingMore.value = true
  error.value = ''
  try {
    const page = await api.getPage(listPath(cursor))
    if (requestId !== listRequestId) return
    const more = Array.isArray(page?.data?.items) ? page.data.items : []
    const seen = new Set(items.value.map((item) => item.id))
    items.value = [...items.value, ...more.filter((item) => !seen.has(item.id))]
    tracks.value = [...new Set([...tracks.value, ...more.map((item) => item.track).filter(Boolean)])].sort()
    nextCursor.value = page?.nextCursor || ''
  } catch (err) {
    if (requestId === listRequestId) error.value = `加载更多失败：${err.message}`
  } finally {
    loadingMore.value = false
  }
}

function openCreate() {
  editing.value = null
  formOpen.value = true
}
function openEdit(item) {
  editing.value = item
  formOpen.value = true
}
function closeForm() {
  if (saving.value) return
  formOpen.value = false
  editing.value = null
}

async function saveIdea(payload) {
  if (saving.value) return
  saving.value = true
  error.value = ''
  try {
    if (editing.value) await api.patch(`/topic-ideas/${encodeURIComponent(editing.value.id)}`, payload)
    else await api.post('/topic-ideas', payload)
    formOpen.value = false
    editing.value = null
    await loadIdeas()
  } catch (err) {
    error.value = err.message || '选题保存失败'
  } finally {
    saving.value = false
  }
}

async function toggleFavorite(item) {
  if (busyId.value) return
  busyId.value = item.id
  error.value = ''
  try {
    await api.patch(`/topic-ideas/${encodeURIComponent(item.id)}`, { favorite: !item.favorite })
    await loadIdeas()
  } catch (err) {
    error.value = err.message || '收藏状态更新失败'
  } finally {
    busyId.value = ''
  }
}

async function deleteIdea(item) {
  if (busyId.value || !window.confirm(`删除「${item.title}」？`)) return
  busyId.value = item.id
  error.value = ''
  try {
    await api.del(`/topic-ideas/${encodeURIComponent(item.id)}`)
    await loadIdeas()
  } catch (err) {
    error.value = err.message || '选题删除失败'
  } finally {
    busyId.value = ''
  }
}

let filterTimer = null
watch([query, track, status, favoritesOnly], () => {
  clearTimeout(filterTimer)
  filterTimer = setTimeout(() => {
    void loadIdeas()
  }, query.value.trim() ? 250 : 0)
})

onMounted(loadIdeas)
</script>

<template>
  <section class="ideas-pane" aria-labelledby="ideas-title">
    <header class="ideas-header">
      <div>
        <p class="ideas-kicker">选题档案</p>
        <h2 id="ideas-title">长期选题</h2>
      </div>
      <n-button type="primary" @click="openCreate">新增选题</n-button>
    </header>

    <div class="ideas-toolbar">
      <n-input v-model:value="query" clearable placeholder="搜索标题、想法或标签" aria-label="搜索长期选题" />
      <n-select v-model:value="track" :options="trackOptions" aria-label="按赛道筛选选题" />
      <n-select v-model:value="status" :options="statusOptions" aria-label="按进度筛选选题" />
      <button class="favorite-filter" type="button" :aria-pressed="favoritesOnly" @click="favoritesOnly = !favoritesOnly">{{ favoritesOnly ? '★ 只看收藏' : '☆ 全部选题' }}</button>
      <span class="ideas-count">已加载 {{ items.length }} 条</span>
    </div>

    <TopicIdeaList :items="visibleItems" :loading="loading" :error="error" :busy-id="busyId" @edit="openEdit" @delete="deleteIdea" @toggle-favorite="toggleFavorite" />
    <div v-if="nextCursor" class="ideas-load-more">
      <n-button secondary :loading="loadingMore" :disabled="loading" @click="loadMore">加载更多</n-button>
    </div>

    <n-modal v-model:show="formOpen" preset="card" :title="editing ? '编辑选题' : '新增选题'" :style="{ width: 'min(620px, calc(100vw - 32px))' }" :mask-closable="!saving" :close-on-esc="!saving" @after-leave="editing = null">
      <TopicIdeaForm :idea="editing" :busy="saving" @save="saveIdea" @cancel="closeForm" />
    </n-modal>
  </section>
</template>

<style scoped>
.ideas-pane { display: grid; gap: 16px; }
.ideas-header { display: flex; align-items: end; justify-content: space-between; gap: 16px; }
.ideas-kicker { margin: 0 0 4px; color: var(--color-accent); font-size: var(--font-xs); font-weight: 650; }
.ideas-header h2 { margin: 0; font-size: 22px; line-height: 1.25; }
.ideas-toolbar { display: grid; grid-template-columns: minmax(190px, 1fr) minmax(130px, 180px) minmax(130px, 180px) auto auto; align-items: center; gap: 10px; padding: 12px 0; border-top: 1px solid var(--color-border); border-bottom: 1px solid var(--color-border); }
.favorite-filter { min-height: 34px; padding: 0 10px; border: 1px solid var(--color-border); border-radius: 4px; background: var(--color-surface); color: var(--color-text-secondary); cursor: pointer; }
.favorite-filter[aria-pressed='true'] { color: var(--color-text); border-color: var(--color-accent); }
.ideas-count { color: var(--color-text-secondary); font-size: var(--font-xs); white-space: nowrap; text-align: right; }
.ideas-load-more { display: flex; justify-content: center; padding: 4px 0 12px; }
.ideas-loading { display: flex; justify-content: center; align-items: center; gap: 10px; min-height: 150px; color: var(--color-text-secondary); }
@media (max-width: 760px) { .ideas-toolbar { grid-template-columns: 1fr 1fr; } .ideas-toolbar > :first-child { grid-column: 1 / -1; } }
@media (max-width: 420px) { .ideas-toolbar { grid-template-columns: 1fr; } .ideas-toolbar > :first-child { grid-column: auto; } .ideas-count { text-align: left; } }
</style>
