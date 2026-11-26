import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'

const source = await readFile(new URL('../src/features/image-studio/ImageStudioWorkspace.vue', import.meta.url), 'utf8')
const block = source.match(/async function interrogateReference\(index\) \{[\s\S]*?\nfunction applyReferenceInterrogate/)[0].replace(/\nfunction applyReferenceInterrogate$/, '')
const create = new Function('scene', 'referenceInterrogate', 'api', 'onAssetPromptSaved', 'editingLocked', `let referenceInterrogateEpoch = 0; ${block}; return { interrogateReference, saveReferenceInterrogation, invalidate: () => referenceInterrogateEpoch++ }`)
const unlocked = { value: false }

test('reference save is explicit, conditional and preserves result on conflict', async () => {
  const scene = { references: [{ assetId: 'a' }] }, state = {}, calls = []
  const api = { post: async () => ({ assetId: 'a', assetPrompt: null, prompt: '描述' }), put: async (...args) => { calls.push(args); throw Error('素材提示词已变更') } }
  const actions = create(scene, state, api, () => assert.fail('must not notify on conflict'), unlocked)
  await actions.interrogateReference(0)
  assert.equal(calls.length, 0)
  await actions.saveReferenceInterrogation()
  assert.deepEqual(calls[0], ['/ai/image-studio/assets/a/interrogation', { prompt: '描述', expectedPrompt: null }])
  assert.equal(state.text, '描述')
  assert.match(state.error, /已变更/)
  assert.match(source, /保存为素材提示词（替换现有提示词）/)
})

test('missing snapshot disables save and stale responses do not change current state', async () => {
  const scene = { references: [{ assetId: 'a' }] }, state = {}, calls = []
  let resolve
  const api = { post: async () => ({ assetId: 'a', prompt: '描述' }), put: (...args) => { calls.push(args); return new Promise(r => { resolve = r }) } }
  const actions = create(scene, state, api, () => {}, unlocked)
  await actions.interrogateReference(0)
  await actions.saveReferenceInterrogation()
  assert.equal(calls.length, 0)
  state.expectedPrompt = '旧值'
  const pending = actions.saveReferenceInterrogation()
  actions.invalidate(); state.notice = '新场景'
  resolve({ prompt: '描述' }); await pending
  assert.equal(state.notice, '新场景')
})

test('locked editor cannot trigger a paid reference interrogation', async () => {
  const scene = { references: [{ assetId: 'a' }] }, state = {}, calls = []
  const api = { post: async (...args) => { calls.push(args); return { prompt: '描述' } } }
  const actions = create(scene, state, api, () => {}, { value: true })
  await actions.interrogateReference(0)
  assert.equal(calls.length, 0)
  assert.equal(state.text, undefined)
})
