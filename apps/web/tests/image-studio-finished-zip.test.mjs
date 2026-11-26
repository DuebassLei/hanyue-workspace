import test from 'node:test'
import assert from 'node:assert/strict'
import JSZip from 'jszip'
import { createFinishedZip } from '../src/features/image-studio/finishedZip.js'

const png = (text = '') => new Blob([Uint8Array.from([137, 80, 78, 71, 13, 10, 26, 10]), text], { type: 'image/png' })
const page = (pageNumber, text) => ({ pageNumber, candidateNumber: 1, image: new Blob(['source'], { type: 'image/png' }), layout: { crop: 'square', layers: [{ text, position: 'center', color: '#ffffff', size: 5 }] } })

test('packages finished PNGs in page order with explicit edited names', async () => {
  const calls = []
  const render = async (image, layout) => { calls.push(layout.layers[0].text); return png(layout.layers[0].text) }
  const zip = await createFinishedZip([page(2, 'two'), page(1, 'one')], { render })
  const archive = await JSZip.loadAsync(await zip.arrayBuffer())
  assert.deepEqual(Object.keys(archive.files), ['01-01-edited.png', '02-01-edited.png'])
  assert.deepEqual(await archive.file('01-01-edited.png').async('uint8array'), new Uint8Array(await png('one').arrayBuffer()))
  assert.deepEqual(calls, ['one', 'two'])
})

test('rejects duplicate entries and invalid or excessive sources before rendering', async () => {
  let calls = 0
  const render = async () => { calls++; return new Blob(['png'], { type: 'image/png' }) }
  await assert.rejects(createFinishedZip([page(1, 'a'), page(1, 'b')], { render }), /重复/)
  await assert.rejects(createFinishedZip(Array.from({ length: 31 }, (_, i) => page(i + 1, 'a')), { render }), /30/)
  await assert.rejects(createFinishedZip([{ ...page(1, 'a'), image: new Blob(['x'], { type: 'text/html' }) }], { render }), /图片无效/)
  await assert.rejects(createFinishedZip([{ ...page(1, 'a'), layout: { layers: [{ text: 'x' }] } }], { render }), /图层无效/)
  assert.equal(calls, 0)
})

test('rendering failures and cancellation abort the entire archive', async () => {
  let calls = 0
  await assert.rejects(createFinishedZip([page(1, 'a'), page(2, 'b')], { render: async () => { calls++; throw new Error('broken') } }), /第 1 页候选 1 导出失败：broken/)
  assert.equal(calls, 1)
  const controller = new AbortController()
  await assert.rejects(createFinishedZip([page(1, 'a')], { signal: controller.signal, render: async () => { controller.abort(); return new Blob(['x'], { type: 'image/png' }) } }), /取消/)
})

test('rejects forged PNG output and byte budgets', async () => {
  await assert.rejects(createFinishedZip([page(1, 'x')], { render: async () => new Blob(['not a png'], { type: 'image/png' }) }), /PNG/)
  const oversized = new Blob([new Uint8Array(32 * 1024 * 1024 + 1)], { type: 'image/png' })
  await assert.rejects(createFinishedZip([{ ...page(1, 'x'), image: oversized }]), /32 MB/)
  await assert.rejects(createFinishedZip([page(1, 'x')], { render: async () => oversized }), /32 MB/)
})

test('default renderer uses shared canvas drawing and releases URL on success and failure', async () => {
  const old = { URL: globalThis.URL, Image: globalThis.Image, document: globalThis.document }
  const revoked = []; const draws = []; let decodeFails = false; let canvas
  globalThis.URL = { createObjectURL: () => 'blob:source', revokeObjectURL: value => revoked.push(value) }
  globalThis.Image = class { naturalWidth = 400; naturalHeight = 200; set src(value) { queueMicrotask(() => decodeFails ? this.onerror() : this.onload()) } }
  globalThis.document = { createElement: () => canvas = { width: 0, height: 0, getContext: () => ({ drawImage: (...args) => draws.push(args), strokeText() {}, fillText() {} }), toBlob: callback => callback(png()) } }
  try {
    await createFinishedZip([page(1, 'a')])
    assert.deepEqual(draws[0].slice(1), [100, 0, 200, 200, 0, 0, 200, 200])
    assert.equal(canvas.width, 0); assert.deepEqual(revoked, ['blob:source'])
    decodeFails = true
    await assert.rejects(createFinishedZip([page(1, 'a')]), /图片无法解码/)
    assert.equal(revoked.length, 2)
  } finally { Object.assign(globalThis, old) }
})
