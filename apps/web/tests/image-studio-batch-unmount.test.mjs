import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { batchHasActiveJobs, batchStatusFromJobs } from '../src/features/image-studio/batchState.js'

const source = await readFile(new URL('../src/features/image-studio/ImageStudioWorkspace.vue', import.meta.url), 'utf8')
const block = source.match(/function stopBatchPoll\(\) \{[\s\S]*?\nasync function failBatchJob/)[0].replace(/\nasync function failBatchJob$/, '')
const create = new Function('api', 'setTimeout', 'clearTimeout', 'batchHasActiveJobs', 'batchStatusFromJobs', `
  let disposed = false, batchTimer = null, batchPollEpoch = 0, batchRecoveryEpoch = 0
  const project = { value: { id: 'p' } }, batchId = { value: 'b' }, batchStatus = { value: {} }, error = { value: '' }
  let effects = 0
  const restorePageJob = () => effects++, loadRecentAssets = () => effects++, historyPanel = { value: { refresh: () => effects++ } }
  ${block}
  return { pollBatch, unmount: () => { disposed = true; stopBatchPoll() }, getEffects: () => effects, batchStatus, error }
`)

for (const outcome of ['active', 'terminal', 'error']) {
  test(`in-flight ${outcome} batch response after unmount has no side effects or timer`, async () => {
    let resolve, reject
    const api = { get: () => new Promise((yes, no) => { resolve = yes; reject = no }) }
    const timers = []
    const actions = create(api, (...args) => { timers.push(args); return 1 }, () => {}, batchHasActiveJobs, batchStatusFromJobs)
    const pending = actions.pollBatch('p', 'b', { silent: false })
    actions.unmount()
    if (outcome === 'error') reject(new Error('offline'))
    else resolve({ jobs: [{ pageId: 'page', status: outcome === 'active' ? 'running' : 'succeeded' }] })
    await pending
    assert.deepEqual(timers, [])
    assert.deepEqual(actions.batchStatus.value, {})
    assert.equal(actions.error.value, '')
    assert.equal(actions.getEffects(), 0)
    await actions.pollBatch('p', 'b')
    assert.deepEqual(timers, [])
  })
}
