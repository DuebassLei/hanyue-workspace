import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'

const source = await readFile(new URL('../src/features/image-studio/ImageStudioWorkspace.vue', import.meta.url), 'utf8')

test('single and batch terminal poll paths refresh history', async () => {
  const batch = source.match(/async function pollBatch\([\s\S]*?\n\}\nasync function failBatchJob/)[0].replace(/\nasync function failBatchJob$/, '')
  let refreshed = 0, assets = 0, restored = 0
  const runBatch = new Function('api', 'project', 'batchId', 'batchStatus', 'stopBatchPoll', 'batchStatusFromJobs', 'batchHasActiveJobs', 'restorePageJob', 'loadRecentAssets', 'historyPanel', 'error', `let disposed = false, batchPollEpoch = 0; ${batch}; return pollBatch()`)
  await runBatch({ get: async () => ({ jobs: [] }) }, { value: { id: 'p' } }, { value: 'b' }, {}, () => {}, () => ({}), () => false, () => restored++, () => assets++, { value: { refresh: () => refreshed++ } }, {})
  assert.deepEqual([refreshed, assets, restored], [1, 1, 1])
  const single = source.match(/function startPolling\(id\) \{[\s\S]*?\n\}\nonBeforeRouteLeave/)[0].replace(/\nonBeforeRouteLeave$/, '')
  let tick
  const runSingle = new Function('api', 'job', 'error', 'loadRecentAssets', 'historyPanel', 'setTimeout', 'clearTimeout', `let pollTimer = null, pollEpoch = 0; ${single}; startPolling('j')`)
  runSingle({ get: async () => ({ status: 'failed' }) }, {}, {}, () => assets++, { value: { refresh: () => refreshed++ } }, callback => { tick = callback; return 1 }, () => {})
  await tick()
  assert.deepEqual([refreshed, assets], [2, 1])
})
