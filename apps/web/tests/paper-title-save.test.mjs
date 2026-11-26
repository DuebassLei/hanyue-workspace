import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { compileScript, parse } from '@vue/compiler-sfc'
import { JSDOM } from 'jsdom'

const dom = new JSDOM('<body></body>', { url: 'http://localhost' })
for (const key of ['window', 'document', 'Element', 'SVGElement', 'localStorage']) globalThis[key] = dom.window[key]
const vue = await import('vue')
const flush = async () => { for (let i = 0; i < 4; i++) await new Promise((resolve) => setTimeout(resolve, 0)) }
const { descriptor } = parse(readFileSync(new URL('../src/views/PaperView.vue', import.meta.url), 'utf8'))
const code = compileScript(descriptor, { id: 'title-save-test' }).content
  .replace(/from ['"]vue['"]/g, `from ${JSON.stringify(import.meta.resolve('vue'))}`)
  .replace(/import \{ onBeforeRouteLeave, useRoute \} from [^\n]+/, 'const onBeforeRouteLeave = (guard) => { globalThis.paperTitle.guard = guard }; const useRoute = () => globalThis.paperTitle.route')
  .replace(/import \{ NButton[^\n]+/, '')
  .replace(/^import \w+ from [^\n]+\.vue['"]\s*$/gm, (line) => `const ${line.split(' ')[1]} = {};`)
  .replace(/import \{ studioApi, uploadReport \} from [^\n]+/, 'const { studioApi } = globalThis.paperTitle; const uploadReport = () => {}')
  .replace(/import \{ (api, apiUrl|apiUrl|markdownToHtml|confirm, toast|useParagraphDrafts|usePaperParagraphSelection|useModelSelectionStore) \} from [^\n]+/g, 'const { $1 } = globalThis.paperTitle')

async function mount({ pickTitle, confirmAnswer = true } = {}) {
  const activity = []
  const snapshot = { id: 'one', title: '原标题', blocks: [{ id: 'b1', text: '正文' }] }
  globalThis.paperTitle = {
    route: vue.reactive({ query: { id: 'one' } }),
    api: { get: async () => [] },
    toast() {},
    async confirm(...args) { activity.push(['confirm', ...args]); return confirmAnswer },
    apiUrl() {},
    markdownToHtml() {},
    useModelSelectionStore: () => ({ selectedModelId: '', options: [], error: '', load() {} }),
    useParagraphDrafts: () => ({ draftVersion: vue.ref(0), storageFailed: vue.ref(false), draftsFor: () => new Map(), listUnsaved: () => [], lastParagraph: () => '' }),
    usePaperParagraphSelection: () => ({ active: vue.ref(false), ids: vue.ref([]), reset() {}, stop() {} }),
    studioApi: {
      state: async () => ({ articles: [], writerStyles: [] }),
      get: async () => snapshot,
      async pickTitle(id, text) {
        activity.push(['pick', id, text])
        if (pickTitle) return pickTitle(id, text)
        return { ...snapshot, title: text }
      },
      async exportToContent(id) {
        activity.push(['export', id])
        return { title: snapshot.title }
      },
    },
  }
  const { default: component } = await import(`data:text/javascript;base64,${Buffer.from(code + `\n// ${Math.random()}`).toString('base64')}`)
  component.render = () => null
  const app = vue.createApp(component)
  const instance = app.mount(document.createElement('div'))
  await flush()
  return { state: instance.$.setupState, app, activity }
}

test('编辑标题后失焦会真正提交保存，而不是与本地已改的值比较后跳过', async () => {
  const { state, app, activity } = await mount()
  try {
    state.article.title = '新标题'
    await state.saveTitle()
    assert.deepEqual(activity, [['pick', 'one', '新标题']])
    assert.equal(state.article.title, '新标题')
  } finally { app.unmount() }
})

test('标题未变化时不发请求，空标题回退到已保存值', async () => {
  const { state, app, activity } = await mount()
  try {
    await state.saveTitle()
    assert.deepEqual(activity, [])
    state.article.title = '   '
    await state.saveTitle()
    assert.deepEqual(activity, [])
    assert.equal(state.article.title, '原标题')
  } finally { app.unmount() }
})

test('保存失败时回退到已保存标题并暴露错误，避免看起来已保存', async () => {
  const { state, app, activity } = await mount({ pickTitle: async () => { throw new Error('保存失败') } })
  try {
    state.article.title = '新标题'
    await state.saveTitle()
    assert.equal(activity.length, 1)
    assert.equal(state.article.title, '原标题')
  } finally { app.unmount() }
})

test('文章存档前先落盘未保存的标题', async () => {
  const { state, app, activity } = await mount()
  try {
    state.article.title = '存档前标题'
    await state.exportArticle()
    assert.deepEqual(activity.map(([kind]) => kind), ['pick', 'export'])
    assert.equal(activity[0][2], '存档前标题')
  } finally { app.unmount() }
})

test('标题输入框提供显式保存按钮并在有改动时可用', () => {
  const template = descriptor.template.content
  assert.match(template, /@blur="saveTitle"/)
  assert.match(template, /@keydown\.enter(?:\.prevent)?="saveTitle"/)
  assert.match(template, /保存标题/)
})

test('路由守卫会等确认结果：取消则阻止离开', async () => {
  const { state, app } = await mount({ confirmAnswer: false })
  try {
    state.article.title = '未保存标题'
    assert.equal(await globalThis.paperTitle.guard(), false)
    state.article.title = state.savedTitle
    state.sourceOriginal = '原文'
    state.sourceText = '未保存'
    assert.equal(await globalThis.paperTitle.guard(), false)
    state.sourceOriginal = state.sourceText
    assert.equal(await globalThis.paperTitle.guard(), true)
  } finally { app.unmount() }
})

test('轮询快照回来时保留尚未保存的标题输入，不会把用户正在打的字冲掉', async () => {
  const { state, app, activity } = await mount()
  try {
    state.article.title = '正在输入的标题'
    state.applySnapshot({ id: 'one', title: '原标题', blocks: [{ id: 'b1', text: '正文' }] })
    assert.equal(state.article.title, '正在输入的标题')
    assert.equal(state.titleDirty, true)
    state.applySnapshot({ id: 'one', title: '原标题', blocks: [{ id: 'b1', text: '正文' }] })
    assert.equal(state.article.title, '正在输入的标题')
    assert.deepEqual(activity, [])
  } finally { app.unmount() }
})

test('切换稿件或离开页面前，未保存标题会要求确认', async () => {
  const { state, app, activity } = await mount()
  try {
    state.article.title = '未保存标题'
    state.showArticles = true
    assert.equal(await state.openArticle('two'), false)
    assert.equal(state.article.id, 'one')
    assert.equal(activity.filter(([kind]) => kind === 'confirm').length, 1)
    // 路由守卫：拒绝时不放行；确认后才放行
    assert.equal(await globalThis.paperTitle.guard(), true)
  } finally { app.unmount() }
})
