import test from 'node:test'
import assert from 'node:assert/strict'
import { moveReference } from '../src/features/image-studio/referenceOrder.js'

test('reference reorder preserves role and attachment identity', () => {
  const original = [{ assetId: 'one', role: 'pose' }, { assetId: 'two', role: 'style' }, { assetId: 'three', role: 'anchor' }]
  assert.deepEqual(moveReference(original, 1, -1), [original[1], original[0], original[2]])
  assert.deepEqual(original.map(item => item.assetId), ['one', 'two', 'three'])
})

test('reference reorder ignores out-of-range moves', () => {
  const original = [{ assetId: 'one', role: 'pose' }, { assetId: 'two', role: 'style' }]
  assert.deepEqual(moveReference(original, 0, -1), original)
  assert.deepEqual(moveReference(original, 1, 1), original)
  assert.deepEqual(moveReference(original, -1, 1), original)
})
