import assert from 'node:assert/strict'
import { test } from 'node:test'

import { filterPrompts, promptApply, promptCategories } from '../src/features/image-studio/promptLibrary.js'

const ITEMS = [
  { id: '1', title: '窗边读书', content: '窗前读书的猫', negativeContent: '模糊', category: '生活', promptType: 'normal', tags: ['室内'] },
  { id: '2', title: '封面留白', content: '大幅留白的封面', negativeContent: '', category: '封面', promptType: 'cover', tags: [] },
  { id: '3', title: '分镜构图', content: '分镜中的街道', negativeContent: '', category: '生活', promptType: 'comic_panel', tags: ['街道'] },
]

test('分类列表去重并保持首次出现顺序', () => {
  assert.deepEqual(promptCategories(ITEMS), ['生活', '封面'])
})

test('按类型、分类与关键词组合过滤；关键词覆盖标题、内容、分类与标签', () => {
  assert.deepEqual(filterPrompts(ITEMS, { type: 'cover' }).map(item => item.id), ['2'])
  assert.deepEqual(filterPrompts(ITEMS, { category: '生活' }).map(item => item.id), ['1', '3'])
  assert.deepEqual(filterPrompts(ITEMS, { keyword: '街道' }).map(item => item.id), ['3'])
  assert.deepEqual(filterPrompts(ITEMS, { keyword: '生活', type: 'normal' }).map(item => item.id), ['1'])
  assert.deepEqual(filterPrompts(ITEMS, { keyword: '  ', type: '', category: '' }).length, 3)
})

test('替换模式覆盖画面与负向词，追加模式用换行与逗号拼接', () => {
  const current = { subject: '海边灯塔', negativePrompt: '低清' }
  assert.deepEqual(promptApply(ITEMS[0], current, 'replace'), {
    subject: '窗前读书的猫',
    negativePrompt: '模糊',
  })
  assert.deepEqual(promptApply(ITEMS[0], current, 'append'), {
    subject: '海边灯塔\n\n窗前读书的猫',
    negativePrompt: '低清, 模糊',
  })
})

test('追加时当前为空等同替换，不留下分隔符', () => {
  assert.deepEqual(promptApply(ITEMS[0], { subject: '', negativePrompt: '  ' }, 'append'), {
    subject: '窗前读书的猫',
    negativePrompt: '模糊',
  })
})

test('条目没有对应字段时不覆盖已有内容；整条空白返回 null', () => {
  assert.deepEqual(promptApply(ITEMS[1], { subject: '海边灯塔', negativePrompt: '低清' }, 'replace'), {
    subject: '大幅留白的封面',
    negativePrompt: '低清',
  })
  assert.equal(promptApply({ content: ' ', negativeContent: '' }, { subject: 'x' }, 'replace'), null)
})
