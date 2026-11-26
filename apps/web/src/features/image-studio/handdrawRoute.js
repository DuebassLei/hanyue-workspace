export function handdrawRouteRequest(query, subject) {
  const styleNumber = typeof query.handdrawStyle === 'string' ? query.handdrawStyle.trim() : ''
  if (!styleNumber) return null
  return {
    styleNumber,
    theme: typeof query.theme === 'string' ? query.theme.trim() : '',
    colorId: typeof query.color === 'string' ? query.color : null,
    accentColorId: typeof query.accent === 'string' ? query.accent : null,
    shouldSetSubject: Boolean(typeof query.theme === 'string' && query.theme.trim() && !subject.trim()),
  }
}

export function cleanHanddrawQuery(query) {
  const result = { ...query }
  for (const key of ['handdrawStyle', 'theme', 'color', 'accent']) delete result[key]
  return result
}
