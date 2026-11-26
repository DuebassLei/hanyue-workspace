import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { parse, compileScript } from '@vue/compiler-sfc'

const source = readFileSync(new URL('../src/views/ModelsView.vue', import.meta.url), 'utf8')
const { descriptor, errors } = parse(source)

test('model management view compiles and exposes role-specific controls', () => {
  assert.deepEqual(errors, [])
  assert.doesNotThrow(() => compileScript(descriptor, { id: 'models-management', inlineTemplate: true }))
  assert.match(source, /v-if="isSuperadmin && isOwnConnection\(conn\)"/)
  assert.match(source, /所有者：\{\{ conn\.ownerLabel/)
  assert.match(source, /设为平台兜底/)
  assert.match(source, /取消平台兜底/)
  assert.match(source, /设为默认/)
  assert.match(source, /取消默认/)
  assert.match(source, /<template v-if="isOwnConnection\(conn\)">[\s\S]*?@click="setDefault\(section\.value/)
  assert.match(source, /class="card"/)
  assert.doesNotMatch(source, /class="model-list-head"/)
  assert.doesNotMatch(source, /<h2 class="card-title">平台兜底模型<\/h2>/)
})

test('platform selection uses only own enabled capable models and null clears', () => {
  assert.match(source, /connections\.value\.filter\(isOwnConnection\)/)
  assert.match(source, /if \(!model\.enabled\) continue/)
  assert.match(source, /model\.isTextModel === true/)
  assert.match(source, /includes\('image\.generate'\)/)
  assert.match(source, /api\.patch\('\/models\/platform-defaults'/)
  assert.match(source, /defaultImageModelId'\]: value \|\| null/)
})

test('cross-user mutations and probes require confirmation and send the confirmation flag', () => {
  for (const action of ['拉取模型列表', '测试配置', '修改连接及模型，并测试连接', '测试连接', '删除连接及其模型']) {
    assert.ok(source.includes(`await confirmOtherConnection(${action === '修改连接及模型，并测试连接' ? 'editing' : 'conn'}, '${action}')`), action)
  }
  assert.match(source, /\?confirmCrossUser=true/)
  for (const endpoint of ['/models/probe/models', '/models/probe/test', '/models/connections/', '/models/catalog']) {
    assert.ok(source.includes(endpoint), endpoint)
  }
})

test('image models expose a three-state supportsEdits selector fed from catalog state', () => {
  // 弹窗字段只对生图模型出现，三态选项齐备
  assert.match(source, /v-if="connForm\.modelType === 'image'" label="参考图编辑能力"/)
  assert.match(source, /v-model:value="connForm\.supportsEdits"/)
  assert.match(source, /value: 'unknown'/)
  assert.match(source, /value: 'true'/)
  assert.match(source, /value: 'false'/)
  // 编辑时从已存模型读回三态（无键/脏值落 unknown，与后端 null 口径一致）
  assert.match(source, /function editsFormValue\(model\)/)
  assert.match(source, /connForm\.supportsEdits = editsFormValue\(conn\.models\?\.\[0\]\)/)
})

test('syncModelCode preserves concurrent probe results and applies explicit changes', async () => {
  const start = source.indexOf('async function syncModelCode(')
  const end = source.indexOf('\nasync function testConnection(', start)
  assert.ok(start >= 0 && end > start)
  const requests = []
  const api = { patch: async (url, body) => { requests.push(body); return { ...body, id: 'm' } } }
  const editsAtLoad = { value: 'unknown' }
  const sync = new Function('api', 'crossUserQuery', 'editsAtLoad', `${source.slice(start, end)}; return syncModelCode`)(api, () => '', editsAtLoad)
  const connection = () => ({ models: [{ id: 'm', modelCode: 'img', displayName: 'img', capabilities: ['image.generate'], supportedImageSizes: {}, supportsEdits: false }] })
  // Probe changed unknown to false after the dialog opened. An unrelated size edit must not overwrite it.
  await sync(connection(), 'img', false, 'image.generate', { '1:1': '1024x1024' }, 'unknown')
  assert.equal(Object.hasOwn(requests.pop(), 'supportsEdits'), false)
  // No other changes means no catalog PATCH at all.
  await sync(connection(), 'img', false, 'image.generate', {}, 'unknown')
  assert.equal(requests.length, 0)
  await sync(connection(), 'img', false, 'image.generate', {}, 'true')
  assert.equal(requests.pop().supportsEdits, true)
  editsAtLoad.value = 'false'
  await sync(connection(), 'img', false, 'image.generate', {}, 'unknown')
  assert.equal(requests.pop().supportsEdits, null)
  await sync(connection(), 'other', false, 'image.generate', {}, 'false')
  assert.equal(Object.hasOwn(requests.pop(), 'supportsEdits'), false)
  await sync(connection(), 'other', false, 'image.generate', {}, 'true')
  assert.equal(requests.pop().supportsEdits, true)
  await sync(connection(), 'img', false, 'image.generate', {}, 'true', true)
  assert.equal(requests.pop().supportsEdits, true)
  await sync(connection(), 'img', false, 'image.generate', {}, 'false', true)
  assert.equal(requests.length, 0)
})

test('supportsEdits is only sent when actually changed, reset on model/endpoint change', () => {
  // 三态只在变化时提交：未知映射 null 重置，true/false 显式确认
  assert.match(source, /editsChanged = existing && userChangedEdits/)
  assert.match(source, /editsDesired === 'true' \? true : editsDesired === 'false' \? false : null/)
  // 代号换成另一个模型：旧结论作废回落未知
  assert.match(source, /const codeChanged = existing && existing\.modelCode !== trimmed/)
  assert.match(source, /const editsDesired = resetEdits && !userChangedEdits \? 'unknown' : supportsEdits/)
  // Base URL 或密钥真的变了才重置，URL 原样保存不重发
  assert.match(source, /const endpointChanged = \(editing\.baseUrl \|\| ''\) !== connForm\.baseUrl \|\| 'apiKey' in payload/)
  assert.match(source, /const resetEdits = codeChanged \|\| endpointChanged/)
})
