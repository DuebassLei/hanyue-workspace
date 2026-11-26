<script setup>
import { DownloadOutlined, FolderOpenOutlined, PlusOutlined, SaveOutlined } from '@vicons/antd'

const title = defineModel('title', { type: String, required: true })
defineProps({
  project: Object,
  projects: { type: Array, required: true },
  activePage: { type: Number, required: true },
  dirty: Boolean,
  canBatch: Boolean,
})
const emit = defineEmits(['open', 'create', 'save', 'page', 'add', 'copy', 'move', 'remove', 'batch', 'originals', 'finished'])
function closeOptions(event) {
  const disclosure = event.target.closest('details[open]')
  if (!disclosure) return
  disclosure.open = false
  disclosure.querySelector('summary')?.focus()
}
function selectProject(event, currentId) {
  const id = event.target.value
  // Keep the existing project selected if the parent rejects the switch.
  event.target.value = currentId || ''
  if (id) emit('open', id)
}
</script>

<template>
  <section class="project-bar" aria-label="项目与页面" @keydown.esc="closeOptions">
    <div class="project-line">
      <div class="context">
        <FolderOpenOutlined aria-hidden="true" />
        <div class="context-text">
          <strong>{{ project ? title || '未命名项目' : '临时创作' }}</strong>
          <span>{{ project ? `版本 ${project.revision} · ${dirty ? '有未保存修改' : '已保存'}` : '无需新建项目即可生图' }}</span>
        </div>
      </div>
      <div class="studio-actions">
        <details class="project-options" name="studio-project-options">
          <summary class="studio-button"><FolderOpenOutlined aria-hidden="true" />项目管理</summary>
          <div class="project-options-body">
            <label class="studio-label">打开已有项目
              <select :value="project?.id || ''" @change="selectProject($event, project?.id)">
                <option value="">选择项目</option>
                <option v-for="item in projects" :key="item.id" :value="item.id">{{ item.title }}</option>
              </select>
            </label>
            <label class="studio-label">项目名称<input v-model="title" maxlength="200"></label>
            <button type="button" class="studio-button" :disabled="!title.trim()" @click="emit('create')"><PlusOutlined aria-hidden="true" />新建项目</button>
          </div>
        </details>
        <button v-if="project" type="button" class="studio-button save" :disabled="!dirty || !title.trim()" @click="emit('save')"><SaveOutlined aria-hidden="true" />保存项目版本</button>
      </div>
    </div>

    <div v-if="project" class="page-bar">
      <nav class="pages" aria-label="项目页面">
        <button v-for="(_, index) in Math.max(project.pages.length, 1)" :key="index" type="button" class="studio-button page-control" :aria-current="index === activePage ? 'page' : undefined" @click="index !== activePage && emit('page', index)">第 {{ index + 1 }} 页</button>
        <button type="button" class="studio-button page-control" :disabled="project.pages.length >= 12" @click="emit('add')"><PlusOutlined aria-hidden="true" />新增页</button>
      </nav>
      <details class="project-options page-options" name="studio-project-options">
        <summary class="studio-button">页面和导出</summary>
        <div class="project-options-body">
          <button type="button" class="studio-button" :disabled="project.pages.length >= 12" @click="emit('copy')">复制本页</button>
          <button type="button" class="studio-button" :disabled="activePage === 0" @click="emit('move', -1)">向前移</button>
          <button type="button" class="studio-button" :disabled="activePage >= project.pages.length - 1" @click="emit('move', 1)">向后移</button>
          <button type="button" class="studio-button" :disabled="project.pages.length < 2" @click="emit('remove')">删除本页</button>
          <hr>
          <button type="button" class="studio-button" :disabled="!canBatch" @click="emit('batch')">批量生成全部页</button>
          <button type="button" class="studio-button" :disabled="dirty" @click="emit('originals')"><DownloadOutlined aria-hidden="true" />下载当前版本原图 ZIP</button>
          <button type="button" class="studio-button" :disabled="dirty || !project.pages.length" @click="emit('finished')"><DownloadOutlined aria-hidden="true" />下载成品 ZIP（含文字排版）</button>
          <p v-if="dirty" class="studio-hint">批量生成和导出使用已保存的版本。</p>
        </div>
      </details>
    </div>
  </section>
</template>

<style scoped>
.project-bar { border-bottom: 1px solid var(--color-border); }
.project-line, .page-bar { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px; padding-block: 12px; }
.page-bar { border-top: 1px solid var(--color-border); }
.context { display: flex; min-width: 0; align-items: center; gap: 12px; }
.context > svg { width: 36px; height: 36px; padding: 8px; flex: none; border-radius: 8px; color: var(--color-text-primary); background: var(--color-surface-muted); }
.context-text { display: grid; min-width: 0; gap: 2px; overflow-wrap: anywhere; }
.context-text span, .studio-hint { color: var(--color-text-secondary); font-size: var(--font-xs); }
.pages { display: flex; flex: 1 1 280px; flex-wrap: wrap; gap: 4px; }
.project-bar .page-control { border-color: transparent; background: transparent; }
.project-bar .page-control[aria-current='page'] { color: var(--color-text-primary); border-color: var(--color-border-strong); background: var(--color-surface-muted); font-weight: 650; }
.save:not(:disabled) { border-color: var(--color-text-secondary); font-weight: 650; }
.project-options { position: relative; }
.project-options-body { position: absolute; inset-inline-start: 0; top: calc(100% + 6px); z-index: 4; display: grid; gap: 8px; width: 244px; padding: 12px; background: var(--color-surface); border: 1px solid var(--color-border-strong); border-radius: 8px; box-shadow: var(--shadow-md); }
.project-options-body button { justify-content: flex-start; text-align: left; }
.page-options .project-options-body { inset-inline: auto 0; }
.project-options-body hr { width: 100%; margin: 2px 0; border: 0; border-top: 1px solid var(--color-border); }
@media (min-width: 821px) { .project-options-body { inset-inline: auto 0; } }
@media (max-width: 820px) {
  .project-line > .studio-actions { flex: 0 0 100%; }
  .pages { flex-basis: 100%; }
  .project-options, .page-options { position: static; }
  .project-options .project-options-body { position: static; width: 100%; margin-top: 8px; box-shadow: none; }
  .project-options[open] { flex-basis: 100%; }
}
</style>
