import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'

const source = await readFile(new URL('../src/features/image-studio/ImageStudioWorkspace.vue', import.meta.url), 'utf8')
const code = source.match(/async function recoverLatestBatch\([\s\S]*?\n\}\nasync function pollBatch/)[0].replace(/\nasync function pollBatch$/, '')

test('latest batch restores activity and rejects stale project, revision, and request epochs', async () => {
  let resolve, polls = 0
  const project = { value: { id: 'p', revision: 3 } }, batchId = { value: '' }, batchStatus = { value: {} }, error = { value: '' }
  const api = { get: () => new Promise(done => { resolve = done }) }
  const factory = new Function('api', 'project', 'batchId', 'batchStatus', 'error', 'batchStatusFromJobs', 'batchHasActiveJobs', 'pollBatch', `let disposed = false, batchRecoveryEpoch = 0; ${code}; return { recoverLatestBatch, invalidate: () => batchRecoveryEpoch++ }`)
  const actions = factory(api, project, batchId, batchStatus, error, jobs => ({ count: jobs.length }), jobs => jobs.some(j => j.status === 'running'), () => polls++)
  let pending = actions.recoverLatestBatch(); resolve({ batchId: 'b', jobs: [{ status: 'running' }] }); await pending
  assert.equal(batchId.value, 'b'); assert.equal(polls, 1)
  batchId.value = ''; pending = actions.recoverLatestBatch(); project.value = { id: 'p', revision: 4 }; resolve({ batchId: 'old', jobs: [] }); await pending
  assert.equal(batchId.value, '')
  pending = actions.recoverLatestBatch(); actions.invalidate(); resolve({ batchId: 'old', jobs: [] }); await pending
  assert.equal(batchId.value, '')
  pending = actions.recoverLatestBatch(); batchId.value = 'new'; resolve({ batchId: 'old', jobs: [] }); await pending
  assert.equal(batchId.value, 'new')
})
