import assert from 'node:assert/strict'
import { test } from 'node:test'

import { promptFill } from '../src/features/image-studio/promptFill.js'

test('提示词库条目同时提供正向与负向内容', () => {
  assert.deepEqual(
    promptFill({ content: ' 窗前读书的猫 ', negativeContent: ' 模糊 ' }),
    { subject: '窗前读书的猫', negativePrompt: '模糊' },
  )
})

test('只有负向内容时也返回，调用方不应覆盖原有画面内容', () => {
  assert.deepEqual(promptFill({ content: '  ', negativeContent: '文字水印' }), {
    subject: '',
    negativePrompt: '文字水印',
  })
})

test('空白条目返回 null，避免把画面内容清空', () => {
  assert.equal(promptFill({ content: '', negativeContent: '   ' }), null)
  assert.equal(promptFill(null), null)
})
