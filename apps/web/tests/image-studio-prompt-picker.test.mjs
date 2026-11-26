import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const workspace = readFileSync(new URL('../src/features/image-studio/ImageStudioWorkspace.vue', import.meta.url), 'utf8')
const picker = readFileSync(new URL('../src/features/image-studio/StudioPromptPicker.vue', import.meta.url), 'utf8')

test('提示词库以独立弹窗呈现并沿用既有数据与操作', () => {
  assert.match(workspace, /<StudioPromptPicker[\s\S]*?:items="filteredPrompts"[\s\S]*?@apply="applyPromptItem"/)
  assert.match(workspace, /function applyPromptItem\(item, mode\) \{\s*if \(editingLocked\.value/)
  assert.match(workspace, /<StudioSelections[^>]*:read-only="editingLocked"/)
  assert.match(picker, /role="dialog"/)
  assert.match(picker, /aria-modal="true"/)
  assert.match(picker, /提示词库加载中/)
  assert.match(picker, /没有匹配的提示词/)
  assert.match(picker, /提示词库为空/)
  assert.match(picker, /role="alert"/)
  assert.match(picker, /event\.key === 'Escape'/)
  assert.match(picker, /event\.key !== 'Tab'/)
  assert.match(picker, /previousFocus\?\.isConnected/)
  assert.match(picker, /emit\('apply', item, mode\)/)
  assert.match(picker, /if \(props\.readOnly\) return/)
})
