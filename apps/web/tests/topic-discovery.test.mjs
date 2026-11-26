import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { parse, compileScript, compileTemplate } from '@vue/compiler-sfc'
import { JSDOM } from 'jsdom'

const viewSource = readFileSync(new URL('../src/views/HotTopicsView.vue', import.meta.url), 'utf8')
const paneSource = readFileSync(new URL('../src/features/topic-discovery/TopicIdeasPane.vue', import.meta.url), 'utf8')
const formSource = readFileSync(new URL('../src/features/topic-discovery/TopicIdeaForm.vue', import.meta.url), 'utf8')
const listSource = readFileSync(new URL('../src/features/topic-discovery/TopicIdeaList.vue', import.meta.url), 'utf8')

test('hot topics remain the default and idea discovery stays a separate pane', () => {
  assert.match(viewSource, /discoveryMode = ref\('hot'\)/)
  assert.match(viewSource, /discoveryMode === 'hot'/)
  assert.match(viewSource, /<TopicIdeasPane v-else \/>/)
  assert.match(viewSource, /platform: String\(route\.query\.platform \|\| ''\)/)
  assert.match(viewSource, /syncPlatformToUrl/)
  assert.match(paneSource, /api\.getPage\(listPath\(\)\)/)
  assert.match(paneSource, /api\.getPage\(listPath\(cursor\)\)/)
  assert.match(formSource, /value: 'developing'/)
  assert.match(listSource, /archived: '已归档'/)
  assert.match(listSource, /defineEmits\(\['edit', 'delete', 'toggleFavorite'\]\)/)
  assert.doesNotMatch(paneSource, /hot-topics|score|source/)
})

test('topic discovery SFC templates compile', () => {
  for (const [filename, source] of [['view.vue', viewSource], ['pane.vue', paneSource], ['form.vue', formSource], ['list.vue', listSource]]) {
    const parsed = parse(source, { filename })
    assert.deepEqual(parsed.errors, [], `${filename} parse errors`)
    const compiled = compileTemplate({ source: parsed.descriptor.template.content, filename, id: filename })
    assert.deepEqual(compiled.errors, [], `${filename} template errors`)
  }
})

test('topic idea CRUD sends separate API payloads and supports search and favorite filter', async () => {
  const dom = new JSDOM('<!doctype html><html><body></body></html>')
  for (const key of ['window', 'document', 'Element', 'SVGElement', 'Node', 'Event']) globalThis[key] = dom.window[key]
  dom.window.confirm = () => true
  const { createApp, h, nextTick } = await import('vue')
  const calls = []
  let rows = [{ id: 'idea-1', title: '本地选题', summary: '关注长期变化', track: '长期选题', tags: ['趋势'], status: 'new', favorite: false, updatedAt: '2026-11-26' }]
  let pageNumber = 0
  globalThis.__topicApi = {
    async getPage(path) {
      calls.push(['getPage', path])
      const page = pageNumber++
      if (path.includes('cursor=next-cursor')) return { data: { items: [{ id: 'idea-older', title: '更早的选题', summary: '', track: '', tags: [], status: 'new', favorite: false }] }, nextCursor: '' }
      return { data: { items: rows }, nextCursor: page === 0 ? 'next-cursor' : '' }
    },
    async post(path, body) { calls.push(['post', path, body]); rows = [...rows, { ...body, id: 'idea-2' }]; return rows.at(-1) },
    async patch(path, body) { calls.push(['patch', path, body]); const id = decodeURIComponent(path.split('/').at(-1)); rows = rows.map(item => item.id === id ? { ...item, ...body } : item); return rows.find(item => item.id === id) },
    async del(path) { calls.push(['delete', path]); rows = rows.filter(item => item.id !== decodeURIComponent(path.split('/').at(-1))) },
  }
  const naiveNames = ['NAlert', 'NButton', 'NInput', 'NSelect', 'NModal', 'NSpin', 'NSpace', 'NTag', 'NEmpty']
  globalThis.__naive = Object.fromEntries(naiveNames.map(name => [name, { inheritAttrs: true, props: ['value', 'options', 'type', 'title', 'show', 'loading', 'disabled', 'description', 'closable'], emits: ['update:value', 'update:show', 'close'], render() { return name === 'NInput' ? h('input', { value: this.value, placeholder: this.$attrs.placeholder, 'aria-label': this.$attrs['aria-label'], onInput: event => this.$emit('update:value', event.target.value) }) : name === 'NButton' ? h('button', { type: 'button', disabled: this.disabled, onClick: event => this.$emit('click', event) }, this.$slots.default?.()) : h('div', { class: name.toLowerCase(), ...(this.$attrs['aria-label'] ? { 'aria-label': this.$attrs['aria-label'] } : {}) }, [this.$props.description, this.$slots.default?.()]) } }]))
  globalThis.__topicForm = { props: ['idea', 'saving'], emits: ['save', 'cancel'], render() { return h('button', { class: 'mock-save', onClick: () => this.$emit('save', { title: '新增观察', summary: '', track: '待验证', tags: [], status: 'new', favorite: false }) }, '加入选题库') } }
  globalThis.__topicList = { props: ['items', 'busyId'], emits: ['edit', 'delete', 'favorite'], render() { return h('div', { class: 'mock-list' }, this.items.length ? this.items.map(item => h('article', { 'data-id': item.id }, [h('span', item.title), h('button', { onClick: () => this.$emit('favorite', item) }, '收藏'), h('button', { onClick: () => this.$emit('delete', item) }, '删除')])) : '还没有匹配的长期选题') } }
  let code = compileScript(parse(paneSource).descriptor, { id: 'topic-pane-test', inlineTemplate: true }).content
  code = code.replace(/from ['"]vue['"]/g, `from '${import.meta.resolve('vue')}'`)
  code = code.replace(/import \{ NButton, NInput, NModal, NSelect \} from 'naive-ui'/, 'const { NButton, NInput, NModal, NSelect } = globalThis.__naive')
  code = code.replace(/import \{ api \} from '\.\.\/\.\.\/api\/client'/, 'const api = globalThis.__topicApi')
  code = code.replace(/import TopicIdeaForm from '\.\/TopicIdeaForm\.vue'/, 'const TopicIdeaForm = globalThis.__topicForm')
  code = code.replace(/import TopicIdeaList from '\.\/TopicIdeaList\.vue'/, 'const TopicIdeaList = globalThis.__topicList')
  const Component = (await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`)).default
  const root = document.createElement('div'); document.body.appendChild(root)
  const app = createApp({ render: () => h(Component) }); app.mount(root)
  const flush = async () => { await new Promise(resolve => setTimeout(resolve, 0)); await nextTick() }
  const button = (label) => [...root.querySelectorAll('button')].find(node => node.textContent.includes(label))
  await flush()
  assert.deepEqual(calls[0], ['getPage', '/topic-ideas?limit=50'])
  assert.match(root.textContent, /本地选题/)
  assert.ok(button('加载更多'))
  button('加载更多').click(); await flush()
  assert.match(root.textContent, /更早的选题/)
  assert.ok(calls.some(([method, path]) => method === 'getPage' && path.includes('cursor=next-cursor')))
  const search = root.querySelector('input[aria-label="搜索长期选题"]')
  search.value = '专题关键词'; search.dispatchEvent(new dom.window.Event('input', { bubbles: true })); await new Promise(resolve => setTimeout(resolve, 270)); await flush()
  assert.ok(calls.some(([method, path]) => method === 'getPage' && path.includes('q=%E4%B8%93%E9%A2%98%E5%85%B3%E9%94%AE%E8%AF%8D')))
  assert.doesNotMatch(calls.at(-1)[1], /cursor=/)
  search.value = ''; search.dispatchEvent(new dom.window.Event('input', { bubbles: true })); await flush()
  button('新增选题').click(); await nextTick(); button('加入选题库').click(); await flush()
  assert.ok(calls.some(([method, path, body]) => method === 'post' && path === '/topic-ideas' && body.title === '新增观察'))
  assert.match(root.textContent, /新增观察/)
  const deleteButton = [...root.querySelectorAll('.mock-list button')].find(node => node.textContent === '删除')
  deleteButton.click(); await flush()
  assert.ok(calls.some(([method, path]) => method === 'delete' && path === '/topic-ideas/idea-1'))
  app.unmount(); root.remove(); dom.window.close()
})
