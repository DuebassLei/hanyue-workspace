import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createRouter, createMemoryHistory } from 'vue-router'

const source = readFileSync(new URL('../src/router.js', import.meta.url), 'utf8')
const routesSource = source.match(/const routes = \[([\s\S]*?)\n\]/)[1].replace(/\(\) => import\('[^']+'\)/g, 'Dummy')
const guardSource = source.match(/router\.beforeEach\(async \(to\) => \{([\s\S]*?)\n\}\)/)[1]
const routes = new Function('Dummy', `return [${routesSource}\n]`)({ template: '<div />' })
function makeRouter(allowed) {
  const router = createRouter({ history: createMemoryHistory(), routes })
  const guard = new Function('useSessionStore', 'useRbacStore', `return async to => {${guardSource}\n}`)(
    () => ({ user: { id: 'test' } }),
    () => ({ loaded: true, can: code => allowed.includes(code) }),
  )
  router.beforeEach(guard)
  return router
}
test('preview redirect retains query and hash with images permission', async () => {
  const router = makeRouter(['images.use'])
  await router.push('/image-studio-preview?handdrawStyle=FA-001&foo=bar#section')
  assert.equal(router.currentRoute.value.name, 'images')
  assert.deepEqual(router.currentRoute.value.query, { handdrawStyle: 'FA-001', foo: 'bar' })
  assert.equal(router.currentRoute.value.hash, '#section')
})
test('formal and redirected entries enforce images permission', async () => {
  for (const path of ['/images', '/image-studio-preview?foo=bar#section']) {
    const router = makeRouter([])
    await router.push(path)
    assert.equal(router.currentRoute.value.name, 'forbidden')
    assert.equal(router.currentRoute.value.query.need, 'images.use')
  }
})
