export function setPageOverride(overrides, kind, value) {
  const next = { ...overrides }
  if (value === undefined) delete next[kind]
  else next[kind] = value
  return next
}

export function pageOverrideValue(overrides, kind) {
  if (!Object.hasOwn(overrides, kind)) return 'inherit'
  return overrides[kind] === null ? 'disabled' : 'custom'
}
