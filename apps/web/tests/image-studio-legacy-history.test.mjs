import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { parse, compileScript } from '@vue/compiler-sfc'
import { JSDOM } from 'jsdom'
import { historyPage } from '../src/features/image-studio/legacyHistory.js'

test('history keeps image job status and errors when snapshots are missing', () => {
  const [job] = historyPage({ items: [
    { id: 'other', kind: 'publish' },
    { id: 'failed', kind: 'image-generation', status: 'failed', errorCode: 'provider_error', errorMessage: 'failed', result: {} },
  ] }, [])
  assert.equal(job.id, 'failed')
  assert.equal(job.status, 'failed')
  assert.equal(job.errorCode, 'provider_error')
  assert.equal(job.errorMessage, 'failed')
  assert.equal(job.prompt, '')
  assert.deepEqual(job.results, [])
})

test('history maps available results and marks missing assets without fabricating a prompt', () => {
  const [job] = historyPage({ items: [{ id: '1', kind: 'image-generation', result: { assetIds: ['missing', 'found'] } }] }, [
    { id: 'found', prompt: 'actual prompt', url: '/signed' },
  ])
  assert.equal(job.results[0].asset, null)
  assert.equal(job.results[1].asset.url, '/signed')
  assert.equal(job.prompt, 'actual prompt')
  assert.equal(historyPage({ items: [{ kind: 'image-generation', result: { assetIds: ['missing'] } }] }, [])[0].prompt, '')
})

test('a mixed page can have no matching jobs without implying pagination has ended', () => {
  const page = { items: [{ kind: 'other' }], nextCursor: 'next' }
  assert.deepEqual(historyPage(page, []), [])
  assert.equal(page.nextCursor, 'next')
})

const dom = new JSDOM('<!doctype html><html><body></body></html>')
for (const key of ['window', 'document', 'Element', 'SVGElement', 'Node']) globalThis[key] = dom.window[key]
const { createApp, h, nextTick } = await import('vue')
function compile(name, replacements) {
  const source = readFileSync(new URL(`../src/features/image-studio/${name}.vue`, import.meta.url), 'utf8')
  let code = compileScript(parse(source).descriptor, { id: name, inlineTemplate: true }).content
  code = code.replace(/from ['"]vue['"]/g, `from '${import.meta.resolve('vue')}'`)
  for (const [from, to] of replacements) code = code.replace(from, to)
  return import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`).then(module => module.default)
}
const Thumbnail = await compile('StudioHistoryThumbnail', [["import { fetchBlobUrl } from '../../api/client'", 'const fetchBlobUrl = (...args) => globalThis.__historyBlob(...args)']])
globalThis.__historyThumbnail = Thumbnail
const History = await compile('StudioLegacyHistory', [["import { api } from '../../api/client'", 'const api = { get: (...args) => globalThis.__historyGet(...args) }'], ["import StudioHistoryThumbnail from './StudioHistoryThumbnail.vue'", 'const StudioHistoryThumbnail = globalThis.__historyThumbnail']])
const flush = async () => { await new Promise(resolve => setTimeout(resolve, 0)); await nextTick() }
function mount(component, props = {}) {
  const root = document.createElement('div'); document.body.appendChild(root)
  const app = createApp({ render: () => h(component, props) }); app.mount(root)
  return { root, cleanup() { app.unmount(); root.remove() } }
}
function button(root, text) { return [...root.querySelectorAll('button')].find(el => el.textContent.includes(text)) }

test('历史结果使用认证图片并预览，缺失素材和分页保留', async () => {
  const paths = []; const calls = []; const previews = []; const revoked = []
  const originalRevoke = URL.revokeObjectURL; URL.revokeObjectURL = value => revoked.push(value)
  globalThis.__historyBlob = async path => { paths.push(path); return 'blob:history' }
  globalThis.__historyGet = async path => {
    calls.push(path)
    if (path.includes('cursor=')) return { items: [{ id: 'second', status: 'failed', results: [] }], nextCursor: null }
    return { items: [{ id: 'first', status: 'succeeded', prompt: '原提示词', results: [{ id: 'one', asset: { id: 'asset 1', originalName: '图.png' } }, { id: 'missing', asset: null }] }], nextCursor: 'next+page' }
  }
  const { root, cleanup } = mount(History, { onPreview: asset => previews.push(asset) }); await flush()
  assert.deepEqual(paths, ['/assets/asset%201/raw'])
  assert.equal(root.querySelector('img').getAttribute('src'), 'blob:history')
  assert.match(root.textContent, /原提示词/); assert.match(root.textContent, /可能已删除或无权访问/)
  button(root, '图.png').click(); assert.equal(previews[0].id, 'asset 1')
  button(root, '加载更早任务').click(); await flush()
  assert.match(calls[1], /cursor=next%2Bpage/); assert.match(root.textContent, /失败/)
  cleanup(); assert.deepEqual(revoked, ['blob:history']); URL.revokeObjectURL = originalRevoke
})

test('加载和错误可见，切换分类重新获取', async () => {
  let resolve; const calls = []
  globalThis.__historyGet = path => { calls.push(path); return new Promise(done => { resolve = done }) }
  const { root, cleanup } = mount(History)
  await nextTick()
  assert.match(root.querySelector('[role=status]').textContent, /加载/)
  resolve({ items: [], nextCursor: null }); await flush()
  assert.match(root.textContent, /没有记录/)
  button(root, '旧版图片处理任务').click(); await nextTick()
  assert.match(calls[1], /category=processing/)
  resolve({ items: [], nextCursor: null }); await flush()
  globalThis.__historyGet = async () => { throw new Error('无权访问') }
  button(root, '刷新').click(); await flush()
  assert.match(root.querySelector('[role=alert]').textContent, /无权访问/)
  cleanup()
})

test('图片失败及卸载后的迟到响应安全处理', async () => {
  let resolve; const revoked = []; const originalRevoke = URL.revokeObjectURL
  URL.revokeObjectURL = value => revoked.push(value)
  globalThis.__historyBlob = () => new Promise(done => { resolve = done })
  const first = mount(Thumbnail, { assetId: 'id' }); assert.match(first.root.textContent, /加载中/)
  first.cleanup(); resolve('blob:late'); await flush(); assert.deepEqual(revoked, ['blob:late'])
  globalThis.__historyBlob = async () => { throw new Error('403') }
  const second = mount(Thumbnail, { assetId: 'id' }); await flush(); assert.match(second.root.textContent, /图片加载失败/)
  second.cleanup(); URL.revokeObjectURL = originalRevoke
})
