import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import {
  REFERENCE_LIMIT,
  builtinReferenceAttached,
  editsUnsupported,
  manualReferenceLimit,
} from '../src/features/image-studio/referencePolicy.js'

const workspace = readFileSync(new URL('../src/features/image-studio/ImageStudioWorkspace.vue', import.meta.url), 'utf8')
const router = readFileSync(new URL('../src/router.js', import.meta.url), 'utf8')

test('manual reference limit reserves the built-in slot, total capped at 4', () => {
  assert.equal(REFERENCE_LIMIT, 4)
  assert.equal(manualReferenceLimit(true), 3)
  assert.equal(manualReferenceLimit(false), 4)
})

test('built-in reference attachment merges style policy with provider capability', () => {
  // needReference 不等于会附图：供应商明确不支持时内置参考图也不发送
  assert.equal(builtinReferenceAttached(true, { supportsEdits: false }), false)
  assert.equal(builtinReferenceAttached(true, { supportsEdits: true }), true)
  // 未探测（null）按可能支持处理，不提前禁止
  assert.equal(builtinReferenceAttached(true, { supportsEdits: null }), true)
  assert.equal(builtinReferenceAttached(false, { supportsEdits: true }), false)
  assert.equal(builtinReferenceAttached(null, { supportsEdits: true }), false)
  assert.equal(builtinReferenceAttached(undefined, undefined), false)
})

test('editsUnsupported only reacts to a probed false, not null', () => {
  assert.equal(editsUnsupported({ supportsEdits: false }), true)
  assert.equal(editsUnsupported({ supportsEdits: null }), false)
  assert.equal(editsUnsupported({ supportsEdits: true }), false)
  assert.equal(editsUnsupported(undefined), false)
})

test('workspace blocks reference uploads for a probed-unsupported model', () => {
  // 上传入口用同一套三态判断，避免页面与策略模块各写一份
  assert.match(workspace, /import \{ editsUnsupported \} from '\.\/referencePolicy'/)
  assert.match(workspace, /if \(editsUnsupported\(provider\.value\)\)/)
})

test('legacy image page is retired and /images keeps serving the studio workspace', () => {
  // 旧页已删除；正式入口仍是工作台，旧预览路由保留重定向以兼容书签
  assert.doesNotMatch(router, /ImageGenView/)
  assert.match(router, /path: '\/images', name: 'images', component: \(\) => import\('\.\/views\/ImageStudioView\.vue'\)/)
  assert.match(router, /path: '\/image-studio-preview', redirect: to => \(\{ name: 'images', query: to\.query, hash: to\.hash \}\)/)
})
