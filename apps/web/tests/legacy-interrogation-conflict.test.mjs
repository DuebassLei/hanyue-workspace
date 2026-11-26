import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'

// 旧生图页 ImageGenView 已随 `/ai/image-generations` 一起退役；
// 素材库的反推冲突保留行为不变。
for (const name of ['AssetsView']) {
  test(`${name} preserves the unsaved result and warns on conflict`, async () => {
    const source = await readFile(new URL(`../src/views/${name}.vue`, import.meta.url), 'utf8')
    const block = source.match(/async function interrogatePrompt\(asset\) \{[\s\S]*?\n\}/)[0]
    const state = Object.fromEntries(['interrogating', 'interrogateResult', 'interrogateError', 'previewAsset', 'assets'].map(key => [key, { value: key === 'assets' ? [] : '' }]))
    const asset = { id: 'a', prompt: null }
    state.previewAsset.value = asset
    const api = { post: async () => { throw { code: 'asset_prompt_conflict', message: '未保存', detail: { prompt: '反推结果' } } } }
    const resetInterrogate = () => { state.interrogateResult.value = ''; state.interrogateError.value = '' }
    const run = new Function('api', 'resetInterrogate', ...Object.keys(state), `${block}; return interrogatePrompt`)(api, resetInterrogate, ...Object.values(state))
    await run(asset)
    assert.equal(state.interrogateResult.value, '反推结果')
    assert.equal(state.interrogateError.value, '未保存')
    assert.equal(asset.prompt, null)
    assert.match(source, /v-if="interrogateError" class="field-hint" role="alert"/)
    assert.match(source, /copyPrompt\(\{ id: 'interrogate', prompt: interrogateResult \}\)/)
  })
}

test('API client preserves structured error details', async () => {
  globalThis.localStorage = { getItem: () => '', setItem() {}, removeItem() {} }
  globalThis.fetch = async () => new Response(JSON.stringify({ code: 'asset_prompt_conflict', message: '未保存', prompt: '反推结果' }), { status: 409, headers: { 'content-type': 'application/json' } })
  const { api } = await import('../src/api/client.js')
  await assert.rejects(api.post('/ai/image-interrogate', {}), err => err.code === 'asset_prompt_conflict' && err.detail.prompt === '反推结果')
})
