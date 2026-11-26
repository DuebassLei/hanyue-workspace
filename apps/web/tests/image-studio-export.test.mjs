import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { parse, compileScript } from '@vue/compiler-sfc'
import { JSDOM } from 'jsdom'

const dom = new JSDOM('<!doctype html><html><body></body></html>', { url: 'http://localhost' })
for (const key of ['window', 'document', 'Element', 'SVGElement', 'Node']) globalThis[key] = dom.window[key]
const { createApp, nextTick, ref, h } = await import('vue')
const source = readFileSync(new URL('../src/features/image-studio/StudioImageExport.vue', import.meta.url), 'utf8')
const descriptor = parse(source).descriptor
let code = compileScript(descriptor, { id: 'export-test', inlineTemplate: true }).content
code = code.replace(/from ['"]vue['"]/g, `from '${import.meta.resolve('vue')}'`)
code = code.replace(/from ['"]\.\/layoutRender\.js['"]/g, `from '${new URL('../src/features/image-studio/layoutRender.js', import.meta.url).href}'`)
code = code.replace("import { api, fetchBlobUrl } from '../../api/client'", "const fetchBlobUrl = (...args) => globalThis.__fetchBlobUrl(...args); const api = { get: async () => ({ revision: 0, layers: [] }), put: async () => ({ revision: 1 }) }")
code = code.replace("import { onBeforeRouteLeave } from 'vue-router'", 'const onBeforeRouteLeave = () => {}')
code = code.replace("import { confirm } from '../../ui/feedback'", 'const confirm = async () => true')
const Component = (await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`)).default
const flush = async () => { await Promise.resolve(); await Promise.resolve(); await nextTick(); await Promise.resolve(); await nextTick() }

function setup() {
  const revoked = []; const pending = []; const images = []; const calls = []
  globalThis.__fetchBlobUrl = path => new Promise((resolve, reject) => pending.push({ path, resolve, reject }))
  globalThis.URL.createObjectURL = () => 'blob:output'
  globalThis.URL.revokeObjectURL = url => revoked.push(url)
  globalThis.Image = class { constructor() { images.push(this); this.naturalWidth = 400; this.naturalHeight = 200 } set src(value) { this.url = value } }
  const ctx = { drawImage: (...args) => calls.push(['image', ...args]), fillText(...args) { calls.push(['fill', ...args, this.fillStyle, this.font]) }, strokeText: (...args) => calls.push(['stroke', ...args]) }
  dom.window.HTMLCanvasElement.prototype.getContext = () => ctx
  dom.window.HTMLCanvasElement.prototype.toBlob = callback => callback(null)
  const root = document.createElement('div'); document.body.appendChild(root)
  const assetId = ref('first'); const component = ref(null)
  const app = createApp({ render: () => h(Component, { assetId: assetId.value, ref: component }) }); app.mount(root)
  return { app, root, assetId, component, pending, images, calls, revoked }
}

test('dirty layout warns on browser unload and clears after save', async () => {
  const s = setup(); await flush()
  assert.equal(s.component.value.hasUnsavedChanges(), false)
  const input = s.root.querySelector('input[type=text]'); input.value = '未保存'; input.dispatchEvent(new window.Event('input')); await flush()
  assert.equal(s.component.value.hasUnsavedChanges(), true)
  const event = new window.Event('beforeunload', { cancelable: true }); window.dispatchEvent(event)
  assert.equal(event.defaultPrevented, true)
  const save = [...s.root.querySelectorAll('button')].find(button => button.textContent === '保存排版')
  save.click(); await flush()
  assert.equal(s.component.value.hasUnsavedChanges(), false)
  s.app.unmount(); s.root.remove()
})

test('center crop previews square and portrait dimensions', async () => {
  const s = setup(); s.pending[0].resolve('blob:first'); await flush(); s.images[0].onload(); await flush()
  const select = s.root.querySelector('[aria-label="裁切比例"]')
  select.value = 'square'; select.dispatchEvent(new window.Event('change')); await flush()
  assert.equal(s.root.querySelector('canvas').width, 200)
  assert.equal(s.root.querySelector('canvas').height, 200)
  assert.deepEqual(s.calls.filter(c => c[0] === 'image').at(-1).slice(2), [100, 0, 200, 200, 0, 0, 200, 200])
  assert.equal(s.component.value.hasUnsavedChanges(), true)
  select.value = '4:5'; select.dispatchEvent(new window.Event('change')); await flush()
  assert.equal(s.root.querySelector('canvas').width, 160)
  assert.equal(s.root.querySelector('canvas').height, 200)
  s.app.unmount(); s.root.remove()
})

test('renders image and user text', async () => {
  const s = setup(); assert.equal(s.pending[0].path, '/assets/first/raw')
  s.pending[0].resolve('blob:first'); await flush(); s.images[0].onload(); await flush()
  assert.ok(s.calls.some(call => call[0] === 'image'))
  const input = s.root.querySelector('input[type=text]'); input.value = '你好'; input.dispatchEvent(new window.Event('input')); await flush()
  assert.ok(s.calls.some(call => call[0] === 'fill' && call[1] === '你好'))
  s.app.unmount(); s.root.remove()
})

test('edits and removes independent text layers in drawing order', async () => {
  const s = setup(); s.pending[0].resolve('blob:first'); await flush(); s.images[0].onload(); await flush()
  const set = (el, value, event = 'input') => { el.value = value; el.dispatchEvent(new window.Event(event)) }
  set(s.root.querySelector('input[type=text]'), 'First')
  s.root.querySelector('.add-layer').click(); await flush()
  let layers = s.root.querySelectorAll('fieldset')
  assert.equal(layers.length, 2)
  set(layers[1].querySelector('input[type=text]'), 'Second')
  set(layers[1].querySelector('select'), 'top', 'change')
  set(layers[1].querySelector('input[type=color]'), '#ff0000')
  set(layers[1].querySelector('input[type=number]'), '10')
  s.calls.length = 0; await flush()
  assert.deepEqual(s.calls.filter(call => call[0] === 'fill').map(call => [call[1], call[3], call[5], call[6]]), [
    ['First', 180, '#ffffff', 'bold 12px sans-serif'], ['Second', 20, '#ff0000', 'bold 20px sans-serif']
  ])
  layers[0].querySelector('button').click(); s.calls.length = 0; await flush()
  layers = s.root.querySelectorAll('fieldset'); assert.equal(layers.length, 1)
  assert.equal(layers[0].querySelector('input[type=text]').value, 'Second')
  assert.deepEqual(s.calls.filter(call => call[0] === 'fill').map(call => call[1]), ['Second'])
  layers[0].querySelector('button').click(); s.calls.length = 0; await flush()
  assert.equal(s.root.querySelectorAll('fieldset').length, 0)
  assert.ok(s.calls.some(call => call[0] === 'image'))
  assert.equal(s.calls.filter(call => call[0] === 'fill').length, 0)
  s.app.unmount(); s.root.remove()
})

test('rejects oversized images without drawing', async () => {
  const s = setup(); s.pending[0].resolve('blob:large'); await flush()
  s.images[0].naturalWidth = 8193; s.images[0].onload(); await flush()
  assert.match(s.root.textContent, /图片尺寸超过/); assert.equal(s.calls.length, 0)
  assert.equal(s.root.querySelector('.download').disabled, true)
  s.app.unmount(); s.root.remove()
})

test('switch and unmount release object URLs and ignore stale responses', async () => {
  const s = setup(); s.assetId.value = 'second'; await flush()
  s.pending[0].resolve('blob:stale'); await flush(); assert.ok(s.revoked.includes('blob:stale'))
  s.pending[1].resolve('blob:second'); await flush(); s.images[0].onload(); await flush()
  s.app.unmount(); assert.ok(s.revoked.includes('blob:second')); s.root.remove()
})

test('ignores an image decoded after switching assets', async () => {
  const s = setup(); s.pending[0].resolve('blob:first'); await flush()
  s.assetId.value = 'second'; await flush()
  s.pending[1].resolve('blob:second'); await flush()
  s.images[1].onload(); await flush(); s.calls.length = 0
  s.images[0].onload(); await flush()
  assert.equal(s.calls.length, 0)
  assert.ok(s.revoked.includes('blob:first'))
  s.app.unmount(); assert.ok(s.revoked.includes('blob:second')); s.root.remove()
})

test('downloads the composed canvas as PNG', async () => {
  const s = setup(); s.pending[0].resolve('blob:first'); await flush(); s.images[0].onload(); await flush()
  let type; let downloaded
  dom.window.HTMLCanvasElement.prototype.toBlob = (callback, format) => { type = format; callback(new Blob(['png'])) }
  const originalClick = dom.window.HTMLAnchorElement.prototype.click
  dom.window.HTMLAnchorElement.prototype.click = function () { downloaded = [this.href, this.download] }
  try {
    s.root.querySelector('.download').click()
    assert.equal(type, 'image/png')
    assert.deepEqual(downloaded, ['blob:output', 'image-studio-edited.png'])
  } finally {
    dom.window.HTMLAnchorElement.prototype.click = originalClick
    s.app.unmount(); s.root.remove()
  }
})

test('does not download an old image after switching assets during encoding', async () => {
  const s = setup(); s.pending[0].resolve('blob:first'); await flush(); s.images[0].onload(); await flush()
  let complete; let clicks = 0
  dom.window.HTMLCanvasElement.prototype.toBlob = callback => { complete = callback }
  const originalClick = dom.window.HTMLAnchorElement.prototype.click
  dom.window.HTMLAnchorElement.prototype.click = () => { clicks++ }
  try {
    s.root.querySelector('.download').click()
    s.assetId.value = 'second'; await flush()
    complete(new Blob(['png'])); await flush()
    assert.equal(clicks, 0)
  } finally { dom.window.HTMLAnchorElement.prototype.click = originalClick; s.app.unmount(); s.root.remove() }
})

test('reports thrown PNG encoding errors', async () => {
  const s = setup(); s.pending[0].resolve('blob:first'); await flush(); s.images[0].onload(); await flush()
  dom.window.HTMLCanvasElement.prototype.toBlob = () => { throw new Error('encoding failed') }
  s.root.querySelector('.download').click(); await flush()
  assert.match(s.root.textContent, /导出失败/)
  s.app.unmount(); s.root.remove()
})

test('allows retry after failed PNG encoding', async () => {
  const s = setup(); s.pending[0].resolve('blob:first'); await flush(); s.images[0].onload(); await flush()
  let attempts = 0
  dom.window.HTMLCanvasElement.prototype.toBlob = callback => { attempts++; callback(attempts === 1 ? null : new Blob(['png'])) }
  const originalClick = dom.window.HTMLAnchorElement.prototype.click; let downloads = 0
  dom.window.HTMLAnchorElement.prototype.click = () => { downloads++ }
  try {
    const button = s.root.querySelector('.download'); button.click(); await flush()
    assert.equal(button.disabled, false)
    button.click(); await flush()
    assert.equal(downloads, 1)
  } finally { dom.window.HTMLAnchorElement.prototype.click = originalClick; s.app.unmount(); s.root.remove() }
})

test('reports failed PNG encoding', async () => {
  const s = setup(); s.pending[0].resolve('blob:first'); await flush(); s.images[0].onload(); await flush()
  s.root.querySelector('.download').click(); await flush()
  assert.match(s.root.textContent, /导出失败/)
  s.app.unmount(); s.root.remove()
})
