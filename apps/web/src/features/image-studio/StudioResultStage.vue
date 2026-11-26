<script setup>
import { computed } from 'vue'
import { PictureOutlined } from '@vicons/antd'

const props = defineProps({ job: Object, project: Object, activePage: Number })
const labels = { queued: '排队中', running: '生成中', succeeded: '已完成', failed: '生成失败', cancelled: '已取消', stopped: '已停止', '查询中': '读取任务中' }
const pending = computed(() => ['queued', 'running', '查询中'].includes(props.job?.status))
const statusLabel = computed(() => props.job ? labels[props.job.status] || props.job.status : '未生成')
</script>

<template>
  <section class="result-stage" aria-labelledby="studio-result-heading">
    <header class="studio-section-head">
      <div>
        <h2 id="studio-result-heading">生成结果</h2>
        <p class="studio-hint">{{ project ? `当前项目 · 第 ${activePage + 1} 页` : '当前创作' }}</p>
      </div>
      <span class="result-badge" :class="{ pending, failed: job?.status === 'failed' }" role="status"><span aria-hidden="true"></span>{{ statusLabel }}</span>
    </header>

    <slot v-if="job?.result?.assetUrls?.length" />
    <div v-else class="result-placeholder">
      <PictureOutlined aria-hidden="true" />
      <strong>{{ job ? statusLabel : '暂无生成结果' }}</strong>
      <p v-if="pending">任务进度会自动更新。</p>
      <p v-else-if="job?.status === 'succeeded'">任务已完成，但没有可展示的图片。</p>
    </div>
    <p v-if="job?.errorMessage" class="studio-alert" role="alert">{{ job.errorMessage }}</p>
    <p v-if="job?.result?.negativePromptMerged" class="studio-hint">负向词已合并到提示词。</p>
    <p v-if="job?.result?.seedIgnored" class="studio-hint">当前模型未应用随机种子。</p>
    <p v-else-if="job?.result?.seedApplied" class="studio-hint">随机种子已传给模型。</p>
  </section>
</template>

<style scoped>
.result-stage { min-width: 0; display: grid; gap: 12px; }
.result-placeholder { min-height: 260px; display: grid; place-content: center; justify-items: center; gap: 10px; padding: 24px; border: 1px dashed var(--color-border-strong); border-radius: 8px; background: var(--color-surface-raised); text-align: center; color: var(--color-text-secondary); }
.result-placeholder > svg { width: 36px; height: 36px; padding: 8px; border-radius: 8px; background: var(--color-surface-muted); }
.result-placeholder p { margin: 0; font-size: var(--font-sm); }
.result-badge { display: inline-flex; align-items: center; gap: 6px; padding: 4px 8px; border-radius: 5px; background: var(--color-surface-muted); color: var(--color-text-secondary); font-size: var(--font-xs); }
.result-badge > span { width: 6px; height: 6px; flex: none; border-radius: 50%; background: currentColor; }
.result-badge.pending { background: var(--color-accent-soft); color: var(--studio-accent-ink); }
.result-badge.failed { border: 1px solid var(--color-danger); }
@media (max-width: 600px) { .result-placeholder { min-height: 152px; } }
</style>
