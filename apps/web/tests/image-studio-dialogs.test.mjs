import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { parse, compileScript } from '@vue/compiler-sfc'
import { JSDOM } from 'jsdom'

const dom = new JSDOM('<!doctype html><html><body></body></html>')
for (const key of ['window', 'document', 'Element', 'SVGElement', 'Node', 'getComputedStyle']) globalThis[key] = dom.window[key]
const { createApp, h, nextTick, reactive } = await import('vue')
const pending = () => { let resolve; const promise = new Promise(r => { resolve = r }); return { promise, resolve } }
const flush = async () => { await new Promise(resolve => setTimeout(resolve, 0)); await nextTick() }
let get, post, put, blob
const mocks = { api: { get: (...args) => get(...args), post: (...args) => post(...args), put: (...args) => put(...args) }, fetchBlobUrl: (...args) => blob(...args), downloadAuthenticated: async () => {} }
globalThis.__studioMocks = mocks
async function component(name) {
  const source = readFileSync(new URL(`../src/features/image-studio/${name}.vue`, import.meta.url), 'utf8')
  let code = compileScript(parse(source).descriptor, { id: name, inlineTemplate: true }).content
  code = code.replace(/from ['"]vue['"]/g, `from '${import.meta.resolve('vue')}'`)
  code = code.replace(/import \{[^}]+\} from ['"]\.\.\/\.\.\/api\/client['"]/, 'const { api, fetchBlobUrl, downloadAuthenticated } = globalThis.__studioMocks')
  code = code.replace("from './assetGallery'", `from '${new URL('../src/features/image-studio/assetGallery.js', import.meta.url).href}'`)
  return (await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`)).default
}
const Preview = await component('StudioAssetPreview')
const Handdraw = await component('StudioHanddrawStyle')
function mount(Component, props = {}) {
  const trigger = document.createElement('button'); document.body.appendChild(trigger); trigger.focus()
  const root = document.createElement('div'); document.body.appendChild(root)
  const app = createApp({ render: () => h(Component, props) }); app.mount(root)
  return { root, trigger, close() { app.unmount(); root.remove() } }
}
function click(button) { button.dispatchEvent(new window.MouseEvent('click', { bubbles: true })) }

test('preview interrogates without overwriting original prompt', async () => {
  let payload
  post = async (url, data) => { payload = [url, data]; return { prompt: '反推结果' } }
  const view = mount(Preview, { asset: { id: 'asset', prompt: '原提示词' } })
  click([...view.root.querySelectorAll('button')].find(button => button.textContent === '反推提示词'))
  await flush()
  assert.deepEqual(payload, ['/ai/image-interrogate', { assetId: 'asset', saveToAsset: false }])
  assert.match(view.root.textContent, /原提示词/); assert.match(view.root.textContent, /反推结果/)
  view.close(); view.trigger.remove()
})

test('preview explicitly saves with expected prompt and reports conflicts', async () => {
  const requests = [], saved = []
  post = async () => ({ prompt: '反推结果' })
  put = async (url, data) => { requests.push([url, data]); throw new Error('素材提示词已变更，请重新打开素材后再保存。') }
  const view = mount(Preview, { asset: { id: 'asset', prompt: '原提示词' }, onSaved: value => saved.push(value) })
  try {
    click([...view.root.querySelectorAll('button')].find(button => button.textContent === '反推提示词'))
    await flush()
    assert.equal(requests.length, 0)
    click([...view.root.querySelectorAll('button')].find(button => button.textContent.startsWith('保存为素材提示词')))
    await flush()
    assert.deepEqual(requests[0], ['/ai/image-studio/assets/asset/interrogation', { prompt: '反推结果', expectedPrompt: '原提示词' }])
    assert.match(view.root.textContent, /素材提示词已变更/)
    assert.match(view.root.textContent, /原提示词/)
    assert.deepEqual(saved, [])
    put = async (url, data) => ({ prompt: data.prompt })
    click([...view.root.querySelectorAll('button')].find(button => button.textContent.startsWith('保存为素材提示词')))
    await flush()
    assert.deepEqual(saved, [{ assetId: 'asset', prompt: '反推结果' }])
    assert.match(view.root.textContent, /已保存到素材提示词/)
  } finally { view.close(); view.trigger.remove() }
})

for (const [name, Component, props] of [['preview', Preview, { asset: { id: '1', prompt: 'prompt' } }], ['handdraw', Handdraw, {}]]) {
  test(`${name} traps focus in both directions and restores it on close`, async () => {
    get = async url => url.includes('colors') ? [] : { items: [], pages: 0 }
    const view = mount(Component, props); await flush()
    const buttons = [...view.root.querySelectorAll('button:not(:disabled), input:not(:disabled), select:not(:disabled)')]
    const first = buttons[0], last = buttons.at(-1)
    assert.equal(document.activeElement, first)
    first.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Tab', shiftKey: true, bubbles: true, cancelable: true }))
    assert.equal(document.activeElement, last)
    last.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Tab', bubbles: true, cancelable: true }))
    assert.equal(document.activeElement, first)
    view.trigger.focus(); assert.equal(document.activeElement, first)
    view.close(); assert.equal(document.activeElement, view.trigger); view.trigger.remove()
  })
}

test('handdraw picker discards stale model compositions and binds selection to the current model', async () => {
  const first = pending(), second = pending(), selected = []
  const props = reactive({ modelId: 'model-a', onSelect: value => selected.push(value) })
  get = async url => url.includes('colors') ? [] : { items: [{ number: 'FA-001', generationName: '风格' }], pages: 1 }
  post = async (url, data) => data.modelId === 'model-a' ? first.promise : second.promise
  const view = mount(Handdraw, props)
  try {
    await flush()
    click(view.root.querySelector('.style'))
    props.modelId = 'model-b'; await flush()
    second.resolve({ style: { number: 'FA-001', generationName: '风格' }, promptZh: '新模型' })
    await flush()
    first.resolve({ style: { number: 'FA-001', generationName: '风格' }, promptZh: '旧模型' })
    await flush()
    assert.match(view.root.textContent, /新模型/)
    assert.doesNotMatch(view.root.textContent, /旧模型/)
    click([...view.root.querySelectorAll('button')].find(button => button.textContent === '使用该风格'))
    assert.equal(selected[0].modelId, 'model-b')
  } finally { view.close(); view.trigger.remove() }
})

test('revokes thumbnail URLs returned after unmount', async () => {
  const request = pending(), revoked = []
  const original = URL.revokeObjectURL; URL.revokeObjectURL = value => revoked.push(value)
  get = async url => url.includes('colors') ? [] : { items: [{ number: 1, referenceAvailable: true }], pages: 1 }
  blob = () => request.promise
  try {
    const view = mount(Handdraw); await flush(); view.close()
    request.resolve('blob:late'); await flush()
    assert.deepEqual(revoked, ['blob:late']); view.trigger.remove()
  } finally { URL.revokeObjectURL = original }
})

test('latest search wins over pending search and stale thumbnails are revoked', async () => {
  const first = pending(), thumbnail = pending(), revoked = []
  const original = URL.revokeObjectURL; URL.revokeObjectURL = value => revoked.push(value)
  let count = 0
  get = async url => {
    if (url.includes('colors')) return []
    count++
    if (count === 1) return { items: [{ number: 1, referenceAvailable: true }], pages: 1 }
    if (count === 2) return first.promise
    return { items: [{ number: 3, generationName: '最新' }], pages: 1 }
  }
  blob = () => thumbnail.promise
  try {
    const view = mount(Handdraw); await flush()
    const input = view.root.querySelector('input')
    input.value = '旧'; input.dispatchEvent(new window.Event('input', { bubbles: true }))
    click([...view.root.querySelectorAll('button')].find(button => button.textContent === '搜索'))
    input.value = '新'; input.dispatchEvent(new window.Event('input', { bubbles: true }))
    click([...view.root.querySelectorAll('button')].find(button => button.textContent === '搜索')); await flush()
    first.resolve({ items: [{ number: 2, generationName: '过期' }], pages: 1 })
    thumbnail.resolve('blob:stale'); await flush()
    assert.match(view.root.textContent, /最新/); assert.doesNotMatch(view.root.textContent, /过期/)
    assert.deepEqual(revoked, ['blob:stale'])
    view.close(); view.trigger.remove()
  } finally { URL.revokeObjectURL = original }
})
