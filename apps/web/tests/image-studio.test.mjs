import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { parse, compileTemplate } from '@vue/compiler-sfc'

for (const file of ['../src/features/image-studio/ImageStudioWorkspace.vue', '../src/features/image-studio/StudioSelections.vue']) {
  test(`${file} compiles`, () => {
    const source = readFileSync(new URL(file, import.meta.url), 'utf8')
    const parsed = parse(source)
    assert.deepEqual(parsed.errors, [])
    const template = compileTemplate({ source: parsed.descriptor.template.content, filename: file, id: 'studio-test' })
    assert.deepEqual(template.errors, [])
  })
}

test('new workspace uses server preview and sends the preview guard', () => {
  const source = readFileSync(new URL('../src/features/image-studio/ImageStudioWorkspace.vue', import.meta.url), 'utf8')
  assert.match(source, /\/ai\/image-studio\/preview/)
  assert.match(source, /expectedPrompt: prompt/)
  assert.match(source, /当前编辑尚未保存/)
})
