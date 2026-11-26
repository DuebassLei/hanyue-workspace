import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { parse, compileScript } from '@vue/compiler-sfc'
import { JSDOM } from 'jsdom'

const dom = new JSDOM('<!doctype html><html><body></body></html>')
for (const key of ['window', 'document', 'Element', 'SVGElement', 'Node']) globalThis[key] = dom.window[key]
const { createApp, h, nextTick, reactive } = await import('vue')
const source = readFileSync(new URL('../src/features/image-studio/StudioSelections.vue', import.meta.url), 'utf8')
let code = compileScript(parse(source).descriptor, { id: 'selections-test', inlineTemplate: true }).content
code = code.replace(/from ['"]vue['"]/g, `from '${import.meta.resolve('vue')}'`)
code = code.replace("from './pageOverrides'", `from '${new URL('../src/features/image-studio/pageOverrides.js', import.meta.url).href}'`)
code = code.replace("import StudioCatalogPicker from './StudioCatalogPicker.vue'", 'const StudioCatalogPicker = globalThis.__pickerStub')
code = code.replace("import StudioSelectionThumbnail from './StudioSelectionThumbnail.vue'", 'const StudioSelectionThumbnail = globalThis.__thumbnailStub')
code = code.replace("import { api } from '../../api/client'", 'const api = { get: (...args) => globalThis.__catalogGet(...args) }')
globalThis.__catalogGet = async () => { throw new Error('not mocked') }
globalThis.__pickerStub = { props: ['kind', 'label', 'items', 'server', 'readOnly', 'currentId'], emits: ['choose', 'close'], render() { return h('div', { class: 'picker-stub', 'data-kind': this.kind, 'data-current': this.currentId, 'data-readonly': String(this.readOnly) }, [h('button', { onClick: () => this.$emit('choose', this.items[0] || { id: 'chosen', prompt: 'chosen prompt' }) }, '选中'), h('button', { onClick: () => this.$emit('close') }, '关闭')]) } }
globalThis.__thumbnailStub = { props: ['path'], render() { return h('span', { 'data-thumbnail': this.path }) } }
const Component = (await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`)).default
const flush = async () => { await new Promise(resolve => setTimeout(resolve, 0)); await nextTick() }
function mount(state, events = []) {
  const root = document.createElement('div'); document.body.appendChild(root)
  const app = createApp({ render: () => h(Component, { ...state,
    onSelect: (kind, value) => { events.push(['select', kind, value]); state.selections[kind] = value },
    onOverride: (kind, value) => { events.push(['override', kind, value]); if (value === undefined) delete state.overrides[kind]; else state.overrides[kind] = value },
  }) })
  app.mount(root)
  return { root, cleanup() { app.unmount(); root.remove() } }
}
function group(root, index) { return root.querySelectorAll('.selection-group')[index] }
function row(root, index) { return group(root, index).querySelector('.selection-row') }
async function click(container, text) {
  const button = [...container.querySelectorAll('button')].find(el => el.textContent === text)
  assert.ok(button, `missing button ${text}`)
  button.click(); await nextTick()
}

test('旧场景画风保留并允许单独清除及恢复，不影响画风', async () => {
  const state = reactive({ catalogs: {}, selections: { style: { prompt: '主体画风' }, sceneStyle: { prompt: '旧场景画风' } }, overrides: {} })
  const events = []; const { root, cleanup } = mount(state, events); await flush()
  assert.equal(root.querySelectorAll('.selection-group').length, 6)
  assert.match(group(root, 3).textContent, /主体画风.*旧场景画风/s)
  await click(group(root, 3), '清除历史场景画风'); await flush()
  assert.deepEqual(events.at(-1), ['override', 'sceneStyle', null])
  assert.equal(state.selections.style.prompt, '主体画风')
  await click(group(root, 3), '恢复历史场景画风默认值'); await flush()
  assert.deepEqual(events.at(-1), ['override', 'sceneStyle', undefined])
  cleanup()
})

test('每类单卡展示实际生效值，选择、清除及恢复项目默认只修改本页', async () => {
  const events = []
  const item = { id: 'pose-1', name: '站立', prompt: '站立描述', thumbnailUrl: '/thumb' }
  const defaultPose = { prompt: '历史自定义姿势' }
  const state = reactive({ catalogs: { pose: [item] }, selections: { pose: defaultPose }, overrides: {} })
  const { root, cleanup } = mount(state, events); await flush()
  assert.equal(root.querySelectorAll('.selection-group').length, 6)
  for (const group of root.querySelectorAll('.selection-group')) assert.equal(group.querySelectorAll('.selection-row').length, 1)
  assert.match(row(root, 0).textContent, /自定义描述.*历史自定义姿势/s)
  assert.ok(!row(root, 0).textContent.includes('恢复项目默认'))
  state.overrides.clothes = { prompt: '本页服装' }; await nextTick()
  assert.ok(!row(root, 1).textContent.includes('恢复项目默认'))
  await click(row(root, 0), '更换基础姿势')
  assert.equal(root.querySelector('.picker-stub').dataset.kind, 'pose')
  await click(root.querySelector('.picker-stub'), '选中'); await flush()
  assert.equal(root.querySelector('.picker-stub'), null)
  assert.match(row(root, 0).textContent, /站立.*站立描述/s)
  assert.doesNotMatch(row(root, 0).textContent, /历史自定义姿势/)
  assert.equal(row(root, 0).querySelector('[data-thumbnail]').dataset.thumbnail, '/thumb')
  await click(row(root, 0), '清除'); await flush()
  assert.doesNotMatch(row(root, 0).textContent, /历史自定义姿势|站立描述/)
  await click(row(root, 0), '恢复项目默认'); await flush()
  assert.match(row(root, 0).textContent, /自定义描述.*历史自定义姿势/s)
  await click(row(root, 0), '清除'); await flush()
  await click(row(root, 0), '选择基础姿势')
  await click(root.querySelector('.picker-stub'), '选中'); await flush()
  await click(row(root, 0), '恢复项目默认'); await flush()
  assert.match(row(root, 0).textContent, /历史自定义姿势/)
  assert.deepEqual(state.selections.pose, defaultPose)
  assert.deepEqual(events, [
    ['override', 'pose', { prompt: '站立描述', catalogId: 'pose-1' }],
    ['override', 'pose', null], ['override', 'pose', undefined], ['override', 'pose', null],
    ['override', 'pose', { prompt: '站立描述', catalogId: 'pose-1' }], ['override', 'pose', undefined],
  ])
  cleanup()
})

test('弹窗携带分组和当前身份，关闭不修改选择；只读变化时拒绝提交', async () => {
  const events = []
  const state = reactive({ catalogs: { clothes: [{ id: 'coat', name: '外套', prompt: 'coat' }] }, selections: { clothes: { catalogId: 'coat', prompt: 'coat' } }, overrides: {}, readOnly: false })
  const { root, cleanup } = mount(state, events); await flush()
  await click(row(root, 1), '更换服装')
  let picker = root.querySelector('.picker-stub')
  assert.equal(picker.dataset.kind, 'clothes'); assert.equal(picker.dataset.current, 'coat')
  await click(picker, '关闭'); assert.equal(root.querySelector('.picker-stub'), null)
  await click(row(root, 1), '更换服装')
  state.readOnly = true; await nextTick(); picker = root.querySelector('.picker-stub')
  assert.equal(picker.dataset.readonly, 'true')
  await click(picker, '选中')
  assert.deepEqual(events, [])
  assert.ok([...root.querySelectorAll('.selection-actions button')].every(button => button.disabled))
  cleanup()
})

test('相同提示词按素材身份区分，丢失或内容变化时保留原始描述', async () => {
  const state = reactive({ catalogs: { portrait: [{ id: 'first', name: 'First', prompt: 'same' }, { id: 'second', name: 'Second', prompt: 'same' }] }, selections: { portrait: { prompt: 'same', catalogId: 'second' } }, overrides: {} })
  const { root, cleanup } = mount(state); await flush()
  assert.match(row(root, 2).textContent, /Second/)
  state.catalogs.portrait = [{ id: 'first', name: 'First', prompt: 'same' }]; await flush()
  assert.match(row(root, 2).textContent, /名称不可用.*same.*素材信息未能恢复/s)
  state.catalogs.portrait.push({ id: 'second', name: 'Second', prompt: 'other' }); await flush()
  assert.match(row(root, 2).textContent, /名称不可用/)
  state.selections.portrait = { prompt: 'same' }; await flush()
  assert.match(row(root, 2).textContent, /自定义描述.*same/s)
  cleanup()
})

test('服务端异步恢复校验身份和提示词，旧请求不得覆盖新状态', async () => {
  const pending = []
  globalThis.__catalogGet = url => new Promise(resolve => pending.push({ url, resolve }))
  const state = reactive({ catalogs: {}, selections: { portrait: { catalogId: 'second', prompt: 'same' } }, overrides: {}, server: true })
  const { root, cleanup } = mount(state)
  assert.match(pending[0].url, /id=second/)
  state.selections.portrait = { catalogId: 'third', prompt: 'new' }; await nextTick()
  assert.match(pending[1].url, /id=third/)
  pending[1].resolve({ id: 'third', name: 'Third', prompt: 'new' }); await flush()
  assert.match(row(root, 2).textContent, /Third/)
  pending[0].resolve({ id: 'second', name: 'Second', prompt: 'same' }); await flush()
  assert.match(row(root, 2).textContent, /Third/)
  state.selections.portrait = { catalogId: 'third', prompt: 'changed' }; await nextTick()
  pending[2].resolve({ id: 'third', name: 'Third', prompt: 'new' }); await flush()
  assert.match(row(root, 2).textContent, /名称不可用.*changed.*素材信息未能恢复/s)
  cleanup()
})
