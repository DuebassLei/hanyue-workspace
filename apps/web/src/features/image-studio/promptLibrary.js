import { promptFill } from './promptFill.js'

export const PROMPT_TYPE_OPTIONS = [
  { label: '全部类型', value: '' },
  { label: '普通', value: 'normal' },
  { label: '封面图', value: 'cover' },
  { label: '文章配图', value: 'illustration' },
  { label: '基础风格', value: 'base' },
  { label: '分镜', value: 'comic_panel' },
  { label: '参考', value: 'reference' },
]

export function promptCategories(items) {
  const seen = new Set()
  for (const item of items || []) {
    if (item?.category) seen.add(item.category)
  }
  return [...seen]
}

export function filterPrompts(items, { keyword = '', type = '', category = '' } = {}) {
  const query = String(keyword || '').trim().toLowerCase()
  return (items || []).filter((item) => {
    if (type && item.promptType !== type) return false
    if (category && item.category !== category) return false
    if (!query) return true
    const haystack = [item.title, item.content, item.category, ...(item.tags || [])]
      .join(' ')
      .toLowerCase()
    return haystack.includes(query)
  })
}

// 替换/追加两种填入方式。条目没有的字段保持现状，空白条目不产生任何改动。
export function promptApply(item, current = {}, mode = 'replace') {
  const filled = promptFill(item)
  if (!filled) return null
  const append = mode === 'append'
  const subjectBase = (current.subject || '').trim()
  const negativeBase = (current.negativePrompt || '').trim()
  return {
    subject: filled.subject
      ? (append && subjectBase ? `${subjectBase}\n\n${filled.subject}` : filled.subject)
      : current.subject || '',
    negativePrompt: filled.negativePrompt
      ? (append && negativeBase ? `${negativeBase}, ${filled.negativePrompt}` : filled.negativePrompt)
      : current.negativePrompt || '',
  }
}
