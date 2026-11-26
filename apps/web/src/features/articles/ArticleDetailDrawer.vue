<script setup>
import { computed, ref, watch } from 'vue'
import { NButton, NDrawer, NDrawerContent, NEmpty, NSpin } from 'naive-ui'
import { api, downloadAuthenticated } from '../../api/client'

const props = defineProps({
  open: { type: Boolean, default: false },
  article: { type: Object, default: null },
  canViewPublishing: { type: Boolean, default: false },
})
const emit = defineEmits(['close', 'open-paper', 'open-publishing'])

const detail = ref(null)
const histories = ref({})
const historyError = ref(false)
const jobs = ref([])
const publishingError = ref(false)
const loading = ref(false)
const error = ref('')
const exportBusy = ref(false)
let requestId = 0

const versions = computed(() => detail.value?.versions || [])
const latestVersion = computed(() => versions.value[0] || null)
const latestHistory = computed(() => latestVersion.value ? histories.value[latestVersion.value.id] || [] : [])
const latestAnalysis = computed(() => latestHistory.value[0] || null)
const latestJob = computed(() => jobs.value[0] || null)
const publishLabel = computed(() => {
  const labels = { succeeded: '已发布', failed: '发布失败', needs_attention: '需核实', queued: '排期中', publishing: '推送中', pending_review: '待审核', approved: '待推送', cancelled: '已取消' }
  return labels[latestJob.value?.status] || '暂无发布任务'
})

watch(() => [props.open, props.article?.id], async ([open, id]) => {
  const current = ++requestId
  detail.value = null
  histories.value = {}
  historyError.value = false
  jobs.value = []
  publishingError.value = false
  error.value = ''
  if (!open || !id) return
  loading.value = true
  try {
    const response = await api.get(`/content/${encodeURIComponent(id)}`)
    if (current !== requestId) return
    detail.value = response
    const recentVersions = (response.versions || []).slice(0, 10)
    const historyResults = await Promise.all(recentVersions.map(async (version) => {
      try {
        const result = await api.get(`/originality/${encodeURIComponent(version.id)}/history?limit=3`)
        return [version.id, result.items || []]
      } catch {
        return [version.id, null]
      }
    }))
    if (current !== requestId) return
    histories.value = Object.fromEntries(historyResults.filter(([, records]) => records !== null))
    historyError.value = historyResults.some(([, records]) => records === null)
    if (props.canViewPublishing) {
      try {
        jobs.value = await api.get(`/publishing/jobs?contentItemId=${encodeURIComponent(id)}&limit=5`) || []
      } catch {
        publishingError.value = true
      }
    }
  } catch (err) {
    if (current === requestId) error.value = err.message || '稿件详情加载失败'
  } finally {
    if (current === requestId) loading.value = false
  }
}, { immediate: true })

function dateLabel(value) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleString('zh-CN', { hour12: false })
}

function sourceLabel(value) {
  return ({ manual: '手动保存', ai: 'AI 生成', deai: '去 AI 改写', imported: '导入', auto: '自动保存' })[value] || value || '版本更新'
}

async function downloadReport() {
  if (!latestAnalysis.value?.analysisId || exportBusy.value) return
  exportBusy.value = true
  try {
    await downloadAuthenticated(`/originality/${encodeURIComponent(latestAnalysis.value.analysisId)}/report/markdown`, `原创度报告-v${latestVersion.value.versionNo}.md`)
  } catch (err) {
    error.value = `报告下载失败：${err.message}`
  } finally {
    exportBusy.value = false
  }
}
</script>

<template>
  <n-drawer :show="open" placement="right" :width="520" :on-mask-click="() => emit('close')" @update:show="(value) => !value && emit('close')">
    <n-drawer-content closable :title="article?.title || '稿件详情'" @close="emit('close')">
      <div class="article-detail-drawer">
        <p class="article-detail-kicker">稿件详情 <span>{{ article?.archived ? '已归档' : '工作中' }}</span></p>
        <div class="article-detail-actions">
          <n-button type="primary" size="small" :disabled="!article" @click="emit('open-paper', article)">进入成稿台</n-button>
          <n-button v-if="canViewPublishing" size="small" quaternary @click="emit('open-publishing', article)">发布管理</n-button>
          <n-button v-if="latestAnalysis" size="small" quaternary :loading="exportBusy" @click="downloadReport">下载原创度报告</n-button>
        </div>

        <p v-if="error" class="article-detail-error" role="alert">{{ error }}</p>
        <div v-if="loading" class="article-detail-loading"><n-spin size="small" /> <span>正在读取版本与工作流…</span></div>
        <template v-else-if="detail">
          <section class="article-detail-section" aria-labelledby="article-progress-title">
            <div class="article-detail-section-heading">
              <div><p class="article-detail-index">01 / WORKFLOW</p><h3 id="article-progress-title">稿件进度</h3></div>
              <span class="article-detail-version">{{ versions.length }} 个版本</span>
            </div>
            <ol class="article-progress">
              <li class="is-done"><span class="article-progress-mark">01</span><div><strong>已保存版本</strong><small>{{ latestVersion ? `当前 v${latestVersion.versionNo}` : '尚无版本' }}</small></div></li>
              <li :class="{ 'is-done': Boolean(latestAnalysis) }"><span class="article-progress-mark">02</span><div><strong>原创度检测</strong><small>{{ historyError ? '检测记录读取失败' : latestAnalysis ? `${latestAnalysis.totalScore} 分 · ${dateLabel(latestAnalysis.analyzedAt)}` : '尚未检测' }}</small></div></li>
              <li :class="{ 'is-done': latestJob?.status === 'succeeded' }"><span class="article-progress-mark">03</span><div><strong>发布流程</strong><small>{{ !canViewPublishing ? '需要发布查看权限' : publishingError ? '发布任务读取失败' : publishLabel }}</small></div></li>
            </ol>
          </section>

          <section class="article-detail-section" aria-labelledby="article-versions-title">
            <div class="article-detail-section-heading">
              <div><p class="article-detail-index">02 / HISTORY</p><h3 id="article-versions-title">版本时间线</h3></div>
            </div>
            <n-empty v-if="!versions.length" description="还没有保存的版本" />
            <ol v-else class="article-version-list">
              <li v-for="version in versions" :key="version.id" class="article-version">
                <span class="article-version-pin" aria-hidden="true" />
                <div class="article-version-content">
                  <div class="article-version-heading"><strong>v{{ version.versionNo }} · {{ version.title || detail.item?.title }}</strong><span v-if="version.id === detail.item?.currentVersionId" class="article-version-current">当前</span></div>
                  <p>{{ sourceLabel(version.sourceType) }} <span>· {{ (version.body || '').length.toLocaleString() }} 字符</span></p>
                  <time>{{ dateLabel(version.createdAt) }}</time>
                  <div v-if="(histories[version.id] || []).length" class="article-version-checks">
                    <span v-for="record in histories[version.id]" :key="record.analysisId">原创度 {{ record.totalScore }} · {{ dateLabel(record.analyzedAt) }}</span>
                  </div>
                </div>
              </li>
            </ol>
          </section>

          <section class="article-detail-section article-detail-variants" aria-labelledby="article-variants-title">
            <div class="article-detail-section-heading"><div><p class="article-detail-index">03 / CHANNELS</p><h3 id="article-variants-title">平台稿件</h3></div><span class="article-detail-version">{{ detail.variants?.length || 0 }}</span></div>
            <n-empty v-if="!detail.variants?.length" description="暂无平台稿件" />
            <div v-else class="article-variant-list"><div v-for="variant in detail.variants" :key="variant.id"><strong>{{ variant.title || variant.platform }}</strong><span>{{ variant.status || '草稿' }}</span></div></div>
          </section>
        </template>
      </div>
    </n-drawer-content>
  </n-drawer>
</template>

<style scoped>
.article-detail-drawer { --detail-line: var(--color-border); min-width: 0; color: var(--color-text-primary); }
.article-detail-kicker { display: flex; align-items: center; justify-content: space-between; margin: 0 0 14px; color: var(--color-text-muted); font-size: 11px; }
.article-detail-kicker span, .article-version-current { padding: 2px 7px; border: 1px solid var(--detail-line); color: var(--color-text-secondary); font-size: 10px; }
.article-detail-actions { display: flex; flex-wrap: wrap; gap: 6px; padding-bottom: 18px; border-bottom: 1px solid var(--detail-line); }
.article-detail-error { padding: 8px 10px; border-left: 2px solid var(--color-danger); color: var(--color-danger); font-size: 12px; }
.article-detail-loading { display: flex; align-items: center; gap: 8px; min-height: 120px; color: var(--color-text-muted); font-size: 12px; }
.article-detail-section { padding: 20px 0; border-bottom: 1px solid var(--detail-line); }
.article-detail-section-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; margin-bottom: 14px; }
.article-detail-index { margin: 0 0 4px; color: var(--color-text-muted); font-size: 9px; font-weight: 700; letter-spacing: .12em; }
.article-detail-section-heading h3 { margin: 0; font-size: 15px; font-weight: 600; }
.article-detail-version { color: var(--color-text-muted); font-size: 11px; }
.article-progress, .article-version-list { margin: 0; padding: 0; list-style: none; }
.article-progress { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }
.article-progress li { display: flex; align-items: flex-start; gap: 8px; min-width: 0; padding-top: 10px; border-top: 2px solid var(--detail-line); }
.article-progress li.is-done { border-top-color: var(--color-success); }
.article-progress-mark { color: var(--color-text-muted); font-size: 10px; font-variant-numeric: tabular-nums; }
.article-progress strong, .article-progress small { display: block; overflow-wrap: anywhere; }
.article-progress strong { font-size: 11px; font-weight: 600; }
.article-progress small { margin-top: 4px; color: var(--color-text-muted); font-size: 10px; line-height: 1.5; }
.article-version-list { border-left: 1px solid var(--detail-line); }
.article-version { position: relative; display: flex; gap: 12px; padding: 0 0 18px 16px; }
.article-version:last-child { padding-bottom: 0; }
.article-version-pin { position: absolute; top: 3px; left: -4px; width: 7px; height: 7px; border: 1px solid var(--color-accent); background: var(--color-surface); }
.article-version-content { min-width: 0; flex: 1; }
.article-version-heading { display: flex; flex-wrap: wrap; align-items: center; gap: 7px; }
.article-version-heading strong { font-size: 12px; overflow-wrap: anywhere; }
.article-version-content p, .article-version-content time { display: block; margin: 5px 0 0; color: var(--color-text-muted); font-size: 10px; }
.article-version-content p span { color: var(--color-text-secondary); }
.article-version-checks { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 8px; }
.article-version-checks span { padding: 3px 6px; background: var(--color-surface-raised); color: var(--color-text-secondary); font-size: 10px; }
.article-variant-list { display: grid; gap: 8px; }
.article-variant-list > div { display: flex; justify-content: space-between; gap: 12px; padding-top: 8px; border-top: 1px solid var(--detail-line); font-size: 11px; }
.article-variant-list span { color: var(--color-text-muted); }
@media (max-width: 520px) { .article-progress { grid-template-columns: 1fr; } }
</style>
