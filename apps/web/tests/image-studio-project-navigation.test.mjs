import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { computed, reactive, shallowRef, watch, nextTick } from 'vue'
import { handdrawRouteRequest, cleanHanddrawQuery } from '../src/features/image-studio/handdrawRoute.js'
import { handdrawFinalPrompt } from '../src/features/image-studio/handdrawPrompt.js'
const source = readFileSync(new URL('../src/features/image-studio/ImageStudioWorkspace.vue', import.meta.url), 'utf8')
const script = source.match(/<script setup>([\s\S]*?)<\/script>/)[1].replace(/^import .*$/gm, '')
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor
const setup = new AsyncFunction('computed','reactive','shallowRef','watch','onMounted','onBeforeUnmount','onBeforeRouteLeave','onBeforeRouteUpdate','useRoute','useRouter','api','confirm','promptCategories','filterPrompts','handdrawRouteRequest','cleanHanddrawQuery','handdrawFinalPrompt','promptApply','ready', `${script}\nworkspaceReady=ready; return { project, projects, scene, dirty, error, openProject, createProject, exportPanels, applyWorkspaceRoute, status, handdraw, busy, editingLocked, initializing, beforeUnload, staleDraft, discardStaleDraft, saveProject, persistDraft, draftState, draftBlocked: () => draftBlocked, projectLoading, applyHanddraw, clearHanddraw, recentAssets, previewAsset, applyInterrogated, onAssetPromptSaved, load, refreshProjects, dispose: () => { disposed=true } }`)
async function make(api, ready = true, confirmation = async()=>true) {
  const route = reactive({ name: 'images', query: { project: 'B', foo: 'keep' }, hash: '#x' }); let guard, leaveGuard, mounted
  const router = { replace: async target => { route.query = target.query } }
  const state = await setup(computed,reactive,shallowRef,watch,fn=>{mounted=fn},()=>{},fn=>{leaveGuard=fn},fn=>{guard=fn},()=>route,()=>router,{ put: async () => ({}), ...api },confirmation,()=>[],()=>[],handdrawRouteRequest,cleanHanddrawQuery,handdrawFinalPrompt,(item, scene) => ({ subject:item.content, negativePrompt:scene.negativePrompt }),ready)
  return { state, route, guard, leaveGuard, router, mounted }
}
for (const scenario of ['guard refusal', 'cancelled by another navigation']) {
  test(`failed rollback reports ${scenario}`, async () => {
    const { state, route, router } = await make({ get: async () => { throw Error('not found') } })
    state.project.value = { id:'A', pages:[] }
    router.replace = async () => { if (scenario.startsWith('cancelled')) route.query = {project:'C'}; return { type: scenario } }
    await state.openProject('B')
    assert.match(state.error.value, /项目地址恢复失败/)
    assert.equal(route.query.project, scenario.startsWith('cancelled') ? 'C' : 'B')
  })
}
test('load and project list ignore responses after unmount', async () => {
  let release; const gate = new Promise(resolve => { release = resolve }); let calls = 0
  const { state } = await make({ get: async () => { calls++; await gate; return { providers: [{ modelId:'x' }], items:[{id:'x'}] } } })
  const pending = state.load(); state.dispose(); release(); await pending
  assert.equal(state.status.value, null); assert.deepEqual(state.projects.value, []); assert.equal(calls, 1)
})
test('project list ignores response after unmount', async () => {
  let release; const gate = new Promise(resolve => { release = resolve })
  const { state } = await make({ get: async () => { await gate; return { items:[{id:'x'}] } } })
  const pending = state.refreshProjects(); state.dispose(); release(); await pending
  assert.deepEqual(state.projects.value, [])
})
test('initial load keeps editing locked', async () => {
  const { state } = await make({}, false)
  assert.equal(state.editingLocked.value, true)
})
test('asset events cannot change workspace during initialization or after disposal', async () => {
  const { state } = await make({}, false)
  state.recentAssets.value = [{ id: 'asset', prompt: 'original' }]
  state.previewAsset.value = { id: 'asset', prompt: 'original' }
  state.applyInterrogated({ text: 'blocked', mode: 'replace' })
  state.onAssetPromptSaved({ assetId: 'asset', prompt: 'blocked' })
  assert.equal(state.scene.subject, '')
  assert.equal(state.previewAsset.value.prompt, 'original')
  assert.equal(state.recentAssets.value[0].prompt, 'original')
  state.initializing.value = false
  state.applyInterrogated({ text: 'allowed', mode: 'replace' })
  assert.equal(state.scene.subject, 'allowed')
  state.dispose()
  state.applyInterrogated({ text: 'blocked after disposal', mode: 'replace' })
  state.onAssetPromptSaved({ assetId: 'asset', prompt: 'blocked' })
  assert.equal(state.scene.subject, 'allowed')
  assert.equal(state.recentAssets.value[0].prompt, 'original')
})
test('preview save, apply and interrogation controls honor read-only state', () => {
  const preview = readFileSync(new URL('../src/features/image-studio/StudioAssetPreview.vue', import.meta.url), 'utf8')
  assert.match(source, /:read-only="editingLocked"/)
  // 反推会调用付费视觉模型，初始化/写入锁定期间既不能点，也不能从处理函数进入。
  assert.match(preview, /async function interrogate\(\) \{\n\s+if \(props\.readOnly \|\|/)
  assert.match(preview, /:disabled="readOnly \|\| interrogating \|\| savingPrompt \|\| !asset\.id" @click="interrogate"/)
  assert.match(preview, /if \(props\.readOnly \|\| savingPrompt\.value/)
  assert.match(preview, /:disabled="readOnly \|\| savingPrompt" @click="saveInterrogation"/)
  assert.equal((preview.match(/:disabled="readOnly" @click="emit\('apply'/g) || []).length, 2)
  // 手绘弹层渲染在 fieldset 之外，加载期间必须自己禁用，否则会制造无法落地的脏编辑。
  const picker = readFileSync(new URL('../src/features/image-studio/StudioHanddrawStyle.vue', import.meta.url), 'utf8')
  assert.match(source, /<StudioHanddrawStyle[^>]*:read-only="editingLocked"/)
  assert.match(picker, /readOnly: \{ type: Boolean, default: false \}/)
  assert.match(picker, /async function choose\(item\) \{\n\s+if \(props\.readOnly\) return/)
  assert.match(picker, /if \(props\.readOnly \|\| !composed\.value/)
  assert.match(picker, /:disabled="readOnly" @click="choose\(item\)"/)
  assert.match(picker, /:disabled="readOnly" @click="confirm"/)
})
test('pending project read does not block leaving and cannot update after unmount', async () => {
  let release; const gate = new Promise(resolve => { release = resolve })
  const { state, leaveGuard } = await make({ get: async () => { await gate; return { id:'B', pages:[] } } })
  state.initializing.value = false
  const pending = state.openProject('B')
  assert.equal(state.editingLocked.value, true)
  await state.openProject('C')
  await state.createProject()
  assert.equal(state.project.value, null)
  assert.equal(await leaveGuard(), true)
  let prevented = false
  state.beforeUnload({ preventDefault() { prevented = true } })
  assert.equal(prevented, false)
  state.busy.value = true
  assert.equal(await leaveGuard(), false)
  state.beforeUnload({ preventDefault() { prevented = true } })
  assert.equal(prevented, true)
  state.busy.value = false
  state.error.value = ''
  state.dispose(); release(); await pending
  assert.equal(state.project.value, null)
})
test('discard confirmation cannot race project loading', async () => {
  let confirmRelease, loadRelease; const confirmation = new Promise(r => { confirmRelease = r }); const loading = new Promise(r => { loadRelease = r }); let posts = 0
  const { state } = await make({ get: async () => { await loading; return {id:'B',pages:[]} }, post: async () => { posts++ } }, true, () => confirmation)
  state.project.value = { id:'A', revision:1, pages:[] }; state.staleDraft.value = {draftRevision:1}; state.dirty.value = false
  const discard = state.discardStaleDraft(); const open = state.openProject('B')
  confirmRelease(true); await discard; assert.equal(posts, 0)
  state.dispose(); loadRelease(); await open
})
test('save confirmation cannot race project loading', async () => {
  let confirmRelease, loadRelease; const confirmation = new Promise(r => { confirmRelease = r }); const loading = new Promise(r => { loadRelease = r }); let writes = 0
  const { state } = await make({ get: async () => { await loading; return {id:'B',pages:[]} }, put: async () => { writes++ } }, true, () => confirmation)
  state.project.value = {id:'A',revision:1,pages:[]}; state.dirty.value = false; state.exportPanels.value = [{hasUnsavedChanges:()=>true}]
  const save = state.saveProject(); await nextTick(); const open = state.openProject('B')
  confirmRelease(true); await save; assert.equal(writes, 0)
  state.dispose(); loadRelease(); await open
})
test('route project supersedes pending sidebar project read', async () => {
  let release; const gate = new Promise(r => { release = r })
  const { state, route } = await make({ get: async path => {
    if (path.endsWith('/A')) { await gate; return {id:'A',revision:1,pages:[]} }
    if (path.endsWith('/draft')) return {draft:null}
    if (path.endsWith('/latest-batch')) return {}
    return {id:'B',revision:1,title:'B',pages:[]}
  } })
  route.query = {}; await nextTick()
  const old = state.openProject('A'); route.query = {project:'B'}; await nextTick()
  await new Promise(resolve => setImmediate(resolve))
  assert.equal(state.project.value?.id, 'B')
  release(); await old; await nextTick()
  assert.equal(state.project.value?.id, 'B'); assert.equal(route.query.project, 'B')
})
test('create confirmation is invalidated by completed project switch', async () => {
  let release; const gate = new Promise(r => { release = r }); let posts = 0
  const { state } = await make({ get: async path => path.endsWith('/draft') ? {draft:null} : path.endsWith('/latest-batch') ? {} : {id:'B',revision:1,title:'B',pages:[]}, post: async () => { posts++ } }, true, () => gate)
  state.project.value = {id:'A',revision:1,pages:[]}; state.dirty.value = false
  state.exportPanels.value = [{hasUnsavedChanges:()=>true}]
  const creating = state.createProject(); await nextTick()
  state.exportPanels.value = []; await state.openProject('B')
  release(true); await creating
  assert.equal(state.project.value.id, 'B'); assert.equal(posts, 0)
})
test('autosave cannot write the outgoing project draft while another project loads', async () => {
  const puts = []
  const { state } = await make({ put: async path => { puts.push(path); return {} } })
  state.project.value = { id: 'A', revision: 1, pages: [] }
  state.projectLoading.value = true
  state.dirty.value = true
  await state.persistDraft()
  assert.deepEqual(puts, [])
  state.projectLoading.value = false
  state.dispose()
})
test('handdraw style cannot be applied while editing is locked', async () => {
  const { state } = await make({}, false)
  state.project.value = { id: 'A', revision: 1, pages: [] }
  state.dirty.value = false
  state.applyHanddraw({ modelId: '__env__', styleNumber: 'FA-001' })
  assert.equal(state.dirty.value, false)
  assert.equal(state.handdraw.value, null)
  state.clearHanddraw()
  assert.equal(state.dirty.value, false)
  state.dispose()
})
test('transient autosave failure retries instead of blocking manual save', async () => {
  const puts = []
  const { state } = await make({
    put: async path => {
      puts.push(path)
      if (path.endsWith('/draft')) throw new Error('network down')
      return { id: 'A', revision: 2, title: 'A', pages: [], sharedSelections: {} }
    },
    get: async () => ({ items: [] }),
  })
  state.project.value = { id: 'A', revision: 1, title: 'A', pages: [] }
  state.dirty.value = true
  await state.persistDraft()
  assert.match(state.draftState.value, /重试/)
  assert.equal(state.draftBlocked(), false)
  await state.saveProject()
  assert.ok(puts.includes('/ai/image-studio/projects/A'))
  state.dispose()
})
test('draft conflict pauses autosave and surfaces the server draft', async () => {
  const serverDraft = { draft: { title: 'B' }, draftRevision: 3, draftToken: 'tok', pages: [], title: 'B', sharedSelections: {} }
  const { state } = await make({
    put: async () => { throw Object.assign(new Error('draft conflict'), { status: 409 }) },
    get: async path => path.endsWith('/draft') ? serverDraft : { items: [] },
  })
  state.project.value = { id: 'A', revision: 1, title: 'A', pages: [] }
  state.dirty.value = true
  await state.persistDraft()
  assert.equal(state.draftBlocked(), true)
  assert.equal(state.staleDraft.value, serverDraft)
  await state.saveProject()
  assert.match(state.error.value, /冲突/)
  state.dispose()
})
test('hung initial load releases the editor after a timeout', async () => {
  const oldWindow = globalThis.window
  const realSetTimeout = globalThis.setTimeout
  globalThis.window = { addEventListener() {}, removeEventListener() {} }
  globalThis.setTimeout = (fn, delay, ...args) => {
    if (delay >= 15000) { realSetTimeout(fn, 0); return 0 }
    return realSetTimeout(fn, delay, ...args)
  }
  try {
    const { state, mounted, route } = await make({
      get: (path, options) => new Promise((resolve, reject) => {
        options?.signal?.addEventListener('abort', () => reject(Object.assign(new Error('aborted'), { name: 'AbortError' })))
      }),
    }, false)
    route.query = {}
    void mounted()
    for (let i = 0; i < 100 && state.editingLocked.value; i++) await new Promise(resolve => realSetTimeout(resolve, 10))
    assert.equal(state.editingLocked.value, false)
    assert.match(state.error.value, /超时/)
    state.dispose()
  } finally {
    globalThis.setTimeout = realSetTimeout
    globalThis.window = oldWindow
  }
})
test('old failed draft save does not block reopened same project', async () => {  let reject; const gate = new Promise((_, r) => { reject = r })
  const { state } = await make({ put: () => gate, get: async path => path.endsWith('/draft') ? {draft:null} : path.endsWith('/latest-batch') ? {} : {id:'A',revision:1,title:'A',pages:[]} })
  state.project.value = {id:'A',revision:1,pages:[]}; state.dirty.value = true
  const pending = state.persistDraft(); state.dirty.value = false
  state.project.value = {id:'B',revision:1,pages:[]}; await state.openProject('A')
  reject(Error('old failure')); await pending
  assert.doesNotMatch(state.draftState.value, /自动保存停止/)
})
test('new route completes initialization despite hung initial project', async () => {
  const oldWindow = globalThis.window; globalThis.window = { addEventListener() {}, removeEventListener() {} }
  try {
    const never = new Promise(() => {})
    const { state, route, mounted } = await make({ get: async path => {
      if (path.endsWith('/status')) return {providers:[]}
      if (path === '/ai/image-studio/projects' || path.startsWith('/assets?')) return {items:[]}
      if (path.endsWith('/B')) return never
      if (path.endsWith('/draft')) return {draft:null}
      if (path.endsWith('/latest-batch')) return {}
      return {id:'C',revision:1,title:'C',pages:[]}
    } }, false)
    void mounted(); await new Promise(resolve => setImmediate(resolve))
    route.query = {project:'C'}; await new Promise(resolve => setImmediate(resolve))
    assert.equal(state.project.value?.id, 'C'); assert.equal(state.editingLocked.value, false)
    state.dispose()
  } finally { globalThis.window = oldWindow }
})
test('stale project response does not replace the newer route', async () => {
  let release; const gate = new Promise(resolve => { release = resolve })
  const { state, route } = await make({ get: async path => {
    if (path.endsWith('/draft')) return {draft:null}
    if (path.endsWith('/latest-batch')) return {}
    await gate; return {id: path.endsWith('/C') ? 'C' : 'B', revision:1, title:'B', pages:[]}
  } })
  const pending = state.applyWorkspaceRoute(); await nextTick()
  route.query = { project:'C' }; release(); await pending; await nextTick()
  assert.notEqual(state.project.value?.id, 'B'); assert.equal(route.query.project, 'C')
})
test('project response after unmount has no state or navigation side effects', async () => {
  let release; const gate = new Promise(resolve => { release = resolve }); let calls = 0
  const { state, route } = await make({ get: async () => { calls++; await gate; return {id:'B', revision:1, pages:[]} } })
  const pending = state.applyWorkspaceRoute(); state.dispose(); release(); await pending
  assert.equal(state.project.value, null); assert.equal(route.query.project, 'B'); assert.equal(calls, 1)
})
test('failed project navigation restores address and preserves active content', async () => {
  const { state, route } = await make({ get: async () => { throw Error('not found') } })
  state.project.value = { id:'A', revision:1, pages:[] }; state.scene.subject='keep'; state.dirty.value=false
  await state.openProject('B')
  assert.equal(state.project.value.id,'A'); assert.equal(state.scene.subject,'keep'); assert.equal(route.query.project,'A'); assert.equal(route.query.foo,'keep'); assert.match(state.error.value,/not found/)
})
test('removing project clears clean workspace but blocks dirty changes', async () => {
  const { state, route, guard } = await make({}); state.project.value={id:'A',pages:[]}; state.dirty.value=true
  assert.equal(guard({query:{}},{query:{project:'A'}}),false)
  state.dirty.value=false; assert.equal(guard({query:{}},{query:{project:'A'}}),true)
  route.query={foo:'keep'}; await nextTick(); assert.equal(state.project.value,null); assert.equal(state.dirty.value,false)
})
test('project creation updates query before failed list refresh', async () => {
  const { state, route } = await make({ post: async()=>({id:'new',pages:[]}), get:async()=>{throw Error('list failed')} })
  await state.createProject(); assert.equal(state.project.value.id,'new'); assert.equal(route.query.project,'new'); assert.equal(route.query.foo,'keep')
})

test('project loads before handdraw is applied on a combined route', async () => {
  let release; const gate = new Promise(resolve => { release = resolve }); const calls = []
  const { state, route } = await make({
    get: async path => { calls.push(path); if (path.endsWith('/draft')) return { draft: null }; if (path.endsWith('/latest-batch')) return {}; await gate; return { id:'B', revision:1, title:'B', pages:[{subject:'project subject'}] } },
    post: async (path, body) => { calls.push(path); return { promptZh:'style', style: { generationName:'style' }, ...body } },
  })
  state.status.value = { providers: [{ modelId:'', supportedImageSizes:{} }] }
  route.query = { project:'B', handdrawStyle:'1', theme:'route theme', foo:'keep' }
  const pending = state.applyWorkspaceRoute(); await nextTick()
  assert.equal(state.handdraw.value, null); assert.equal(calls.some(path => path.includes('compose')), false)
  release(); await pending; await nextTick()
  assert.equal(state.project.value.id, 'B'); assert.equal(state.scene.subject, 'project subject'); assert.equal(state.handdraw.value.styleNumber, '1'); assert.equal(route.query.foo, 'keep')
})
