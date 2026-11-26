import test from 'node:test'
import assert from 'node:assert/strict'
import { setPageOverride, pageOverrideValue } from '../src/features/image-studio/pageOverrides.js'

test('page choices distinguish inherited, disabled, and overridden values', () => {
  const base = { pose: { prompt: '坐姿' } }
  const disabled = setPageOverride({}, 'pose', null)
  assert.equal(pageOverrideValue(disabled, 'pose'), 'disabled')
  assert.deepEqual(base, { pose: { prompt: '坐姿' } })
  const overridden = setPageOverride(disabled, 'pose', { prompt: '站姿' })
  assert.equal(pageOverrideValue(overridden, 'pose'), 'custom')
  assert.deepEqual(overridden.pose, { prompt: '站姿' })
  const inherited = setPageOverride(overridden, 'pose', undefined)
  assert.equal(pageOverrideValue(inherited, 'pose'), 'inherit')
  assert.equal(Object.hasOwn(inherited, 'pose'), false)
})
