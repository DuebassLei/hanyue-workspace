import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { computed, reactive, shallowRef, watch, nextTick } from 'vue'
const source = await readFile(new URL('../src/features/image-studio/ImageStudioWorkspace.vue', import.meta.url), 'utf8')
test('project query resumes on mount and route writes preserve other parameters', () => {
  assert.match(source, /await applyWorkspaceRoute\(\)/)
  assert.match(source, /openProject\(id,/ )
  assert.match(source, /const query = \{ \.\.\.route\.query, project: id \}/)
  assert.match(source, /onBeforeRouteUpdate/)
})
