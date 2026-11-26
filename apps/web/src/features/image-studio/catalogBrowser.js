// One browser per category; request epochs prevent stale searches and image loads winning races.
export function createCatalogBrowser({ kind, state, get, fetchImage, revoke, limit = 20 }) {
  let epoch = 0, disposed = false
  Object.assign(state, { items: [], images: {}, imageErrors: {}, query: '', offset: 0, limit, total: 0, loading: false, error: '', notice: '' })
  function clearImages() {
    Object.values(state.images).forEach(revoke)
    state.images = {}; state.imageErrors = {}
  }
  async function load(offset = 0) {
    if (disposed) return
    const seq = ++epoch
    state.loading = true; state.error = ''
    const params = new URLSearchParams({ kind, q: state.query, offset: String(offset), limit: String(limit) })
    try {
      const data = await get(`/ai/image-studio/catalog?${params}`)
      if (disposed || seq !== epoch) return
      clearImages()
      state.items = data.items || []; state.total = data.total ?? state.items.length
      state.offset = data.offset ?? offset; state.limit = data.limit ?? limit; state.notice = data.notice || ''
      for (const item of state.items) {
        const path = item.thumbnailUrl
        if (typeof path !== 'string' || !/^\/ai\/image-studio\/catalog\/thumbnail\/[A-Za-z0-9_-]+$/.test(path)) continue
        Promise.resolve().then(() => fetchImage(path)).then(url => {
          if (disposed || seq !== epoch) revoke(url)
          else state.images[item.id] = url
        }).catch(() => { if (!disposed && seq === epoch) state.imageErrors[item.id] = true })
      }
    } catch (err) {
      if (!disposed && seq === epoch) state.error = err.message || '素材目录加载失败'
    } finally {
      if (!disposed && seq === epoch) state.loading = false
    }
  }
  function search(query) { state.query = query.trim(); return load(0) }
  function next() { if (!state.loading && state.offset + state.limit < state.total) return load(state.offset + state.limit) }
  function previous() { if (!state.loading && state.offset > 0) return load(Math.max(0, state.offset - state.limit)) }
  function dispose() { disposed = true; epoch++; clearImages() }
  return { load, search, next, previous, dispose }
}
