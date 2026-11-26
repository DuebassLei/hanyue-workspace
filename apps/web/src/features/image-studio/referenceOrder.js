// Return a reordered copy so each attachment keeps its role and asset identity.
export function moveReference(references, index, offset) {
  const result = [...references]
  const target = index + offset
  if (!Number.isInteger(index) || ![-1, 1].includes(offset) || index < 0 || index >= result.length || target < 0 || target >= result.length) return result
  ;[result[index], result[target]] = [result[target], result[index]]
  return result
}
