import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
const source = await readFile(new URL('../src/features/image-studio/ImageStudioWorkspace.vue', import.meta.url), 'utf8')
const code = source.match(/async function pollBatch\([\s\S]*?\n\}\nasync function failBatchJob/)[0].replace(/\nasync function failBatchJob$/, '')
test('older concurrent batch response cannot revert terminal result', async () => {
  const pending = [], batchStatus = { value: {} }; let refreshes = 0
  const factory = new Function('api', 'project', 'batchId', 'batchStatus', 'batchStatusFromJobs', 'batchHasActiveJobs', 'restorePageJob', 'loadRecentAssets', 'historyPanel', 'error', 'setTimeout', `let disposed=false, batchPollEpoch=0, batchTimer=null; function stopBatchPoll() { batchPollEpoch++ }; ${code}; return pollBatch`)
  const poll = factory({ get: () => new Promise(resolve => pending.push(resolve)) }, { value: { id: 'p' } }, { value: 'b' }, batchStatus, jobs => jobs[0], jobs => jobs[0].status === 'running', () => {}, () => {}, { value: { refresh: () => refreshes++ } }, {}, () => { throw Error('stale response scheduled a timer') })
  const a = poll(), b = poll(); pending[1]({ jobs: [{ status: 'succeeded' }] }); await b; pending[0]({ jobs: [{ status: 'running' }] }); await a
  assert.equal(batchStatus.value.status, 'succeeded'); assert.equal(refreshes, 1)
})
