import assert from 'node:assert/strict'
import { test } from 'node:test'

import { handdrawFinalPrompt } from '../src/features/image-studio/handdrawPrompt.js'
import { cleanHanddrawQuery, handdrawRouteRequest } from '../src/features/image-studio/handdrawRoute.js'

test('用当前画面内容替换合成时的主题句，其余风格段保持不变', () => {
  const composed = { promptZh: '手绘风格：Editorial Doodle。主题：海边灯塔。线条松弛，色彩克制。', themeSnapshot: '海边灯塔' }
  assert.equal(
    handdrawFinalPrompt(composed, '窗边读书的猫'),
    '手绘风格：Editorial Doodle。主题：窗边读书的猫。线条松弛，色彩克制。',
  )
})

test('合成文本找不到主题句时追加，不丢原有风格段', () => {
  const composed = { promptZh: '手绘风格：极简线描。', themeSnapshot: '旧主题' }
  assert.equal(handdrawFinalPrompt(composed, '海边灯塔'), '手绘风格：极简线描。 主题：海边灯塔。')
})

test('画面内容为空时使用“自由创作”，与合成接口的默认主题一致', () => {
  const composed = { promptZh: '主题：海边灯塔。风格段。', themeSnapshot: '海边灯塔' }
  assert.equal(handdrawFinalPrompt(composed, '  '), '主题：自由创作。风格段。')
})

test('未选风格或合成结果为空时返回空字符串', () => {
  assert.equal(handdrawFinalPrompt(null, '海边灯塔'), '')
  assert.equal(handdrawFinalPrompt({ promptZh: '  ' }, '海边灯塔'), '')
})

test('手绘库路由参数映射为一次合成请求并清理 URL', () => {
  const query = { handdrawStyle: 'FA-001', theme: ' 主题 ', color: 'red', accent: 'blue', keep: '1' }
  assert.deepEqual(handdrawRouteRequest(query, ''), { styleNumber: 'FA-001', theme: '主题', colorId: 'red', accentColorId: 'blue', shouldSetSubject: true })
  assert.equal(handdrawRouteRequest(query, '已有内容').shouldSetSubject, false)
  assert.equal(handdrawRouteRequest({ theme: '主题' }, ''), null)
  assert.deepEqual(cleanHanddrawQuery(query), { keep: '1' })
})
