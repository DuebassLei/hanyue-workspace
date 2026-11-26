import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'

const source = await readFile(new URL('../src/features/image-studio/StudioAssetPreview.vue', import.meta.url), 'utf8')
const block = source.match(/async function interrogate\(\) \{[\s\S]*?\nasync function copy\(text\)/)[0].replace(/\nasync function copy\(text\)$/, '')

test('saving a result blocks another interrogation until save completes', async () => {
  const refs = Object.fromEntries(['interrogating', 'interrogateText', 'interrogateError', 'savingPrompt', 'saveError', 'saveNotice', 'currentPrompt'].map(key => [key, { value: key === 'interrogateText' ? '结果 A' : key === 'currentPrompt' ? null : false }]))
  let finish, posts = 0
  const api = { post: async () => { posts++; return { prompt: '结果 B' } }, put: () => new Promise(resolve => { finish = resolve }) }
  const create = new Function('api', 'props', 'emit', ...Object.keys(refs), `${block}; return { interrogate, saveInterrogation }`)
  const actions = create(api, { asset: { id: 'a' } }, () => {}, ...Object.values(refs))
  const pending = actions.saveInterrogation()
  await actions.interrogate()
  assert.equal(posts, 0)
  assert.equal(refs.interrogateText.value, '结果 A')
  finish({ prompt: '结果 A' }); await pending
  assert.match(refs.saveNotice.value, /已保存/)
  assert.match(source, /:disabled="readOnly \|\| interrogating \|\| savingPrompt \|\| !asset\.id"/)
})

test('read-only preview cannot trigger a paid interrogation', async () => {
  const refs = Object.fromEntries(['interrogating', 'interrogateText', 'interrogateError', 'savingPrompt', 'saveError', 'saveNotice', 'currentPrompt'].map(key => [key, { value: key === 'interrogateText' ? '结果 A' : key === 'currentPrompt' ? null : false }]))
  let posts = 0
  const api = { post: async () => { posts++; return { prompt: '不应发生' } } }
  const create = new Function('api', 'props', 'emit', ...Object.keys(refs), `${block}; return { interrogate }`)
  const actions = create(api, { asset: { id: 'a' }, readOnly: true }, () => {}, ...Object.values(refs))
  await actions.interrogate()
  assert.equal(posts, 0)
  assert.equal(refs.interrogateText.value, '结果 A')
})
