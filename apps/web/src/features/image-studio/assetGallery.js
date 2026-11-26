const SOURCE_LABELS = { generated: '生成', upload: '上传' }

export function recentGeneratedAssets(items, limit = 12) {
  return (Array.isArray(items) ? items : [])
    .filter(item => item?.sourceType === 'generated')
    .slice(0, limit)
}

export function formatAssetSize(bytes) {
  const value = Number(bytes)
  if (!Number.isFinite(value) || value <= 0) return '大小未知'
  if (value < 1024) return `${Math.round(value)} B`
  if (value < 1024 * 1024) return `${Math.round(value / 1024)} KB`
  return `${(value / (1024 * 1024)).toFixed(1)} MB`
}

export function assetSummary(asset) {
  const { width, height, sizeBytes, sourceType } = asset || {}
  const dimensions = width && height ? `${width}×${height}` : '尺寸未知'
  return `${dimensions} · ${formatAssetSize(sizeBytes)} · ${SOURCE_LABELS[sourceType] || '其他'}`
}
