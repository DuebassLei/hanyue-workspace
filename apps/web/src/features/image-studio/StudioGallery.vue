<script setup>
import { assetSummary } from './assetGallery'

defineProps({
  assets: { type: Array, default: () => [] },
  loading: { type: Boolean, default: false },
  error: { type: String, default: '' },
})
const emit = defineEmits(['open'])
</script>

<template>
  <section class="gallery" aria-label="最近生成">
    <div class="gallery-head"><h3>最近生成</h3><span class="hint">{{ loading ? '加载中…' : `${assets.length} 张` }}</span></div>
    <p v-if="error" class="hint">{{ error }}</p>
    <p v-else-if="!loading && !assets.length" class="hint">还没有生成结果；完成一次生成后会出现在这里。</p>
    <ul v-else class="gallery-grid">
      <li v-for="asset in assets" :key="asset.id">
        <button type="button" class="thumb" :aria-label="`查看生成结果：${asset.originalName || asset.id}`" @click="emit('open', asset)">
          <img :src="asset.url" alt="" loading="lazy">
          <span class="hint">{{ assetSummary(asset) }}</span>
        </button>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.gallery{display:grid;gap:10px;border-top:1px solid var(--color-border);padding-top:14px}
.gallery-head{display:flex;align-items:baseline;justify-content:space-between;gap:10px}
.gallery-head h3{font-size:15px;margin:0}
.gallery-grid{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(120px,1fr));gap:10px}
.thumb{display:grid;gap:6px;width:100%;padding:6px;border:1px solid var(--color-border);border-radius:8px;background:var(--color-surface);color:var(--color-text-primary);cursor:pointer;text-align:left}
.thumb:hover,.thumb:focus-visible{border-color:var(--color-accent)}
.thumb img{width:100%;aspect-ratio:1;object-fit:cover;border-radius:5px;background:var(--color-bg)}
.hint{font-size:12px;color:var(--color-text-muted)}
</style>
