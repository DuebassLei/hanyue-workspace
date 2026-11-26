import test from 'node:test'
import assert from 'node:assert/strict'
import { createCatalogBrowser } from '../src/features/image-studio/catalogBrowser.js'

const tick = () => new Promise(resolve => setTimeout(resolve, 0))
test('search resets pagination and stale responses cannot overwrite results', async () => {
  const pending = []
  const state = {}; const calls = []
  const browser = createCatalogBrowser({ kind: 'pose', state, get: path => { calls.push(path); return new Promise(resolve => pending.push(resolve)) }, fetchImage: async () => 'blob:x', revoke: () => {} })
  const first = browser.load(); const second = browser.search('猫 & 狗')
  assert.match(calls[1], /q=%E7%8C%AB\+%26\+%E7%8B%97/)
  assert.match(calls[1], /offset=0/)
  pending[1]({ items: [{ id: 'new', name: '猫' }], total: 42, offset: 0, limit: 20 }); await second
  pending[0]({ items: [{ id: 'old' }], total: 1, offset: 0, limit: 20 }); await first
  assert.equal(state.items[0].id, 'new')
  const next = browser.next(); assert.match(calls[2], /offset=20/)
  pending[2]({ items: [{ id: 'next' }], total: 42, offset: 20, limit: 20 }); await next
  assert.equal(state.offset, 20); assert.equal(state.items[0].id, 'next')
  browser.dispose()
})

test('authenticated thumbnail object URLs are revoked on page changes and disposal', async () => {
  let finish; const revoked = []; const requested = []
  const state = {}
  const browser = createCatalogBrowser({ kind: 'pose', state, get: async () => ({ items: [{ id: 'a', thumbnailUrl: '/ai/image-studio/catalog/thumbnail/opaque' }, { id: 'bad', thumbnailUrl: 'https://evil.test/x' }], total: 1, offset: 0, limit: 20 }), fetchImage: path => { requested.push(path); return new Promise(resolve => { finish = resolve }) }, revoke: url => revoked.push(url) })
  await browser.load(); assert.deepEqual(requested, ['/ai/image-studio/catalog/thumbnail/opaque'])
  browser.dispose(); finish('blob:late'); await tick()
  assert.deepEqual(revoked, ['blob:late']); assert.equal(state.images?.a, undefined)
})

test('thumbnail errors are visible and successful URLs are revoked on replacement', async () => {
  const state = {}; const revoked = []; let page = 0
  const browser = createCatalogBrowser({ kind: 'style', state, get: async () => ({ items: [{ id: 'x', thumbnailUrl: '/ai/image-studio/catalog/thumbnail/x' }, { id: 'y', thumbnailUrl: '/ai/image-studio/catalog/thumbnail/y' }], total: 40, offset: page++ * 20, limit: 20 }), fetchImage: async path => { if (path.endsWith('/y')) throw Error('no'); return 'blob:one' }, revoke: url => revoked.push(url) })
  await browser.load(); await tick(); assert.equal(state.images.x, 'blob:one'); assert.equal(state.imageErrors.y, true)
  await browser.next(); await tick(); assert.ok(revoked.includes('blob:one')); browser.dispose()
})
