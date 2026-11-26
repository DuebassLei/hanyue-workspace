export function drawLayout(canvas, image, { crop = 'original', layers = [] }) {
  const ctx = canvas.getContext('2d')
  if (!ctx) throw new Error('浏览器不支持画布导出。')
  const sourceWidth = image.naturalWidth; const sourceHeight = image.naturalHeight
  if (!sourceWidth || !sourceHeight || sourceWidth > 8192 || sourceHeight > 8192 || sourceWidth * sourceHeight > 16000000) throw new Error('图片尺寸超过本地编辑限制（最长 8192 像素，最多 1600 万像素）。')
  const ratio = crop === 'square' ? 1 : crop === '4:5' ? 4 / 5 : sourceWidth / sourceHeight
  const width = Math.max(1, Math.min(sourceWidth, Math.round(sourceHeight * ratio)))
  const height = Math.max(1, Math.min(sourceHeight, Math.round(sourceWidth / ratio)))
  canvas.width = width; canvas.height = height
  ctx.drawImage(image, Math.floor((sourceWidth - width) / 2), Math.floor((sourceHeight - height) / 2), width, height, 0, 0, width, height)
  for (const layer of layers) {
    const value = layer.text.trim().replace(/[\r\n]+/g, ' ')
    if (!value) continue
    const fontSize = Math.max(12, Math.round(Math.min(width, height) * Math.min(15, Math.max(2, Number(layer.size) || 5)) / 100))
    ctx.font = `bold ${fontSize}px sans-serif`
    ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillStyle = layer.color
    ctx.lineWidth = Math.max(2, fontSize / 12); ctx.strokeStyle = 'rgba(0,0,0,0.8)'; ctx.lineJoin = 'round'
    const y = height * ({ top: 0.1, center: 0.5, bottom: 0.9 }[layer.position] || 0.9)
    ctx.strokeText(value, width / 2, y, width * 0.9)
    ctx.fillText(value, width / 2, y, width * 0.9)
  }
}

export async function renderLayoutPng(blob, layout) {
  const url = URL.createObjectURL(blob)
  const canvas = document.createElement('canvas')
  try {
    const image = new Image()
    await new Promise((resolve, reject) => { image.onload = resolve; image.onerror = () => reject(new Error('图片无法解码。')); image.src = url })
    drawLayout(canvas, image, layout)
    return await new Promise((resolve, reject) => canvas.toBlob(result => result ? resolve(result) : reject(new Error('PNG 编码失败。')), 'image/png'))
  } finally {
    canvas.width = 0; canvas.height = 0
    URL.revokeObjectURL(url)
  }
}
