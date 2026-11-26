import JSZip from 'jszip'
import { renderLayoutPng } from './layoutRender.js'

// ZIP is assembled in memory, not streamed. Limits include compressed source and PNG output.
const MAX_ITEMS = 30
const MAX_SOURCE = 32 * 1024 * 1024
const MAX_OUTPUT = 32 * 1024 * 1024

export async function createFinishedZip(items, { render = renderLayoutPng, signal } = {}) {
  if (!Array.isArray(items) || !items.length || items.length > MAX_ITEMS) throw new Error('成品数量必须为 1 至 30 张。')
  const seen = new Set()
  let sourceBytes = 0
  const ordered = items.map(item => {
    const { pageNumber, candidateNumber, image, layout } = item || {}
    if (!Number.isInteger(pageNumber) || pageNumber < 1 || pageNumber > 9999 || !Number.isInteger(candidateNumber) || candidateNumber < 1 || candidateNumber > 9999) throw new Error('页面或候选序号无效。')
    const key = `${pageNumber}-${candidateNumber}`
    if (seen.has(key)) throw new Error('页面和候选序号重复。')
    seen.add(key)
    if (!(image instanceof Blob) || !image.size || !['image/png', 'image/jpeg', 'image/webp', 'image/gif'].includes(image.type)) throw new Error(`第 ${pageNumber} 页图片无效。`)
    if (!layout || !Array.isArray(layout.layers) || layout.layers.length > 20 || !['original', 'square', '4:5'].includes(layout.crop ?? 'original')) throw new Error(`第 ${pageNumber} 页排版无效。`)
    if (layout.layers.some(layer => !layer || typeof layer.text !== 'string' || layer.text.length > 120 || !['top', 'center', 'bottom'].includes(layer.position) || !/^#[0-9a-f]{6}$/i.test(layer.color) || !Number.isInteger(layer.size) || layer.size < 2 || layer.size > 15)) throw new Error(`第 ${pageNumber} 页文字图层无效。`)
    sourceBytes += image.size
    if (sourceBytes > MAX_SOURCE) throw new Error('原图总大小超过 32 MB。')
    return { pageNumber, candidateNumber, image, layout: { crop: layout.crop ?? 'original', layers: layout.layers.map(layer => ({ ...layer })) } }
  }).sort((a, b) => a.pageNumber - b.pageNumber || a.candidateNumber - b.candidateNumber)
  const zip = new JSZip()
  let outputBytes = 0
  for (const item of ordered) {
    if (signal?.aborted) throw new Error('导出已取消。')
    let png
    try { png = await render(item.image, item.layout) } catch (error) { throw new Error(`第 ${item.pageNumber} 页候选 ${item.candidateNumber} 导出失败：${error.message || '未知错误'}`) }
    if (signal?.aborted) throw new Error('导出已取消。')
    if (!(png instanceof Blob) || !png.size || png.type !== 'image/png') throw new Error(`第 ${item.pageNumber} 页 PNG 编码失败。`)
    outputBytes += png.size
    if (outputBytes > MAX_OUTPUT) throw new Error('成品总大小超过 32 MB。')
    const signature = new Uint8Array(await png.slice(0, 8).arrayBuffer())
    if (signature.length !== 8 || ![137, 80, 78, 71, 13, 10, 26, 10].every((byte, index) => signature[index] === byte)) throw new Error(`第 ${item.pageNumber} 页 PNG 签名无效。`)
    const name = `${String(item.pageNumber).padStart(2, '0')}-${String(item.candidateNumber).padStart(2, '0')}-edited.png`
    zip.file(name, await png.arrayBuffer())
  }
  if (signal?.aborted) throw new Error('导出已取消。')
  const bytes = await zip.generateAsync({ type: 'uint8array', compression: 'STORE' })
  if (signal?.aborted) throw new Error('导出已取消。')
  return new Blob([bytes], { type: 'application/zip' })
}
