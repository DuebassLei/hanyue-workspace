import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { computed, reactive, shallowRef, watch, nextTick } from 'vue'

const source = readFileSync(new URL('../src/features/image-studio/ImageStudioWorkspace.vue', import.meta.url), 'utf8')
const script = source.match(/<script setup>([\s\S]*?)<\/script>/)[1].replace(/^import .*$/gm, '')
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor
const setup = new AsyncFunction('computed', 'reactive', 'shallowRef', 'watch', 'onMounted', 'onBeforeUnmount', 'onBeforeRouteLeave', 'onBeforeRouteUpdate', 'useRoute', 'useRouter', 'api', 'confirm', 'promptCategories', 'filterPrompts', 'handdrawFinalPrompt', `${script}\nreturn { project, scene, dirty, title, persistDraft, draftState, exportPanels, changePage, saveProject }`)

async function make(api) {
  const state = await setup(computed, reactive, shallowRef, watch, () => {}, () => {}, () => {}, () => {}, () => ({ query: {} }), () => ({}), api, async () => true, () => [], () => [], () => '')
  state.project.value = { id: 'p', revision: 1, pages: [{ subject: 'a' }, { subject: 'b' }] }
  state.scene.subject = 'a'; state.dirty.value = true
  await nextTick()
  return state
}

test('draft auto-save is separate from committed revision and conflict blocks retry', async () => {
  let calls = 0
  const state = await make({ put: async (url, data) => { calls++; assert.match(url, /\/draft$/); assert.equal(data.baseRevision, 1); assert.equal(data.draftRevision, 0); throw new Error('conflict') } })
  await state.persistDraft()
  assert.match(state.draftState.value, /停止/)
  state.scene.subject = 'later'; await nextTick(); await state.persistDraft()
  assert.equal(calls, 1); assert.equal(state.scene.subject, 'later'); assert.equal(state.project.value.revision, 1)
})

test('in-flight edits remain dirty and are queued after the draft snapshot saves', async () => {
  let resolve
  const state = await make({ put: () => new Promise(done => { resolve = done }) })
  const pending = state.persistDraft()
  state.scene.subject = 'newer'; await nextTick()
  resolve({ draftRevision: 1 }); await pending
  assert.equal(state.scene.subject, 'newer')
  assert.equal(state.dirty.value, true)
  assert.match(state.draftState.value, /尚待/)
})

test('concurrent explicit saves are serialized while confirmation is pending', async () => {
  let release, confirms = 0, puts = 0
  const create = new AsyncFunction('computed', 'reactive', 'shallowRef', 'watch', 'onMounted', 'onBeforeUnmount', 'onBeforeRouteLeave', 'onBeforeRouteUpdate', 'useRoute', 'useRouter', 'api', 'confirm', 'promptCategories', 'filterPrompts', 'handdrawFinalPrompt', `${script}\nreturn { project, scene, dirty, exportPanels, saveProject }`)
  const state = await create(computed, reactive, shallowRef, watch, () => {}, () => {}, () => {}, () => {}, () => ({ query: {} }), () => ({}), { put: async () => { puts++; return { id: 'p', revision: 2, pages: [{ subject: 'a' }] } }, get: async () => ({ items: [] }) }, () => { confirms++; return new Promise(done => { release = done }) }, () => [], () => [], () => '')
  state.project.value = { id: 'p', revision: 1, pages: [{ subject: 'a' }] }; state.dirty.value = false
  state.exportPanels.value = [{ hasUnsavedChanges: () => true }]
  const first = state.saveProject(); const second = state.saveProject()
  assert.equal(confirms, 1); release(true); await Promise.all([first, second]); assert.equal(puts, 1)
})

test('opening does not restore a draft from a different project snapshot', async () => {
  const create = new AsyncFunction('computed', 'reactive', 'shallowRef', 'watch', 'onMounted', 'onBeforeUnmount', 'onBeforeRouteLeave', 'onBeforeRouteUpdate', 'useRoute', 'useRouter', 'api', 'confirm', 'promptCategories', 'filterPrompts', 'handdrawFinalPrompt', `${script}\nreturn { project, scene, dirty, openProject, draftState, staleDraft }`)
  const api = { get: async path => path.endsWith('/draft') ? { baseRevision: 2, draftRevision: 1, draftToken: 't', stale: false, title: '旧草稿', pages: [{ subject: 'draft' }] } : path.includes('/batches/') ? { batch: null } : { id: 'p', title: '已提交', revision: 1, pages: [{ subject: 'committed' }] } }
  const state = await create(computed, reactive, shallowRef, watch, () => {}, () => {}, () => {}, () => {}, () => ({ query: {} }), () => ({}), api, async () => true, () => [], () => [], () => '')
  await state.openProject('p')
  assert.equal(state.scene.subject, 'committed')
  assert.equal(state.dirty.value, false)
  assert.equal(state.staleDraft.value.title, '旧草稿')
  assert.match(state.draftState.value, /不一致/)
})

test('refuses page switch if unsaved layout confirmation is declined', async () => {
  const deny = new AsyncFunction('computed', 'reactive', 'shallowRef', 'watch', 'onMounted', 'onBeforeUnmount', 'onBeforeRouteLeave', 'onBeforeRouteUpdate', 'useRoute', 'useRouter', 'api', 'confirm', 'promptCategories', 'filterPrompts', 'handdrawFinalPrompt', `${script}\nreturn { project, scene, exportPanels, changePage }`)
  const state = await deny(computed, reactive, shallowRef, watch, () => {}, () => {}, () => {}, () => {}, () => ({ query: {} }), () => ({}), { put: async () => ({ draftRevision: 1 }) }, async () => false, () => [], () => [], () => '')
  state.project.value = { id: 'p', revision: 1, pages: [{ subject: 'a' }, { subject: 'b' }] }
  state.scene.subject = 'a'; state.exportPanels.value = [{ hasUnsavedChanges: () => true }]
  await state.changePage(1)
  assert.equal(state.scene.subject, 'a')
})
