import assert from 'node:assert/strict'
import test from 'node:test'
import { readFileSync } from 'node:fs'
import { finishedItems, buildFinishedZip } from '../src/features/image-studio/finishedExport.js'

test('成品清单按页序展开为导出项，跳过无结果页', () => {
  const manifest = {
    revision: 4,
    pages: [
      { pageId: 'p2', status: 'succeeded', assets: [{ assetId: 'a2', layoutRevision: 1, layout: { crop: 'square', layers: [{ text: '二', position: 'bottom', color: '#ffffff', size: 5 }] } }] },
      { pageId: 'p1', status: 'failed', assets: [] },
      { pageId: 'p3', status: 'succeeded', assets: [
        { assetId: 'a3a', layoutRevision: 0, layout: { crop: 'original', layers: [] } },
        { assetId: 'a3b', layoutRevision: 2, layout: { crop: '4:5', layers: [] } },
      ] },
    ],
  }
  const items = finishedItems(manifest)
  assert.deepEqual(items.map((item) => [item.pageNumber, item.candidateNumber, item.assetId]), [
    [1, 1, 'a2'],
    [3, 1, 'a3a'],
    [3, 2, 'a3b'],
  ])
  assert.deepEqual(items[0].layout, manifest.pages[0].assets[0].layout)
})

test('清单为空或格式异常时给出明确错误，而不是导出空包', () => {
  assert.throws(() => finishedItems({ pages: [] }), /没有可导出/)
  assert.throws(() => finishedItems({ pages: [{ pageId: 'p', status: 'succeeded', assets: [] }] }), /没有可导出/)
  assert.throws(() => finishedItems({ pages: [{ pageId: 'p', assets: [{ assetId: 'a', layout: { crop: 'square' } }] }] }), /排版/)
  assert.throws(() => finishedItems({ pages: [{ pageId: 'p', assets: [{ assetId: 'a' }] }] }), /排版/)
})

test('超过 30 张时提前拒绝，避免打包到一半失败', () => {
  const assets = Array.from({ length: 31 }, (_, index) => ({ assetId: `a${index}`, layout: { crop: 'original', layers: [] } }))
  assert.throws(() => finishedItems({ pages: [{ pageId: 'p', status: 'succeeded', assets }] }), /30/)
})

test('按页序逐张读取成品并交给打包器，失败信息带页号', async () => {
  const manifest = { pages: [
    { pageId: 'p1', assets: [{ assetId: 'a1', layout: { crop: 'original', layers: [] } }] },
    { pageId: 'p2', assets: [{ assetId: 'a2', layout: { crop: 'square', layers: [] } }, { assetId: 'a3', layout: { crop: '4:5', layers: [] } }] },
  ] }
  const fetched = []
  const zip = await buildFinishedZip(manifest, {
    fetchAsset: async (id) => { fetched.push(id); return new Blob(['img-' + id], { type: 'image/png' }) },
    createZip: async (items) => ({ items }),
  })
  assert.deepEqual(fetched, ['a1', 'a2', 'a3'])
  assert.deepEqual(zip.items.map((item) => [item.pageNumber, item.candidateNumber]), [[1, 1], [2, 1], [2, 2]])
  await assert.rejects(
    buildFinishedZip(manifest, { fetchAsset: async () => { throw new Error('404') }, createZip: async () => ({}) }),
    /第 1 页素材读取失败：404/,
  )
  await assert.rejects(
    buildFinishedZip(manifest, { fetchAsset: async () => new Blob([], { type: 'image/png' }), createZip: async () => ({}) }),
    /第 1 页素材为空/,
  )
})

test('取消信号在读取后续素材前生效', async () => {
  const controller = new AbortController()
  const manifest = { pages: [{ pageId: 'p', assets: [
    { assetId: 'a1', layout: { crop: 'original', layers: [] } },
    { assetId: 'a2', layout: { crop: 'original', layers: [] } },
  ] }] }
  let calls = 0
  await assert.rejects(buildFinishedZip(manifest, {
    signal: controller.signal,
    fetchAsset: async () => { calls++; controller.abort(); return new Blob(['x'], { type: 'image/png' }) },
    createZip: async () => ({}),
  }), /取消/)
  assert.equal(calls, 1)
})

test('工作台提供成品 ZIP 入口，并明确与原图 ZIP 区分', () => {
  const source = readFileSync(new URL('../src/features/image-studio/ImageStudioWorkspace.vue', import.meta.url), 'utf8')
  assert.match(source, /finished-manifest\?revision=\$\{currentProject\.revision\}/)
  assert.match(source, /buildFinishedZip\(manifest/)
  assert.match(source, /createFinishedZip\(items, options\)/)
  const projectBar = readFileSync(new URL('../src/features/image-studio/StudioProjectBar.vue', import.meta.url), 'utf8')
  assert.match(source, /@originals="downloadOriginals" @finished="downloadFinished"/)
  assert.match(projectBar, /下载成品 ZIP（含文字排版）/)
  assert.match(projectBar, /下载当前版本原图 ZIP/)
})
