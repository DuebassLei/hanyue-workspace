export function promptFill(item) {
  const subject = (item?.content || '').trim()
  const negativePrompt = (item?.negativeContent || '').trim()
  if (!subject && !negativePrompt) return null
  return { subject, negativePrompt }
}
