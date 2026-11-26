<script setup>
import { ref } from 'vue'
import { RouterLink } from 'vue-router'
import { useRbacStore } from '../stores/rbac'
import ReferenceCatalog from '../features/image-studio/ReferenceCatalog.vue'

const rbac = useRbacStore()
const kind = ref('pose')
const groups = [['pose', '姿势'], ['clothes', '服装'], ['portrait', '人像'], ['style', '画风'], ['color', '主题色'], ['layout', '版式']]
</script>

<template>
  <div class="reference-page">
    <header class="heading"><div><p class="eyebrow">IMAGE REFERENCES</p><h1>图片资源库</h1><p>浏览姿势、服装、画风与构图素材，在图片生成工作台中选择使用。</p></div><RouterLink class="link" :to="{ name: 'images' }">前往图片生成 →</RouterLink></header>
    <aside v-if="rbac.can('prompts.use')" class="handdraw"><div><strong>手绘风格</strong><p>探索手绘风格，搭配主题色并生成提示词。</p></div><RouterLink class="link" :to="{ name: 'handdraw' }">浏览手绘风格 →</RouterLink></aside>
    <p class="hint">参考预览图仅用于展示；在工作台选择素材时使用的是文字描述，不会自动作为参考图上传。请遵循素材原有许可。</p>
    <nav class="categories" aria-label="素材分类"><button v-for="[value, label] in groups" :key="value" type="button" :class="{ active: kind === value }" :aria-pressed="kind === value" @click="kind = value">{{ label }}</button></nav>
    <ReferenceCatalog :kind="kind" />
  </div>
</template>

<style scoped>
.reference-page { max-width:1440px; margin:auto; display:grid; gap:20px; color:var(--color-text-primary); } .heading,.handdraw { display:flex; justify-content:space-between; align-items:center; gap:18px; } .heading h1 { margin:2px 0 8px; font-size:28px; } .heading p,.handdraw p { margin:0; color:var(--color-text-secondary); line-height:1.6; } .eyebrow { font-size:11px; letter-spacing:.13em; font-weight:700; } .handdraw { padding:18px 20px; border:1px solid var(--color-border); border-radius:12px; background:var(--color-surface); } .handdraw p { margin-top:4px; font-size:13px; } .link { color:var(--color-accent); font-weight:600; white-space:nowrap; } .hint { margin:0; font-size:13px; line-height:1.6; color:var(--color-text-secondary); } .categories { display:flex; flex-wrap:wrap; gap:8px; } .categories button { padding:8px 14px; border:1px solid var(--color-border); border-radius:999px; color:var(--color-text-primary); background:var(--color-surface); cursor:pointer; } .categories button.active { border-color:var(--color-accent); background:var(--color-accent-soft); color:var(--color-accent); } :is(button,a):focus-visible { outline:2px solid var(--color-accent); outline-offset:2px; } @media(max-width:600px) { .heading,.handdraw { align-items:flex-start; flex-direction:column; } .heading h1 { font-size:24px; } }
</style>
