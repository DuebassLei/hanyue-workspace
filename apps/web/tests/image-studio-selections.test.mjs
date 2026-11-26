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
code = code.replace("import StudioCatalogBrowser from './StudioCatalogBrowser.vue'", 'const StudioCatalogBrowser = {}')
code = code.replace("import { api } from '../../api/client'", 'const api = { get: (...args) => globalThis.__catalogGet(...args) }')
globalThis.__catalogGet = async () => { throw new Error('not mocked') }
const Component = (await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`)).default

test('shows custom shared choice and emits page inheritance and disable', async () => {
  const events = []
  const root = document.createElement('div'); document.body.appendChild(root)
  const app = createApp({ render: () => h(Component, {
    catalogs: { pose: [{ id: 'pose-1', name: '站立', prompt: '站立' }] },
    selections: { pose: { prompt: '历史自定义姿势' } }, overrides: { pose: null },
    onOverride: (...args) => events.push(args),
  }) })
  app.mount(root)
  const [defaults, page] = root.querySelectorAll('select')
  assert.equal(defaults.selectedOptions[0].textContent, '自定义描述')
  assert.equal(page.value, 'disabled')
  page.value = 'inherit'; page.dispatchEvent(new window.Event('change')); await nextTick()
  page.value = 'disabled'; page.dispatchEvent(new window.Event('change')); await nextTick()
  assert.deepEqual(events, [['pose', undefined], ['pose', null]])
  app.unmount(); root.remove()
})

test('searches each category independently while retaining both current choices and event contracts', async () => {
  const events = []
  const state = reactive({
    catalogs: {
      pose: [
        { id: 'a', name: 'Standing', prompt: 'stand prompt' },
        { id: 'b', name: 'Sitting', prompt: 'sit prompt' },
        { id: 'c', name: 'Running', prompt: 'run prompt' },
      ],
      clothes: [{ id: 'coat', name: 'Coat', prompt: 'coat prompt' }, { id: 'shirt', name: 'Shirt', prompt: 'shirt prompt' }],
    },
    selections: { pose: { prompt: 'stand prompt' } },
    overrides: { pose: { prompt: 'sit prompt' } },
  })
  const root = document.createElement('div'); document.body.appendChild(root)
  const app = createApp({ render: () => h(Component, {
    ...state,
    onSelect: (...args) => { events.push(['select', ...args]); state.selections[args[0]] = args[1] },
    onOverride: (...args) => { events.push(['override', ...args]); state.overrides[args[0]] = args[1] },
  }) })
  app.mount(root)
  const fields = root.querySelectorAll('.field')
  const [search, defaults, page] = [fields[0].querySelector('input'), ...fields[0].querySelectorAll('select')]
  const clothesSearch = fields[1].querySelector('input')
  assert.match(search.labels[0].textContent, /基础姿势 · 搜索选项/)
  assert.match(defaults.labels[0].textContent, /基础姿势 · 默认/)
  assert.match(page.labels[0].textContent, /基础姿势 · 本页/)
  search.value = '  RUN  '; search.dispatchEvent(new window.Event('input', { bubbles: true })); await nextTick()
  assert.deepEqual([...defaults.options].map(option => option.value), ['', 'a', 'c'])
  assert.deepEqual([...page.options].map(option => option.value), ['inherit', 'disabled', 'b', 'c'])
  assert.equal(defaults.value, 'a'); assert.equal(page.value, 'b')
  assert.equal(fields[1].querySelectorAll('select')[0].options.length, 3)
  assert.deepEqual(events, [])
  clothesSearch.value = 'shirt'; clothesSearch.dispatchEvent(new window.Event('input', { bubbles: true })); await nextTick()
  assert.deepEqual([...fields[1].querySelectorAll('select')[0].options].map(option => option.value), ['', 'shirt'])
  defaults.value = 'c'; defaults.dispatchEvent(new window.Event('change')); await nextTick()
  page.value = 'c'; page.dispatchEvent(new window.Event('change')); await nextTick()
  defaults.value = ''; defaults.dispatchEvent(new window.Event('change')); await nextTick()
  page.value = 'inherit'; page.dispatchEvent(new window.Event('change')); await nextTick()
  page.value = 'disabled'; page.dispatchEvent(new window.Event('change')); await nextTick()
  assert.deepEqual(events, [
    ['select', 'pose', { prompt: 'run prompt', catalogId: 'c' }], ['override', 'pose', { prompt: 'run prompt', catalogId: 'c' }],
    ['select', 'pose', null], ['override', 'pose', undefined], ['override', 'pose', null],
  ])
  search.value = 'nothing'; search.dispatchEvent(new window.Event('input', { bubbles: true })); await nextTick()
  assert.deepEqual([...defaults.options].map(option => option.value), [''])
  assert.deepEqual([...page.options].map(option => option.value), ['inherit', 'disabled'])
  search.value = ''; search.dispatchEvent(new window.Event('input', { bubbles: true })); await nextTick()
  assert.deepEqual([...defaults.options].map(option => option.value), ['', 'a', 'b', 'c'])
  assert.equal(clothesSearch.value, 'shirt')
  app.unmount(); root.remove()
})

test('catalog identity distinguishes equal prompts and preserves missing entries', async () => {
  const state = reactive({ catalogs: { portrait: [{ id: 'first', name: 'First', prompt: 'same' }, { id: 'second', name: 'Second', prompt: 'same' }] }, selections: { portrait: { prompt: 'same', catalogId: 'second' } }, overrides: {} })
  const root = document.createElement('div'); document.body.appendChild(root)
  const app = createApp({ render: () => h(Component, state) }); app.mount(root)
  const select = root.querySelectorAll('.field')[2].querySelector('select')
  assert.equal(select.value, 'second')
  state.catalogs.portrait = [{ id: 'first', name: 'First', prompt: 'same' }]; await nextTick()
  assert.equal(select.value, '__custom__')
  state.catalogs.portrait.push({ id: 'second', name: 'Second', prompt: 'other' }); await nextTick()
  assert.equal(select.value, '__custom__')
  state.selections.portrait = { prompt: 'same' }; await nextTick()
  assert.equal(select.value, 'first')
  app.unmount(); root.remove()
})

test('server reload resolves saved identity only if prompt matches', async () => {
  const pending = []
  globalThis.__catalogGet = url => new Promise(resolve => pending.push({ url, resolve }))
  const state = reactive({ catalogs: {}, selections: { portrait: { catalogId: 'second', prompt: 'same' } }, overrides: {}, server: true })
  const root = document.createElement('div'); document.body.appendChild(root)
  const app = createApp({ render: () => h(Component, state) }); app.mount(root)
  const select = root.querySelectorAll('.field')[2].querySelector('select')
  assert.equal(select.value, '__custom__')
  assert.match(pending[0].url, /id=second/)
  pending[0].resolve({ id: 'second', name: 'Second', prompt: 'same' }); await new Promise(resolve => setTimeout(resolve, 0)); await nextTick()
  assert.equal(select.value, 'second')
  state.selections.portrait = { catalogId: 'second', prompt: 'different' }; await nextTick()
  assert.equal(select.value, '__custom__')
  pending[1].resolve({ id: 'second', name: 'Second', prompt: 'same' }); await new Promise(resolve => setTimeout(resolve, 0)); await nextTick()
  assert.equal(select.value, '__custom__')
  app.unmount(); root.remove()
})

test('filtering preserves custom choices and responds to catalog and selection updates', async () => {
  const state = reactive({ catalogs: { pose: [{ id: 'a', name: 'Alpha', prompt: 'alpha' }] }, selections: { pose: { prompt: 'custom' } }, overrides: { pose: { prompt: 'custom page' } } })
  const root = document.createElement('div'); document.body.appendChild(root)
  const app = createApp({ render: () => h(Component, state) }); app.mount(root)
  const search = root.querySelector('input')
  const [defaults, page] = root.querySelectorAll('select')
  search.value = 'zzz'; search.dispatchEvent(new window.Event('input', { bubbles: true })); await nextTick()
  assert.equal(defaults.value, '__custom__'); assert.equal(defaults.selectedOptions[0].disabled, true)
  assert.equal(page.value, '__custom__'); assert.equal(page.selectedOptions[0].disabled, true)
  state.catalogs.pose.push({ id: 'z', name: 'ZZZ', prompt: 'z prompt' })
  state.selections.pose = { prompt: 'alpha' }; state.overrides.pose = { prompt: 'z prompt' }; await nextTick()
  assert.equal(defaults.value, 'a'); assert.equal(page.value, 'z')
  assert.deepEqual([...defaults.options].map(option => option.value), ['', 'a', 'z'])
  app.unmount(); root.remove()
})
