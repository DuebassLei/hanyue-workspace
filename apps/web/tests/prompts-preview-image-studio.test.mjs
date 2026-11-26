import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { computed, reactive, ref, watch } from 'vue'

// PromptsView 示例图生成迁移到 image-studio 契约的回归测试：
// 提交端点、scene 结构、模型/精确比例选择与回落行为。

const source = readFileSync(new URL('../src/views/PromptsView.vue', import.meta.url), 'utf8')
const script = source.match(/<script setup>([\s\S]*?)<\/script>/)[1]
  .replace(/^import[\s\S]*?from '[^']+'\s*$/gm, '')
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor

async function make(post, { providers = [], query = {} } = {}) {
  const api = {
    post,
    get: async (url) => {
      if (url === '/prompts') return []
      if (url === '/ai/image-provider/status') return { providers }
      return {}
    },
  }
  const setup = new AsyncFunction(
    'computed', 'reactive', 'ref', 'watch', 'onMounted', 'onBeforeUnmount',
    'useRoute', 'useRouter', 'usePermission', 'api', 'fetchBlobUrl',
    'providerOptions', 'resolveSelectedModelId', 'toast',
    'setInterval', 'clearInterval',
    `${script}\nreturn { form, editingId, generatePreview, loadProviders, providers, selectedModelId, aspectRatio, supportedRatios, ratioOptions, previewStatus, previewMessage, previewBusy }`,
  )
  return setup(
    computed, reactive, ref, watch, () => {}, () => {},
    () => ({ query }), () => ({ push() {} }), () => ({ disabledReason: () => '' }),
    api, async () => '',
    (list) => (list || []).map((item) => ({ label: item.label, value: item.modelId || '' })),
    (list, selected) => {
      const values = (list || []).map((item) => item.modelId || '')
      return values.includes(selected) ? selected : values[0] || ''
    },
    () => {},
    // 不让轮询定时器挂住测试进程；返回可识别的句柄便于断言
    () => 'poll-timer', () => {},
  )
}

test('preview generation submits image-studio contract with structured scene', async () => {
  const calls = []
  const state = await make(async (url, payload) => { calls.push({ url, payload }); return { jobId: 'job-1' } })
  state.editingId.value = 'prompt-1'
  state.form.content = '一只橘猫坐在窗台'
  state.form.negativeContent = '低清, 水印'
  state.selectedModelId.value = 'model-a'
  state.aspectRatio.value = '1:1'
  await state.generatePreview()
  assert.equal(calls.length, 1)
  assert.equal(calls[0].url, '/ai/image-studio/generations')
  const payload = calls[0].payload
  assert.equal(payload.scene.subject, '一只橘猫坐在窗台')
  assert.equal(payload.scene.negativePrompt, '低清, 水印')
  assert.deepEqual(payload.scene.references, [])
  assert.equal(payload.modelId, 'model-a')
  assert.equal(payload.aspectRatio, '1:1')
  assert.equal(payload.count, 1)
  // 旧契约字段不得再出现
  assert.equal(payload.prompt, undefined)
  assert.equal(payload.purpose, undefined)
})

test('legacy endpoint is fully removed from preview generation', async () => {
  const state = await make(async () => ({ jobId: 'job-1' }))
  state.editingId.value = 'prompt-1'
  state.form.content = '主题'
  await state.generatePreview()
  // 上面断言了提交成功；这里防回归：源码不再引用旧端点
  assert.ok(!script.includes('/ai/image-generations'))
})

test('provider status loads first provider as default selection', async () => {
  const state = await make(async () => ({ jobId: 'job-1' }), {
    providers: [
      { modelId: 'model-a', label: 'A', supportedImageSizes: { '3:4': '768x1024', '16:9': '1024x576' } },
      { modelId: 'model-b', label: 'B', supportedImageSizes: { '1:1': '1024x1024' } },
    ],
  })
  await state.loadProviders()
  assert.equal(state.selectedModelId.value, 'model-a')
  assert.deepEqual(state.supportedRatios.value, ['3:4', '16:9'])
  assert.deepEqual(state.ratioOptions.value.map((item) => item.value), ['3:4', '16:9'])
})

test('ratio falls back to supported value when selected model lacks current ratio', async () => {
  const state = await make(async () => ({ jobId: 'job-1' }), {
    providers: [
      { modelId: 'model-b', label: 'B', supportedImageSizes: { '1:1': '1024x1024' } },
    ],
  })
  await state.loadProviders()
  // model-b 只登记了 1:1；默认 3:4 应被夹回已登记比例
  await new Promise((resolve) => setTimeout(resolve, 0))
  assert.equal(state.aspectRatio.value, '1:1')
  assert.equal(state.supportedRatios.value.includes(state.aspectRatio.value), true)
})

test('model without registered sizes falls back to common ratios', async () => {
  const state = await make(async () => ({ jobId: 'job-1' }), {
    providers: [{ modelId: '', label: '环境变量', supportedImageSizes: {} }],
  })
  await state.loadProviders()
  assert.deepEqual(state.supportedRatios.value, ['3:4', '1:1', '16:9', '9:16'])
})

test('generation requires saved prompt and content before submitting', async () => {
  const calls = []
  const state = await make(async (url, payload) => { calls.push({ url, payload }); return { jobId: 'job-1' } })
  state.editingId.value = ''
  state.form.content = ''
  await state.generatePreview()
  assert.deepEqual(calls, [])
  state.editingId.value = 'prompt-1'
  await state.generatePreview()
  assert.deepEqual(calls, [])
  state.form.content = '主题'
  await state.generatePreview()
  assert.equal(calls.length, 1)
})

test('preview refuses prompts exceeding the image-studio limits', async () => {
  const calls = []
  const state = await make(async (...args) => { calls.push(args); return { jobId: 'job-1' } })
  state.editingId.value = 'prompt-1'
  state.form.content = '猫'.repeat(4001)
  await state.generatePreview()
  state.form.content = '猫'
  state.form.negativeContent = '字'.repeat(2001)
  await state.generatePreview()
  assert.equal(calls.length, 0)
  assert.equal(state.previewBusy.value, false)
})

test('submission failure surfaces message and clears busy state', async () => {
  const state = await make(async () => { throw new Error('当前模型未确认支持 5:4 比例') })
  state.editingId.value = 'prompt-1'
  state.form.content = '主题'
  await state.generatePreview()
  assert.equal(state.previewBusy.value, false)
  assert.equal(state.previewStatus.value, 'failed')
  assert.match(state.previewMessage.value, /5:4/)
})
