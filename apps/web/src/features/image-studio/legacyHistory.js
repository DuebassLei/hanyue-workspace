// /jobs paginates all background jobs, so retain the server cursor even when
// the current page contains no image jobs.
export function historyPage(data, assets) {
  const byId = new Map((Array.isArray(assets) ? assets : []).map(asset => [asset.id, asset]))
  return (Array.isArray(data?.items) ? data.items : [])
    .filter(job => job.kind === 'image-generation')
    .map(job => {
      const ids = Array.isArray(job.result?.assetIds) ? job.result.assetIds : []
      const results = ids.map(id => ({ id, asset: byId.get(id) || null }))
      const prompt = results.find(item => item.asset?.prompt)?.asset.prompt || ''
      return { ...job, results, prompt }
    })
}
