// 合成结果是整段不可拆分的风格提示词：只在发送前替换其中的主题句，
// 其余（风格名/作者/核心特征/参考图说明/颜色句）原样保留。
export function handdrawFinalPrompt(composed, subject) {
  const base = (composed?.promptZh || '').trim()
  if (!base) return ''
  const theme = (subject || '').trim() || '自由创作'
  const snapshot = (composed?.themeSnapshot || '').trim()
  const sentence = `主题：${snapshot}。`
  if (snapshot && base.includes(sentence)) {
    return base.replace(sentence, () => `主题：${theme}。`)
  }
  return `${base} 主题：${theme}。`
}
