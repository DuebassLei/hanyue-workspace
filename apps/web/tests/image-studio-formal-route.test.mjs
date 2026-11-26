import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const router = readFileSync(new URL('../src/router.js', import.meta.url), 'utf8')
const handdraw = readFileSync(new URL('../src/views/HanddrawView.vue', import.meta.url), 'utf8')

test('formal images route opens studio and keeps images permission', () => {
  assert.match(router, /path: '\/images', name: 'images', component: \(\) => import\('\.\/views\/ImageStudioView\.vue'\), meta: \{[^}]*permission: 'images\.use'/)
})

test('preview links redirect to the formal route without discarding query or hash', () => {
  assert.match(router, /path: '\/image-studio-preview', redirect: to => \(\{ name: 'images', query: to\.query, hash: to\.hash \}\)/)
})

test('handdraw navigates to the formal route with or without style parameters', () => {
  const action = handdraw.match(/function goImages\(\) \{([\s\S]*?)\n\}/)[1]
  assert.match(action, /name: 'images' \}/)
  assert.match(action, /name: 'images', query/)
  for (const field of ['handdrawStyle', 'theme', 'color', 'accent']) assert.match(action, new RegExp(`\\b${field}\\b`))
})
