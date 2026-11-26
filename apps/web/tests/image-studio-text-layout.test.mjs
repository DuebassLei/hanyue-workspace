import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'

const source = await readFile(new URL('../src/features/image-studio/StudioImageExport.vue', import.meta.url), 'utf8')
const block = source.match(/async function saveLayout\(\) \{[\s\S]*?\n\}/)[0]

test('save retains edits made while request is in flight', async () => {
  let finish
  const api = { put: () => new Promise(resolve => { finish = resolve }) }
  const layers = [{ text: 'first', position: 'top', color: '#ffffff', size: 5 }]
  const refs = [{ value: false }, { value: false }, { value: 0 }, { value: '' }, { value: '' }]
  const savedSnapshot = { value: '' }
  let crop = 'original'
  const snapshotLayout = () => ({ layers: layers.map(({ text, position, color, size }) => ({ text, position, color, size })), crop })
  const create = new Function('api', 'props', 'layers', 'layoutLoading', 'layoutSaving', 'layoutRevision', 'layoutError', 'layoutNotice', 'savedSnapshot', 'snapshotLayout', `let layoutEpoch = 0; ${block}; return saveLayout`)
  const save = create(api, { assetId: 'a' }, layers, ...refs, savedSnapshot, snapshotLayout)
  const pending = save(); layers[0].text = 'second'; crop = 'square'; finish({ revision: 1 }); await pending
  assert.equal(layers[0].text, 'second')
  assert.equal(refs[2].value, 1)
  assert.match(refs[4].value, /尚未保存/)
  assert.equal(savedSnapshot.value, JSON.stringify({ layers: [{ text: 'first', position: 'top', color: '#ffffff', size: 5 }], crop: 'original' }))
})

test('unsaved layout exposes guard and registers unload and route protection', () => {
  assert.match(source, /defineExpose\(\{ hasUnsavedChanges \}\)/)
  assert.match(source, /onBeforeRouteLeave\(/)
  assert.match(source, /addEventListener\('beforeunload', beforeUnload\)/)
  assert.match(source, /removeEventListener\('beforeunload', beforeUnload\)/)
  assert.match(source, /savedSnapshot\.value = JSON\.stringify\(snapshot\)/)
})
