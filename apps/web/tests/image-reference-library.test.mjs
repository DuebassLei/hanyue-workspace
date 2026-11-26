import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { parse, compileScript } from '@vue/compiler-sfc'
import { JSDOM } from 'jsdom'
import { createCatalogBrowser } from '../src/features/image-studio/catalogBrowser.js'

const dom = new JSDOM('<!doctype html><html><body></body></html>')
for (const key of ['window', 'document', 'Element', 'SVGElement', 'Node']) globalThis[key] = dom.window[key]
const { createApp, h, nextTick } = await import('vue')
const source = readFileSync(new URL('../src/features/image-studio/ReferenceCatalog.vue', import.meta.url), 'utf8')
let code = compileScript(parse(source).descriptor, { id: 'reference', inlineTemplate: true }).content
code = code.replace(/from ['"]vue['"]/g, `from '${import.meta.resolve('vue')}'`)
code = code.replace("import { api, fetchBlobUrl } from '../../api/client'", 'const api = { get: (...args) => globalThis.__refGet(...args) }; const fetchBlobUrl = (...args) => globalThis.__refBlob(...args)')
code = code.replace("import { createCatalogBrowser } from './catalogBrowser'", 'const createCatalogBrowser = globalThis.__refBrowser')
globalThis.__refBrowser = createCatalogBrowser
const Component = (await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`)).default
const flush = async () => { await new Promise(resolve => setTimeout(resolve, 0)); await nextTick() }

test('资源库按分类展示、切换并回收缩略图', async () => {
  const calls = [], revoked = []
  const original = URL.revokeObjectURL; URL.revokeObjectURL = url => revoked.push(url)
  globalThis.__refGet = async path => { calls.push(path); const kind = new URLSearchParams(path.split('?')[1]).get('kind'); return { items: [{ id: kind, name: `${kind}素材`, prompt: '文字描述', thumbnailUrl: '/ai/image-studio/catalog/thumbnail/abc' }], total: 1 } }
  globalThis.__refBlob = async () => 'blob:preview'
  const root = document.createElement('div'); document.body.appendChild(root)
  const { ref } = await import('vue'); const kind = ref('color')
  const app = createApp({ render: () => h(Component, { kind: kind.value }) }); app.mount(root)
  await flush(); assert.match(root.textContent, /color素材/); assert.equal(root.querySelector('img').src, 'blob:preview')
  kind.value = 'layout'; await flush(); assert.match(root.textContent, /layout素材/); assert.match(calls[1], /kind=layout/)
  app.unmount(); root.remove(); assert.equal(revoked.length, 2); URL.revokeObjectURL = original
})

test('资源库入口保留手绘兼容路径并使用已有权限', () => {
  const router = readFileSync(new URL('../src/router.js', import.meta.url), 'utf8')
  const seed = readFileSync(new URL('../../api/app/services/rbac_service.py', import.meta.url), 'utf8')
  assert.match(router, /path: '\/image-references'.*permission: 'images.use'/)
  assert.match(router, /path: '\/handdraw'.*permission: 'prompts.use'/)
  assert.match(seed, /_page\("image-references".*"images.use"\)/)
  assert.match(seed, /_page\("handdraw".*"prompts.use"\)/)
  const view = readFileSync(new URL('../src/views/ImageReferenceLibraryView.vue', import.meta.url), 'utf8')
  assert.match(view, /<h1>图片资源库<\/h1>/)
  assert.match(view, /\['style', '画风'\]/)
  assert.doesNotMatch(view, /\['sceneStyle',/)
  assert.match(seed, /menu\.label == "图片参考资源库"/)
})
