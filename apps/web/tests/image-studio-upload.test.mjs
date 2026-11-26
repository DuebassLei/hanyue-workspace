import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'

const source = await readFile(new URL('../src/features/image-studio/ImageStudioWorkspace.vue', import.meta.url), 'utf8')
const body = source.match(/async function addReference\(event\) \{([\s\S]*?)\n\}\nfunction resetReferenceInterrogate/)[1]
const run = new Function('event', 'scene', 'busy', 'provider', 'error', 'notice', 'api', 'FormData', 'state', 'editsUnsupported', `let referenceUploadEpoch = state.epoch; let disposed = false; return (async () => { ${body} })()`)
function setup(files, upload) {
  const scene = { references: [] }, busy = { value: false }, error = { value: '' }, notice = { value: '' }
  let sessions = 0
  const api = { post: async () => ({ sessionId: String(++sessions) }), upload }
  const event = { target: { files, value: 'chosen' } }
  const invoke = () => run(event, scene, busy, { value: {} }, error, notice, api, class { append() {} }, { epoch: 0 }, () => false)
  return { scene, busy, error, notice, event, invoke, sessions: () => sessions }
}

test('uploads selected references in order', async () => {
  let index = 0
  const x = setup([{}, {}, {}], async () => ({ id: String(++index) }))
  await x.invoke()
  assert.deepEqual(x.scene.references.map(r => r.assetId), ['1', '2', '3'])
  assert.match(x.notice.value, /3 张/)
  assert.equal(x.event.target.value, '')
  assert.match(source, /type="file" multiple accept=/)
})

test('rejects over-limit selection without uploading', async () => {
  const x = setup([{}, {}, {}, {}, {}], async () => { throw Error('unexpected') })
  await x.invoke()
  assert.equal(x.sessions(), 0)
  assert.match(x.error.value, /没有上传/)
})

test('reports partial failure without discarding uploaded references', async () => {
  let n = 0
  const x = setup([{}, {}, {}], async () => { if (++n === 2) throw Error('upload failed'); return { id: 'first' } })
  await x.invoke()
  assert.deepEqual(x.scene.references.map(r => r.assetId), ['first'])
  assert.match(x.error.value, /已上传 1 张；第 2 张及后续 2 张未完成/)
  assert.equal(x.busy.value, false)
})
