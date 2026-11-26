import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { parse, compileScript } from '@vue/compiler-sfc'
import { JSDOM } from 'jsdom'
const dom = new JSDOM('<!doctype html><html><body></body></html>')
for (const key of ['window', 'document', 'Element', 'SVGElement', 'Node']) globalThis[key] = dom.window[key]
const { createApp, h, nextTick } = await import('vue')
const requests = []
globalThis.__historyApi = { get: async url => {
  requests.push(url)
  if (url.includes('processing')) return { items: [{ id: 'old', status: 'failed', operation: 'resize', results: [] }], nextCursor: null }
  if (url.includes('cursor=')) return { items: [{ id: 'older', status: 'failed', results: [] }], nextCursor: null }
  return { items: [{ id: 'new', status: 'succeeded', prompt: 'snapshot', results: [{ id: 'asset', asset: { id: 'asset', originalName: 'old.png' } }] }], nextCursor: 'next' }
} }
const source = readFileSync(new URL('../src/features/image-studio/StudioLegacyHistory.vue', import.meta.url), 'utf8')
let code = compileScript(parse(source).descriptor, { id: 'history', inlineTemplate: true }).content
code = code.replace(/from ['"]vue['"]/g, `from '${import.meta.resolve('vue')}'`)
code = code.replace(/import \{ api \} from ['"]\.\.\/\.\.\/api\/client['"]/, 'const api = globalThis.__historyApi')
const History = (await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`)).default
const flush = async () => { await new Promise(resolve => setTimeout(resolve, 0)); await nextTick() }
const click = (root, text) => [...root.querySelectorAll('button')].find(b => b.textContent.includes(text)).click()

test('history previews old results, paginates and switches to legacy processing', async () => {
  const selected = []
  const root = document.createElement('div'); document.body.appendChild(root)
  const app = createApp({ render: () => h(History, { onPreview: value => selected.push(value) }) }); app.mount(root)
  try {
    await flush()
    assert.match(root.textContent, /snapshot/)
    click(root, '查看结果'); assert.equal(selected[0].id, 'asset')
    click(root, '加载更早'); await flush()
    assert.match(root.textContent, /older/)
    click(root, '旧版图片处理'); await flush()
    assert.match(root.textContent, /resize/); assert.doesNotMatch(root.textContent, /older/)
    assert.match(requests[1], /cursor=next/); assert.match(requests[2], /category=processing/)
  } finally { app.unmount(); root.remove() }
})

test('exposed refresh queues during loading and keeps the task snapshot distinct', async () => {
  const originalGet = globalThis.__historyApi.get
  const selected = []
  let resolveInitial
  let calls = 0
  globalThis.__historyApi.get = () => {
    calls++
    if (calls === 1) return new Promise(resolve => { resolveInitial = resolve })
    return Promise.resolve({ items: [{ id: 'job', status: 'succeeded', prompt: 'snapshot', results: [{ id: 'asset', asset: { id: 'asset', prompt: 'updated' } }] }], nextCursor: null })
  }
  const root = document.createElement('div'); document.body.appendChild(root)
  let history
  const app = createApp({ render: () => h(History, { ref: value => { history = value }, onPreview: value => selected.push(value) }) })
  app.mount(root)
  try {
    history.refresh()
    history.refresh()
    assert.equal(calls, 1)
    resolveInitial({ items: [], nextCursor: null })
    await flush()
    assert.equal(calls, 2)
    assert.match(root.textContent, /任务提交提示词快照：snapshot/)
    click(root, '查看结果')
    assert.equal(selected[0].prompt, 'updated')
    await history.refresh()
    assert.equal(calls, 3)
  } finally { app.unmount(); root.remove(); globalThis.__historyApi.get = originalGet }
})
