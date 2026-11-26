import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { computed, reactive, shallowRef, watch, nextTick } from 'vue'
import { handdrawRouteRequest, cleanHanddrawQuery } from '../src/features/image-studio/handdrawRoute.js'

const source = readFileSync(new URL('../src/features/image-studio/ImageStudioWorkspace.vue', import.meta.url), 'utf8')
const script = source.match(/<script setup>([\s\S]*?)<\/script>/)[1].replace(/^import .*$/gm, '')
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor
const setup = new AsyncFunction('computed', 'reactive', 'shallowRef', 'watch', 'onMounted', 'onBeforeUnmount', 'onBeforeRouteLeave', 'onBeforeRouteUpdate', 'useRoute', 'useRouter', 'api', 'confirm', 'handdrawRouteRequest', 'cleanHanddrawQuery', 'promptCategories', 'filterPrompts', `${script}\nreturn { scene, handdraw, handdrawBusy, handdrawError, modelId, status, clearHanddraw, applyScene, applyHanddrawQuery }`)
function deferred() { let resolve; const promise = new Promise(r => { resolve = r }); return { promise, resolve } }
async function make(query, post) {
  const route = reactive({ name: 'image-studio-preview', hash: '#section', query })
  const replacements = []
  const router = { replace: async target => { replacements.push(target); route.query = target.query } }
  const state = await setup(computed, reactive, shallowRef, watch, () => {}, () => {}, () => {}, () => {}, () => route, () => router, { post }, async () => true, handdrawRouteRequest, cleanHanddrawQuery, () => [], () => [])
  state.status.value = { providers: [{ modelId: 'm1' }, { modelId: 'm2' }] }
  state.modelId.value = 'm1'
  await nextTick()
  return { ...state, route, router, replacements }
}
const result = { style: { number: 'FA-001', generationName: '风格' }, promptZh: '主题：猫。', needReference: false }

test('route parameters are captured before URL cleanup and bound to the selected model', async () => {
  const calls = []
  const state = await make({ handdrawStyle: 'FA-001', theme: ' 猫 ', color: 'red', accent: 'blue', other: 'keep' }, async (url, payload) => { calls.push([url, payload]); return result })
  await state.applyHanddrawQuery()
  assert.deepEqual(state.replacements[0], { name: 'image-studio-preview', hash: '#section', query: { other: 'keep' } })
  assert.deepEqual(calls[0], ['/handdraw/compose', { styleNumber: 'FA-001', theme: '猫', colorId: 'red', accentColorId: 'blue', modelId: 'm1' }])
  assert.equal(state.scene.subject, '猫')
  assert.equal(state.handdraw.value.modelId, 'm1')
  assert.equal(state.handdraw.value.colorId, 'red')
  await state.applyHanddrawQuery()
  assert.equal(calls.length, 1)
})

test('existing subject is preserved and clearing during composition rejects the stale result', async () => {
  const request = deferred()
  const state = await make({ handdrawStyle: 'FA-001', theme: '路由主题' }, () => request.promise)
  state.scene.subject = '已有主题'
  const running = state.applyHanddrawQuery()
  await nextTick(); await nextTick()
  state.clearHanddraw()
  request.resolve(result)
  await running
  assert.equal(state.scene.subject, '已有主题')
  assert.equal(state.handdraw.value, null)
})

test('switching model during route composition keeps the new model result', async () => {
  const first = deferred(), calls = []
  const state = await make({ handdrawStyle: 'FA-001', color: 'red' }, async (url, payload) => {
    calls.push(payload)
    return payload.modelId === 'm1' ? first.promise : { ...result, promptZh: '新模型结果' }
  })
  const running = state.applyHanddrawQuery()
  await nextTick(); await nextTick()
  state.modelId.value = 'm2'
  await nextTick()
  first.resolve(result)
  await running; await nextTick()
  assert.equal(state.handdraw.value.modelId, 'm2')
  assert.equal(state.handdraw.value.promptZh, '新模型结果')
  assert.equal(calls.at(-1).colorId, 'red')
})

test('a page change while clearing route parameters prevents stale application', async () => {
  const clearing = deferred(), calls = []
  const state = await make({ handdrawStyle: 'FA-001', theme: '旧主题' }, async (...args) => { calls.push(args); return result })
  state.router.replace = () => clearing.promise
  const running = state.applyHanddrawQuery()
  state.applyScene({ subject: '新页面' })
  clearing.resolve()
  await running
  assert.equal(state.scene.subject, '新页面')
  assert.equal(state.handdraw.value, null)
  assert.equal(calls.length, 0)
})

test('composition failure remains retryable and blocks preview', async () => {
  const state = await make({ handdrawStyle: 'FA-001', color: 'red' }, async () => { throw new Error('不可用') })
  await state.applyHanddrawQuery()
  assert.match(state.handdrawError.value, /不可用/)
  assert.equal(state.handdraw.value.styleNumber, 'FA-001')
  assert.equal(state.handdraw.value.colorId, 'red')
  assert.equal(state.handdrawBusy.value, false)
})
