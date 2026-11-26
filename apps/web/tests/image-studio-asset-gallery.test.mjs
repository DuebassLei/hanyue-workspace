import assert from 'node:assert/strict'
import { test } from 'node:test'

import { assetSummary, formatAssetSize, recentGeneratedAssets } from '../src/features/image-studio/assetGallery.js'

test('只保留生成类素材，按服务端顺序取前 12 张', () => {
  const items = Array.from({ length: 14 }, (_, index) => ({ id: String(index), sourceType: 'generated' }))
  items.splice(3, 0, { id: 'upload', sourceType: 'upload' })
  const result = recentGeneratedAssets(items)
  assert.equal(result.length, 12)
  assert.equal(result[0].id, '0')
  assert.equal(result.at(-1).id, '11')
  assert.ok(result.every(item => item.sourceType === 'generated'))
})

test('空值与非数组输入返回空列表', () => {
  assert.deepEqual(recentGeneratedAssets(null), [])
  assert.deepEqual(recentGeneratedAssets(undefined), [])
})

test('尺寸与体积文案对缺失字段给出明确状态', () => {
  assert.equal(formatAssetSize(0), '大小未知')
  assert.equal(formatAssetSize(2048), '2 KB')
  assert.equal(formatAssetSize(5 * 1024 * 1024), '5.0 MB')
  assert.equal(assetSummary({ width: 768, height: 1024, sizeBytes: 2048, sourceType: 'generated' }), '768×1024 · 2 KB · 生成')
  assert.equal(assetSummary({ sourceType: 'upload' }), '尺寸未知 · 大小未知 · 上传')
  assert.equal(assetSummary({ sourceType: 'other' }), '尺寸未知 · 大小未知 · 其他')
})
