<script setup>
import { NAlert, NButton, NEmpty, NSpin, NTag } from 'naive-ui'

const props = defineProps({
  items: { type: Array, default: () => [] },
  loading: { type: Boolean, default: false },
  error: { type: String, default: '' },
  busyId: { type: String, default: '' },
})
const emit = defineEmits(['edit', 'delete', 'toggleFavorite'])
const statusLabels = { new: '新选题', developing: '调研中', ready: '准备创作', archived: '已归档' }
</script>

<template>
  <n-alert v-if="error" type="error" :bordered="false">{{ error }}</n-alert>
  <div v-if="loading" class="idea-loading" role="status"><n-spin size="small" /> 正在读取选题库</div>
  <div v-else-if="items.length" class="idea-list">
    <article v-for="item in items" :key="item.id" class="idea-row">
      <div class="idea-main">
        <div class="idea-heading">
          <h3>{{ item.title }}</h3>
          <n-tag size="small" :bordered="false">{{ statusLabels[item.status] || item.status || '灵感' }}</n-tag>
          <span v-if="item.track" class="idea-track">{{ item.track }}</span>
        </div>
        <p v-if="item.summary" class="idea-summary">{{ item.summary }}</p>
        <div v-if="item.tags?.length" class="idea-tags">
          <span v-for="tag in item.tags" :key="tag">{{ tag }}</span>
        </div>
      </div>
      <div class="idea-actions">
        <n-button quaternary size="small" :aria-label="item.favorite ? '取消收藏' : '收藏'" :title="item.favorite ? '取消收藏' : '收藏'" :disabled="busyId === item.id" @click="emit('toggleFavorite', item)">{{ item.favorite ? '★' : '☆' }}</n-button>
        <n-button quaternary size="small" :disabled="busyId === item.id" @click="emit('edit', item)">编辑</n-button>
        <n-button quaternary size="small" type="error" :disabled="busyId === item.id" @click="emit('delete', item)">删除</n-button>
      </div>
    </article>
  </div>
  <n-empty v-else description="还没有匹配的长期选题" />
</template>

<style scoped>
.idea-loading { display: flex; justify-content: center; align-items: center; gap: 10px; min-height: 150px; color: var(--color-text-secondary); }
.idea-list { border-top: 1px solid var(--color-border); }
.idea-row { display: flex; align-items: flex-start; justify-content: space-between; gap: 18px; padding: 18px 4px; border-bottom: 1px solid var(--color-border); }
.idea-main { min-width: 0; }
.idea-heading { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.idea-heading h3 { margin: 0; font-size: 16px; font-weight: 650; line-height: 1.45; color: var(--color-text); }
.idea-track { color: var(--color-text-secondary); font-size: var(--font-xs); }
.idea-summary { margin: 8px 0 0; max-width: 800px; white-space: pre-wrap; overflow-wrap: anywhere; color: var(--color-text-secondary); line-height: 1.65; font-size: var(--font-sm); }
.idea-tags { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }
.idea-tags span { padding: 2px 7px; border-left: 2px solid var(--color-accent); color: var(--color-text-secondary); font-size: var(--font-xs); }
.idea-actions { display: flex; flex: 0 0 auto; align-items: center; gap: 2px; }
@media (max-width: 560px) { .idea-row { flex-direction: column; gap: 10px; } .idea-actions { align-self: flex-end; } }
</style>
