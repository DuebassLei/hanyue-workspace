import test from 'node:test'
import assert from 'node:assert/strict'
import { historyPage } from '../src/features/image-studio/legacyHistory.js'

test('history keeps image job status and errors when snapshots are missing', () => {
  const [job] = historyPage({ items: [
    { id: 'other', kind: 'publish' },
    { id: 'failed', kind: 'image-generation', status: 'failed', errorCode: 'provider_error', errorMessage: 'failed', result: {} },
  ] }, [])
  assert.equal(job.id, 'failed')
  assert.equal(job.status, 'failed')
  assert.equal(job.errorCode, 'provider_error')
  assert.equal(job.errorMessage, 'failed')
  assert.equal(job.prompt, '')
  assert.deepEqual(job.results, [])
})

test('history maps available results and marks missing assets without fabricating a prompt', () => {
  const [job] = historyPage({ items: [{ id: '1', kind: 'image-generation', result: { assetIds: ['missing', 'found'] } }] }, [
    { id: 'found', prompt: 'actual prompt', url: '/signed' },
  ])
  assert.equal(job.results[0].asset, null)
  assert.equal(job.results[1].asset.url, '/signed')
  assert.equal(job.prompt, 'actual prompt')
  assert.equal(historyPage({ items: [{ kind: 'image-generation', result: { assetIds: ['missing'] } }] }, [])[0].prompt, '')
})

test('a mixed page can have no matching jobs without implying pagination has ended', () => {
  const page = { items: [{ kind: 'other' }], nextCursor: 'next' }
  assert.deepEqual(historyPage(page, []), [])
  assert.equal(page.nextCursor, 'next')
})
