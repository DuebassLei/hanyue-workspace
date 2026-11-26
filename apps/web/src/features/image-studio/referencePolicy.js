// 参考图策略：工作台与（历史）独立生图页共用的三态判断。
//
// supportsEdits 三态：true 明确支持 / false 探测后确认不支持 / null 尚未探测。
// 手绘风格的内置参考图是否真的随请求发送，要把风格策略（needReference）与
// 供应商能力（supportsEdits）合并判断——needReference 只表示「该风格需要参考图
// 才能稳定还原画风」，不代表本次真的会附图；供应商明确不支持时后端只按文字
// 描述合成提示词，内置参考图也不发送。

export const REFERENCE_LIMIT = 4

/** 供应商已探测确认不支持参考图编辑（/images/edits）。null（未探测）不算不支持。 */
export function editsUnsupported(provider) {
  return provider?.supportsEdits === false
}

/** 内置手绘风格参考图本次是否真的随请求发送。 */
export function builtinReferenceAttached(needReference, provider) {
  return Boolean(needReference) && !editsUnsupported(provider)
}

/** 手动参考图上限：内置参考图占第 1 槽时相应减少，合计不超过 REFERENCE_LIMIT。 */
export function manualReferenceLimit(builtinAttached) {
  return REFERENCE_LIMIT - (builtinAttached ? 1 : 0)
}
