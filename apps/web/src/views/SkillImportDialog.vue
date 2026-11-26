<script setup>
import { ref } from 'vue'

const props = defineProps({ importing: Boolean, error: { type: String, default: '' }, types: { type: Array, required: true } })
const emit = defineEmits(['close', 'submit'])
const format = ref('markdown')
const skillType = ref('general')
const text = ref('')
const localError = ref('')

async function readFile(event) {
  const input = event.target
  const file = input.files?.[0]
  if (!file) return
  try {
    text.value = await file.text()
    format.value = file.name.toLowerCase().endsWith('.json') ? 'json' : 'markdown'
    localError.value = ''
  } catch {
    localError.value = '文件读取失败，请重新选择文件'
  } finally {
    input.value = ''
  }
}

function submit() {
  localError.value = ''
  if (!text.value.trim()) {
    localError.value = '请上传文件或粘贴内容'
    return
  }
  if (format.value === 'markdown') {
    emit('submit', { markdown: text.value, skillType: skillType.value })
    return
  }
  try {
    const payload = JSON.parse(text.value)
    if (!payload || typeof payload !== 'object' || Array.isArray(payload)) throw new Error()
    emit('submit', payload)
  } catch {
    localError.value = 'JSON 格式不正确，请提供技能对象或整包对象'
  }
}
</script>

<template>
  <div class="mask" @click.self="emit('close')">
    <section class="drawer" role="dialog" aria-modal="true" aria-label="导入技能">
      <header class="head">
        <h2>导入技能</h2>
        <button class="close" type="button" aria-label="关闭" @click="emit('close')">×</button>
      </header>
      <div class="body">
        <p class="hint">上传或粘贴 SKILL.md，也可导入导出的 JSON。同名技能不会覆盖。</p>
        <label class="field"><span>上传文件</span><input type="file" accept=".md,.markdown,.json,text/markdown,application/json" @change="readFile" /></label>
        <label class="field"><span>内容格式</span><select v-model="format"><option value="markdown">SKILL.md / Markdown</option><option value="json">技能 JSON</option></select></label>
        <label v-if="format === 'markdown'" class="field"><span>技能类型</span><select v-model="skillType"><option v-for="type in props.types" :key="type.value" :value="type.value">{{ type.label }}</option></select></label>
        <label class="field"><span>{{ format === 'markdown' ? 'SKILL.md 内容' : '技能 JSON' }}</span><textarea v-model="text" rows="14" :placeholder="format === 'markdown' ? '粘贴 SKILL.md 内容' : '粘贴导出的技能 JSON'" /></label>
        <p v-if="localError || props.error" class="error" role="alert">{{ localError || props.error }}</p>
      </div>
      <footer class="foot"><button class="btn" type="button" @click="emit('close')">取消</button><button class="btn primary" type="button" :disabled="props.importing" @click="submit">{{ props.importing ? '导入中…' : '导入' }}</button></footer>
    </section>
  </div>
</template>

<style scoped>
.mask { position: fixed; inset: 0; z-index: 60; display: flex; justify-content: flex-end; background: var(--color-overlay); backdrop-filter: blur(3px); }
.drawer { display: flex; flex-direction: column; width: min(560px, 100vw); height: 100%; background: var(--color-surface); border-radius: 20px 0 0 20px; box-shadow: var(--shadow-lg); }
.head { display: flex; align-items: center; justify-content: space-between; padding: 14px 18px; border-bottom: 1px solid var(--color-border); }
.head h2 { margin: 0; font-size: 15px; }
.close { width: 28px; height: 28px; border: 0; border-radius: 50%; background: var(--color-surface-muted); color: var(--color-text-primary); font-size: 16px; cursor: pointer; }
.body { display: flex; flex: 1; flex-direction: column; gap: 12px; overflow-y: auto; padding: 16px 18px; }
.hint { margin: 0; padding: 8px 10px; background: var(--color-surface-muted); color: var(--color-text-secondary); font-size: 12px; line-height: 1.6; }
.field { display: flex; flex-direction: column; gap: 5px; color: var(--color-text-secondary); font-size: 12px; }
.field input, .field select, .field textarea { box-sizing: border-box; width: 100%; padding: 8px 12px; border: 1px solid var(--color-border); border-radius: 10px; background: var(--color-surface); color: var(--color-text-primary); font: inherit; font-size: 13px; }
.field textarea { resize: vertical; line-height: 1.55; }
.error { margin: 0; color: var(--color-danger); font-size: 12px; }
.foot { display: flex; justify-content: flex-end; gap: 8px; padding: 12px 18px; border-top: 1px solid var(--color-border); }
.btn { min-height: 36px; padding: 6px 16px; border: 1px solid var(--color-border); border-radius: 999px; background: var(--color-surface); color: var(--color-text-primary); cursor: pointer; }
.primary { border-color: var(--color-accent); background: var(--color-accent); color: var(--color-on-accent); }
.btn:disabled { opacity: .55; cursor: not-allowed; }
</style>
