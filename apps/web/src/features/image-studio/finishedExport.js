// 成品导出：把 finished-manifest 的页序结构摊平成 createFinishedZip 需要的条目。
// 清单来自服务端快照；这里只做结构与数量校验，不信任其内容。

export const MAX_FINISHED = 30

function validLayout(layout) {
  return Boolean(layout) && typeof layout === 'object' && Array.isArray(layout.layers)
}

export function finishedItems(manifest) {
  const pages = manifest?.pages
  if (!Array.isArray(pages)) throw new Error('成品清单格式无效。')
  const items = []
  pages.forEach((page, pageIndex) => {
    const assets = Array.isArray(page?.assets) ? page.assets : []
    assets.forEach((asset, assetIndex) => {
      if (!asset || typeof asset.assetId !== 'string' || !asset.assetId) throw new Error('成品清单中的素材 ID 无效。')
      if (!validLayout(asset.layout)) throw new Error(`第 ${pageIndex + 1} 页的排版数据无效。`)
      items.push({
        assetId: asset.assetId,
        pageNumber: pageIndex + 1,
        candidateNumber: assetIndex + 1,
        layout: asset.layout,
      })
    })
  })
  if (!items.length) throw new Error('当前版本没有可导出的成品，请先生成并等待页面完成。')
  if (items.length > MAX_FINISHED) throw new Error(`成品数量超过 ${MAX_FINISHED} 张。`)
  return items
}

/**
 * 下载每张成品原图并打包成「带文字排版」的 ZIP。
 * fetchAsset(assetId) 由调用方注入（走带鉴权的请求），便于测试替换。
 */
export async function buildFinishedZip(manifest, { fetchAsset, createZip, signal } = {}) {
  if (typeof fetchAsset !== 'function' || typeof createZip !== 'function') throw new Error('成品导出缺少必要的加载器。')
  const items = finishedItems(manifest)
  const withImages = []
  for (const item of items) {
    if (signal?.aborted) throw new Error('导出已取消。')
    let image
    try {
      image = await fetchAsset(item.assetId)
    } catch (err) {
      throw new Error(`第 ${item.pageNumber} 页素材读取失败：${err.message || '未知错误'}`)
    }
    if (!(image instanceof Blob) || !image.size) throw new Error(`第 ${item.pageNumber} 页素材为空。`)
    withImages.push({ pageNumber: item.pageNumber, candidateNumber: item.candidateNumber, image, layout: item.layout })
  }
  return createZip(withImages, { signal })
}
