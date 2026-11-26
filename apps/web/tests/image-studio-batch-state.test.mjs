import test from 'node:test'
import assert from 'node:assert/strict'
import { batchStatusFromJobs, batchHasActiveJobs, createBatch } from '../src/features/image-studio/batchState.js'

test('maps server batch jobs to per-page status with errors and lease state', () => {
  const state = batchStatusFromJobs([
    { pageId: 'p1', jobId: 'j1', status: 'queued' },
    { pageId: 'p2', jobId: 'j2', status: 'failed', errorCode: 'provider_error' },
    { pageId: 'p3', jobId: 'j3', status: 'running', leaseExpired: true },
  ])
  assert.deepEqual(state, {
    p1: { status: 'queued', jobId: 'j1', error: '', leaseExpired: false },
    p2: { status: 'failed', jobId: 'j2', error: 'provider_error', leaseExpired: false },
    p3: { status: 'running', jobId: 'j3', error: '', leaseExpired: true },
  })
})

test('treats missing job ids as empty state', () => {
  assert.deepEqual(batchStatusFromJobs(null), {})
  assert.deepEqual(batchStatusFromJobs([{ pageId: 'p1' }]), {
    p1: { status: 'queued', jobId: '', error: '', leaseExpired: false },
  })
})

test('keeps polling only while queued or running jobs remain', () => {
  assert.equal(batchHasActiveJobs([{ status: 'queued' }, { status: 'succeeded' }]), true)
  assert.equal(batchHasActiveJobs([{ status: 'running' }]), true)
  assert.equal(batchHasActiveJobs([{ status: 'failed' }, { status: 'succeeded' }, { status: 'cancelled' }]), false)
  assert.equal(batchHasActiveJobs([]), false)
})

test('creates one server batch with revision, ordered pages and idempotency key', async () => {
  const calls = []
  const api = { post: async (...args) => { calls.push(args); return { batchId: 'b1', jobs: [] } } }
  const result = await createBatch(api, {
    projectId: 'p', revision: 3, pageIds: ['a', 'b'], modelId: '__env__', aspectRatio: '3:4', idempotencyKey: 'key',
  })
  assert.equal(result.batchId, 'b1')
  assert.deepEqual(calls, [['/ai/image-studio/projects/p/batches', {
    revision: 3, pageIds: ['a', 'b'], modelId: '__env__', aspectRatio: '3:4', idempotencyKey: 'key',
  }]])
})
