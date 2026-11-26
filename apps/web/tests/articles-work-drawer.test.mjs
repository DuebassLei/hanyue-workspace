import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { parse, compileScript } from '@vue/compiler-sfc'
import { JSDOM } from 'jsdom'

const dom = new JSDOM('<!doctype html><html><body></body></html>', { url: 'http://localhost' })
for (const key of ['window', 'document', 'Element', 'SVGElement', 'Node', 'getComputedStyle']) globalThis[key] = dom.window[key]
const { createApp, h, nextTick, reactive } = await import('vue')
globalThis.__articleVue = { h }
const flush = async () => { await new Promise(resolve => setTimeout(resolve, 0)); await nextTick() }
let get, download

globalThis.__articleDrawerMocks = {
  api: { get: (...args) => get(...args) },
  downloadAuthenticated: (...args) => download(...args),
}

const source = readFileSync(new URL('../src/features/articles/ArticleDetailDrawer.vue', import.meta.url), 'utf8')
let code = compileScript(parse(source).descriptor, { id: 'article-detail-drawer', inlineTemplate: true }).content
code = code.replace(/from ['"]vue['"]/g, `from '${import.meta.resolve('vue')}'`)
code = code.replace(/import \{ NButton, NDrawer, NDrawerContent, NEmpty, NSpin \} from ['"]naive-ui['"]/, "const h = globalThis.__articleVue.h; const wrap = (tag) => (props, { slots }) => h(tag, {}, slots.default?.()); const NButton = wrap('button'); const NDrawer = (props, { slots }) => props.show ? h('aside', {}, slots.default?.()) : null; const NDrawerContent = wrap('section'); const NEmpty = (props) => h('p', props.description); const NSpin = wrap('span')")
code = code.replace(/import \{ api, downloadAuthenticated \} from ['"]\.\.\/\.\.\/api\/client['"]/, 'const { api, downloadAuthenticated } = globalThis.__articleDrawerMocks')
const Drawer = (await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`)).default

function mount(props) {
  const root = document.createElement('div'); document.body.appendChild(root)
  const app = createApp({ setup: () => () => h(Drawer, props) }); app.mount(root)
  return { root, close() { app.unmount(); root.remove() } }
}

const article = { id: 'article/id', title: '测试稿件', archived: false }
const detail = {
  item: { currentVersionId: 'v2', title: '测试稿件' },
  versions: [
    { id: 'v2', versionNo: 2, title: '新标题', body: 'updated body', sourceType: 'manual', createdAt: '2026-10-01T09:00:00Z' },
    { id: 'v1', versionNo: 1, title: '旧标题', body: 'older body', sourceType: 'ai', createdAt: '2026-09-30T09:00:00Z' },
  ],
  variants: [{ id: 'variant-1', title: '公众号稿', platform: 'wechat_official', status: 'draft' }],
}

test('loads metadata and bounded originality history, and omits publishing lookup without permission', async () => {
  const requests = []
  get = async url => {
    requests.push(url)
    if (url.startsWith('/content/')) return detail
    if (url.startsWith('/originality/')) return { items: [{ analysisId: 'analysis-1', totalScore: 82, analyzedAt: '2026-10-01T10:00:00Z' }] }
    throw new Error(`Unexpected request ${url}`)
  }
  const view = mount({ open: true, article, canViewPublishing: false })
  try {
    await flush(); await flush()
    assert.deepEqual(requests, [
      '/content/article%2Fid',
      '/originality/v2/history?limit=3',
      '/originality/v1/history?limit=3',
    ])
    assert.match(view.root.textContent, /版本时间线/)
    assert.match(view.root.textContent, /v2 · 新标题/)
    assert.match(view.root.textContent, /原创度 82/)
    assert.match(view.root.textContent, /平台稿件/)
    assert.doesNotMatch(requests.join(' '), /publishing/)
  } finally { view.close() }
})

test('loads publish status only with permission and provides report download for an existing analysis', async () => {
  const requests = [], downloads = []
  get = async url => {
    requests.push(url)
    if (url.startsWith('/content/')) return detail
    if (url.startsWith('/originality/')) return { items: [{ analysisId: 'analysis-1', totalScore: 82, analyzedAt: '2026-10-01T10:00:00Z' }] }
    if (url.startsWith('/publishing/')) return [{ id: 'job-1', status: 'succeeded' }]
    throw new Error(`Unexpected request ${url}`)
  }
  download = async (...args) => downloads.push(args)
  const view = mount({ open: true, article, canViewPublishing: true })
  try {
    await flush(); await flush()
    assert.ok(requests.some(url => url === '/publishing/jobs?contentItemId=article%2Fid&limit=5'))
    assert.match(view.root.textContent, /已发布/)
    const button = [...view.root.querySelectorAll('button')].find(node => node.textContent.includes('下载原创度报告'))
    assert.ok(button)
    button.dispatchEvent(new window.MouseEvent('click', { bubbles: true }))
    await flush()
    assert.deepEqual(downloads, [['/originality/analysis-1/report/markdown', '原创度报告-v2.md']])
  } finally { view.close() }
})

test('distinguishes workflow lookup failures from empty histories and publish queues', async () => {
  get = async url => {
    if (url.startsWith('/content/')) return detail
    throw new Error('service unavailable')
  }
  const view = mount({ open: true, article, canViewPublishing: true })
  try {
    await flush(); await flush()
    assert.match(view.root.textContent, /检测记录读取失败/)
    assert.match(view.root.textContent, /发布任务读取失败/)
    assert.doesNotMatch(view.root.textContent, /尚未检测/)
    assert.doesNotMatch(view.root.textContent, /暂无发布任务/)
  } finally { view.close() }
})

test('does not display a stale article detail when selection changes during loading', async () => {
  let resolveFirst
  get = async url => {
    if (url === '/content/first') return new Promise(resolve => { resolveFirst = resolve })
    if (url === '/content/second') return { ...detail, item: { title: '第二篇' }, versions: [], variants: [] }
    if (url.startsWith('/originality/')) return { items: [] }
    throw new Error(`Unexpected request ${url}`)
  }
  const props = reactive({ open: true, article: { id: 'first', title: '第一篇' }, canViewPublishing: false })
  const view = mount(props)
  try {
    await flush()
    props.article = { id: 'second', title: '第二篇' }
    await flush(); await flush()
    resolveFirst({ ...detail, item: { title: '第一篇' }, versions: [], variants: [] })
    await flush()
    assert.doesNotMatch(view.root.textContent, /v2 · 新标题/)
    assert.match(view.root.textContent, /还没有保存的版本/)
  } finally { view.close() }
})

test('article list title actions open the drawer while dedicated action remains direct', () => {
  const viewSource = readFileSync(new URL('../src/views/ArticlesView.vue', import.meta.url), 'utf8')
  assert.match(viewSource, /@click="openDetail\(row\)"/)
  assert.match(viewSource, /@click="enterStudio\(row\)"/)
  assert.match(viewSource, /@open-paper="openArticlePaper"/)
  assert.match(viewSource, /@open-publishing="openArticlePublishing"/)
})
