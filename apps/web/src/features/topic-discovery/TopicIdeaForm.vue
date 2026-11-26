<script setup>
import { computed, reactive, watch } from 'vue'
import { NButton, NInput, NSelect, NSpace } from 'naive-ui'

const props = defineProps({
  idea: { type: Object, default: null },
  busy: { type: Boolean, default: false },
})
const emit = defineEmits(['save', 'cancel'])

const statuses = [
  { label: '新选题', value: 'new' },
  { label: '调研中', value: 'developing' },
  { label: '准备创作', value: 'ready' },
  { label: '已归档', value: 'archived' },
]
const form = reactive({ title: '', summary: '', track: '', tagsText: '', status: 'new', favorite: false })
const isValid = computed(() => form.title.trim().length > 0)

watch(() => props.idea, (idea) => {
  form.title = idea?.title || ''
  form.summary = idea?.summary || ''
  form.track = idea?.track || ''
  form.tagsText = (idea?.tags || []).join('，')
  form.status = idea?.status || 'new'
  form.favorite = Boolean(idea?.favorite)
}, { immediate: true })

function submit() {
  if (!isValid.value || props.busy) return
  emit('save', {
    title: form.title.trim(),
    summary: form.summary.trim(),
    track: form.track,
    tags: [...new Set(form.tagsText.split(/[，,\n]/).map((tag) => tag.trim()).filter(Boolean))],
    status: form.status,
    favorite: form.favorite,
  })
}
</script>

<template>
  <form class="idea-form" @submit.prevent="submit">
    <label class="idea-field">
      <span>选题标题 <b aria-hidden="true">*</b></span>
      <n-input v-model:value="form.title" maxlength="160" show-count placeholder="写下一个值得持续关注的问题" />
    </label>
    <label class="idea-field">
      <span>想法与切入点</span>
      <n-input v-model:value="form.summary" type="textarea" :autosize="{ minRows: 3, maxRows: 6 }" maxlength="2000" placeholder="记录为什么值得写、可以从哪里展开" />
    </label>
    <div class="idea-fields-row">
      <label class="idea-field">
        <span>赛道</span>
        <n-input v-model:value="form.track" maxlength="64" placeholder="例如：长期选题" />
      </label>
      <label class="idea-field">
        <span>进度</span>
        <n-select v-model:value="form.status" :options="statuses" />
      </label>
    </div>
    <label class="idea-field">
      <span>标签</span>
      <n-input v-model:value="form.tagsText" placeholder="用逗号分隔，例如：消费、趋势" />
    </label>
    <label class="idea-favorite"><input v-model="form.favorite" type="checkbox" /> 收藏这个选题</label>
    <n-space justify="end" :size="8">
      <n-button quaternary :disabled="busy" @click="emit('cancel')">取消</n-button>
      <n-button type="primary" attr-type="submit" :loading="busy" :disabled="!isValid">{{ idea ? '保存修改' : '加入选题库' }}</n-button>
    </n-space>
  </form>
</template>

<style scoped>
.idea-form { display: grid; gap: 16px; }
.idea-field { display: grid; gap: 7px; min-width: 0; color: var(--color-text-secondary); font-size: var(--font-sm); }
.idea-field b { color: var(--color-danger, #bd4b43); }
.idea-fields-row { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.idea-favorite { display: inline-flex; align-items: center; gap: 8px; color: var(--color-text-secondary); font-size: var(--font-sm); }
.idea-favorite input { accent-color: var(--color-accent); }
@media (max-width: 560px) { .idea-fields-row { grid-template-columns: 1fr; } }
</style>
