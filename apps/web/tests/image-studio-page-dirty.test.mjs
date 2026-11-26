import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { computed, reactive, shallowRef, watch } from 'vue'

const source = readFileSync(new URL('../src/features/image-studio/ImageStudioWorkspace.vue', import.meta.url), 'utf8')
const script = source.match(/<script setup>([\s\S]*?)<\/script>/)[1].replace(/^import .*$/gm, '')
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor
const setup = new AsyncFunction('computed', 'reactive', 'shallowRef', 'watch', 'onMounted', 'onBeforeUnmount', 'onBeforeRouteLeave', 'onBeforeRouteUpdate', 'useRoute', 'useRouter', 'api', 'confirm', 'promptCategories', 'filterPrompts', 'handdrawFinalPrompt', `${script}\nreturn { project, scene, dirty, notice, activePage, applyScene, changePage, addPage }`)
async function make() {
  const state = await setup(computed, reactive, shallowRef, watch, () => {}, () => {}, () => {}, () => {}, () => ({ query: {} }), () => ({}), { put: async () => ({ draftRevision: 1 }) }, async () => true, () => [], () => [], () => '')
  state.project.value = { id: 'p', pages: [{ subject: 'first' }, { subject: 'second' }] }
  state.applyScene(state.project.value.pages[0])
  state.dirty.value = false
  return state
}
test('switching saved pages does not mark project dirty', async () => {
  const state = await make()
  await state.changePage(1)
  assert.equal(state.scene.subject, 'second')
  assert.equal(state.dirty.value, false)
  assert.equal(state.notice.value, '')
})
test('switching pages preserves unsaved edits and dirty state', async () => {
  const state = await make()
  state.scene.subject = 'changed'
  await state.changePage(1)
  assert.equal(state.dirty.value, true)
  assert.equal(state.project.value.pages[0].subject, 'changed')
})
test('adding a blank page marks even an unchanged scene dirty', async () => {
  const state = await make()
  state.applyScene({})
  state.dirty.value = false
  await state.addPage()
  assert.equal(state.dirty.value, true)
})
