<script setup>
import { computed, onMounted, onBeforeUnmount, reactive, shallowRef, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'
import { api, downloadAuthenticated, fetchBlob, saveBlob } from '../../api/client'
import { confirm } from '../../ui/feedback'
import StudioSelections from './StudioSelections.vue'
import StudioImageExport from './StudioImageExport.vue'
import StudioGallery from './StudioGallery.vue'
import StudioAssetPreview from './StudioAssetPreview.vue'
import StudioLegacyHistory from './StudioLegacyHistory.vue'
import StudioHanddrawStyle from './StudioHanddrawStyle.vue'
import { handdrawFinalPrompt } from './handdrawPrompt'
import { cleanHanddrawQuery, handdrawRouteRequest } from './handdrawRoute'
import { recentGeneratedAssets } from './assetGallery'
import { batchHasActiveJobs, batchStatusFromJobs, createBatch } from './batchState'
import { filterPrompts, promptApply, promptCategories } from './promptLibrary'
import StudioPromptPicker from './StudioPromptPicker.vue'
import { moveReference } from './referenceOrder'
import { editsUnsupported } from './referencePolicy'
import { setPageOverride } from './pageOverrides'
import { buildFinishedZip } from './finishedExport'
import { createFinishedZip } from './finishedZip'
import { EyeOutlined, HistoryOutlined, ThunderboltOutlined } from '@vicons/antd'
import StudioProjectBar from './StudioProjectBar.vue'
import StudioResultStage from './StudioResultStage.vue'
import './imageStudio.css'

const route = useRoute()
const router = useRouter()
const catalogs = reactive({})
const project = shallowRef(null)
const sharedSelections = shallowRef({})
const projects = shallowRef([])
const activePage = shallowRef(0)
const scene = reactive({ subject: '', negativePrompt: '', seed: null, references: [], selections: {}, pageSelections: {} })
const title = shallowRef('新建生图项目')
const preview = shallowRef('')
const previewNote = shallowRef('')
const busy = shallowRef(false)
const projectLoading = shallowRef(false)
const error = shallowRef('')
const notice = shallowRef('')
const dirty = shallowRef(false)
const initializing = shallowRef(true)
const editingLocked = computed(() => initializing.value || busy.value || projectLoading.value || handdrawBusy.value)
const status = shallowRef(null)
const modelId = shallowRef('')
const ratio = shallowRef('')
const count = shallowRef(1)
const job = shallowRef(null)
const batchStatus = shallowRef({})
const batchId = shallowRef('')
const planTheme = shallowRef('')
const planAudience = shallowRef('')
const planCount = shallowRef(3)
const proposal = shallowRef(null)
const promptPickerOpen = shallowRef(false)
const promptLibrary = shallowRef([])
const promptLibraryError = shallowRef('')
const promptLibraryLoading = shallowRef(false)
const promptKeyword = shallowRef('')
const promptType = shallowRef('')
const promptCategory = shallowRef('')
const promptCategoryOptions = computed(() => promptCategories(promptLibrary.value))
const filteredPrompts = computed(() => filterPrompts(promptLibrary.value, {
  keyword: promptKeyword.value,
  type: promptType.value,
  category: promptCategory.value,
}))
const recentAssets = shallowRef([])
const recentAssetsLoading = shallowRef(false)
const recentAssetsError = shallowRef('')
let recentAssetsRefreshPending = false
const previewAsset = shallowRef(null)
const historyPanel = shallowRef(null)
const historyDisclosure = shallowRef(null)
const historyActivated = shallowRef(false)
const stylesActivated = shallowRef(false)
function openHistory() {
  const disclosure = historyDisclosure.value
  if (!disclosure) return
  disclosure.open = true
  disclosure.querySelector('summary')?.focus()
}
function activateHistory(event) {
  if (event.currentTarget.open) historyActivated.value = true
}
function activateStyles(event) {
  if (event.currentTarget.open) stylesActivated.value = true
}
function onAssetPromptSaved({ assetId, prompt }) {
  if (disposed || initializing.value) return
  recentAssets.value = recentAssets.value.map(asset => asset.id === assetId ? { ...asset, prompt } : asset)
  if (previewAsset.value?.id === assetId) previewAsset.value = { ...previewAsset.value, prompt }
  void loadRecentAssets()
  historyPanel.value?.refresh()
}
const handdraw = shallowRef(null)
const handdrawPickerOpen = shallowRef(false)
const handdrawBusy = shallowRef(false)
const handdrawError = shallowRef('')
let handdrawSeq = 0
let workspaceReady = false
let disposed = false
const referenceInterrogate = reactive({ index: -1, text: '', error: '', busy: false, saving: false, expectedPrompt: undefined, notice: '' })
let referenceInterrogateEpoch = 0
let referenceUploadEpoch = 0
let version = 0
let pollTimer = null
let pollEpoch = 0
let batchTimer = null
let batchRecoveryEpoch = 0
let batchPollEpoch = 0
let draftTimer = null
let draftPending = null
let draftRevision = 0
let draftToken = null
let draftBlocked = false
let draftGeneration = 0
let draftRetryDelay = 900
let projectSaving = false
const draftState = shallowRef('')
const staleDraft = shallowRef(null)
const exportPanels = shallowRef([])
async function confirmExportDiscard() {
  return !exportPanels.value.some(panel => panel?.hasUnsavedChanges()) || await confirm('文字排版尚未保存，切换后修改将丢失。', '未保存的排版')
}
const providers = computed(() => status.value?.providers || [])
const provider = computed(() => providers.value.find(item => (item.modelId || '') === modelId.value))
const ratios = computed(() => Object.keys(provider.value?.supportedImageSizes || {}))
watch(ratios, values => { if (!values.includes(ratio.value)) ratio.value = values[0] || '' })
watch(scene, () => { version++; preview.value = ''; dirty.value = true }, { deep: true, flush: 'sync' })
watch(title, () => { dirty.value = true }, { flush: 'sync' })
function currentScene() {
  const value = JSON.parse(JSON.stringify(scene))
  if (value.seed === '') value.seed = null
  // 客户端提示词仅作草稿快照；服务端根据风格和模型重新编译。
  value.handdrawStyleNumber = handdraw.value ? handdraw.value.styleNumber : null
  value.handdrawPrompt = handdraw.value ? handdrawFinalPrompt(handdraw.value, scene.subject) : null
  value.handdrawModelId = handdraw.value?.modelId || null
  value.handdrawColorId = handdraw.value?.colorId || null
  value.handdrawAccentColorId = handdraw.value?.accentColorId || null
  return value
}
function draftPages() {
  const pages = [...project.value.pages]
  pages[activePage.value] = { ...(pages[activePage.value] || {}), ...currentScene() }
  return pages
}
function queueDraftSave(delay = 900) {
  if (draftTimer) clearTimeout(draftTimer)
  if (!project.value || !dirty.value || draftBlocked || disposed || projectLoading.value) return
  draftTimer = setTimeout(() => { draftTimer = null; void persistDraft() }, delay)
}
async function persistDraft() {
  if (draftPending) { await draftPending.catch(() => {}); if (dirty.value) queueDraftSave(); return }
  if (!project.value || !dirty.value || draftBlocked || disposed || projectLoading.value || busy.value || handdrawBusy.value || handdrawError.value || !title.value.trim()) {
    // 加载中的项目不能落草稿：project 还是旧项目，dirty 会被随后加载重置。
    if (!draftBlocked && !projectLoading.value && dirty.value && !disposed) queueDraftSave()
    return
  }
  const id = project.value.id, revision = project.value.revision, generation = ++draftGeneration
  const payload = JSON.parse(JSON.stringify({ baseRevision: revision, draftRevision, draftToken, title: title.value, pages: draftPages(), sharedSelections: sharedSelections.value }))
  draftState.value = '正在自动保存草稿…'
  draftPending = api.put(`/ai/image-studio/projects/${id}/draft`, payload)
  try {
    const result = await draftPending
    if (project.value?.id !== id || generation !== draftGeneration || disposed) return
    draftRevision = result.draftRevision; draftToken = result.draftToken
    draftRetryDelay = 900
    const current = { title: title.value, pages: draftPages(), sharedSelections: sharedSelections.value }
    const submitted = { title: payload.title, pages: payload.pages, sharedSelections: payload.sharedSelections }
    draftState.value = JSON.stringify(current) === JSON.stringify(submitted)
      ? '草稿已自动保存；生成仍需手动保存项目版本。'
      : '已保存先前编辑，较新的修改尚待自动保存。'
    if (draftState.value.includes('尚待')) queueDraftSave()
  } catch (err) {
    if (project.value?.id !== id || generation !== draftGeneration || disposed) return
    if (err?.status === 409) {
      // 只有真正的草稿冲突才暂停：把服务器草稿摆出来，用户复制或丢弃后即可继续。
      draftBlocked = true
      draftState.value = `草稿冲突，自动保存已暂停：${err.message}`
      try {
        const serverDraft = await api.get(`/ai/image-studio/projects/${id}/draft`)
        if (project.value?.id === id && !disposed && serverDraft?.draft !== null && serverDraft?.draft !== undefined) staleDraft.value = serverDraft
      } catch { /* 取不到服务器草稿时至少保留本地编辑与暂停提示 */ }
      return
    }
    // 网络抖动/5xx 不是冲突：保留编辑并用退避重试，不能把用户锁进「不能存、不能切」。
    draftRetryDelay = Math.min(draftRetryDelay * 2, 30000)
    draftState.value = `自动保存失败，${Math.round(draftRetryDelay / 1000)} 秒后重试：${err.message}`
    if (dirty.value && !disposed) queueDraftSave(draftRetryDelay)
  } finally { draftPending = null }
}
watch([scene, title, sharedSelections, project, dirty], () => queueDraftSave(), { deep: true, flush: 'post' })
async function discardStaleDraft() {
  const old = staleDraft.value
  const id = project.value?.id
  if (!old || !id || busy.value || projectLoading.value || disposed) return
  const revision = project.value.revision
  const valid = () => !disposed && project.value?.id === id && project.value?.revision === revision && staleDraft.value === old
  if (!await confirm('确认丢弃这份服务器旧草稿？请先复制或保存下方内容。此操作不可撤销。', '丢弃旧草稿')) return
  if (!valid() || projectLoading.value || busy.value) return
  busy.value = true
  try {
    await api.post(`/ai/image-studio/projects/${id}/draft/discard`, { baseRevision: revision, draftRevision: old.draftRevision, draftToken: old.draftToken })
    if (!valid()) return
    staleDraft.value = null; draftRevision = 0; draftToken = null; draftBlocked = false; draftRetryDelay = 900
    draftState.value = '旧草稿已丢弃；可继续编辑当前版本。'
    if (dirty.value) queueDraftSave()
  } catch (err) { if (valid()) error.value = `未丢弃旧草稿：${err.message}` }
  finally { if (!disposed) busy.value = false }
}
function applyScene(value) {
  referenceUploadEpoch++
  scene.subject = value.subject || ''; scene.negativePrompt = value.negativePrompt || ''; scene.seed = value.seed ?? null; scene.references = [...(value.references || [])]; scene.selections = { ...(value.selections || {}) }; scene.pageSelections = { ...(value.pageSelections || {}) }
  // 进行中的手绘重组属于上一页/上一模型，切换场景后其结果必须作废。
  handdrawSeq++
  handdrawBusy.value = false
  handdraw.value = value.handdrawStyleNumber
    ? { styleNumber: value.handdrawStyleNumber, promptZh: value.handdrawPrompt || '', themeSnapshot: value.subject || '', modelId: value.handdrawModelId || '', colorId: value.handdrawColorId || '', accentColorId: value.handdrawAccentColorId || '', needReference: null, styleName: '' }
    : null
  handdrawError.value = ''
  preview.value = ''
  resetReferenceInterrogate()
}
function select(kind, item) {
  if (project.value) {
    sharedSelections.value = { ...sharedSelections.value, [kind]: item }
    version++; preview.value = ''; dirty.value = true
  } else scene.selections = { ...scene.selections, [kind]: item }
}
function effectiveScene() {
  const value = currentScene()
  if (project.value) value.selections = { ...sharedSelections.value, ...value.selections }
  return value
}
const visibleOverrides = computed(() => project.value ? { ...scene.selections, ...scene.pageSelections } : scene.pageSelections)
function override(kind, item) {
  if (project.value && Object.hasOwn(scene.selections, kind)) {
    const legacy = { ...scene.selections }; delete legacy[kind]; scene.selections = legacy
  }
  scene.pageSelections = setPageOverride(scene.pageSelections, kind, item)
}
async function addReference(event) {
  const files = Array.from(event.target.files || [])
  event.target.value = ''
  if (!files.length || busy.value) return
  const available = 4 - scene.references.length
  if (files.length > available) { error.value = `最多四张参考图，还可添加 ${available} 张；本次没有上传，请重新选择。`; return }
  if (editsUnsupported(provider.value)) { error.value = '当前模型不支持参考图，请先更换模型。'; return }
  const epoch = ++referenceUploadEpoch
  busy.value = true; error.value = ''; notice.value = ''
  let completed = 0
  try {
    for (const file of files) {
      const session = await api.post('/assets/upload-sessions?maxBytes=15728640')
      if (epoch !== referenceUploadEpoch || disposed) return
      const form = new FormData(); form.append('file', file)
      const asset = await api.upload(`/assets?sessionId=${encodeURIComponent(session.sessionId)}`, form)
      if (epoch !== referenceUploadEpoch || disposed) return
      scene.references.push({ role: 'other', assetId: asset.id })
      completed++
    }
    notice.value = `已上传 ${completed} 张参考图；保存草稿后生效。`
  } catch (err) {
    if (epoch === referenceUploadEpoch && !disposed) error.value = `已上传 ${completed} 张；第 ${completed + 1} 张及后续 ${files.length - completed} 张未完成，请重新选择：${err.message}`
  } finally { busy.value = false }
}
function resetReferenceInterrogate() { referenceInterrogateEpoch++; Object.assign(referenceInterrogate, { index: -1, text: '', error: '', busy: false, saving: false, expectedPrompt: undefined, notice: '' }) }
function removeReference(index) { scene.references.splice(index, 1); resetReferenceInterrogate() }
async function interrogateReference(index) {
  const reference = scene.references[index]
  if (!reference?.assetId || referenceInterrogate.busy || referenceInterrogate.saving || editingLocked.value) return
  const epoch = ++referenceInterrogateEpoch
  Object.assign(referenceInterrogate, { index, text: '', error: '', busy: true, expectedPrompt: undefined, notice: '' })
  try {
    const result = await api.post('/ai/image-interrogate', { assetId: reference.assetId, saveToAsset: false })
    if (epoch !== referenceInterrogateEpoch || scene.references[index]?.assetId !== reference.assetId) return
    referenceInterrogate.text = result.prompt || ''
    if (result.assetId === reference.assetId && Object.hasOwn(result, 'assetPrompt') && (result.assetPrompt === null || typeof result.assetPrompt === 'string')) referenceInterrogate.expectedPrompt = result.assetPrompt
    if (!referenceInterrogate.text) referenceInterrogate.error = '反推结果为空，请稍后重试。'
  } catch (err) {
    if (epoch === referenceInterrogateEpoch) referenceInterrogate.error = err.message || '反推失败，请检查文本模型是否已配置'
  } finally {
    if (epoch === referenceInterrogateEpoch) referenceInterrogate.busy = false
  }
}
async function saveReferenceInterrogation() {
  const index = referenceInterrogate.index
  const assetId = scene.references[index]?.assetId
  if (!assetId || !referenceInterrogate.text || referenceInterrogate.expectedPrompt === undefined || referenceInterrogate.saving || editingLocked.value) return
  const epoch = referenceInterrogateEpoch
  referenceInterrogate.saving = true; referenceInterrogate.error = ''; referenceInterrogate.notice = ''
  try {
    const result = await api.put(`/ai/image-studio/assets/${encodeURIComponent(assetId)}/interrogation`, {
      prompt: referenceInterrogate.text, expectedPrompt: referenceInterrogate.expectedPrompt,
    })
    onAssetPromptSaved({ assetId, prompt: result.prompt })
    if (epoch !== referenceInterrogateEpoch || scene.references[index]?.assetId !== assetId) return
    referenceInterrogate.expectedPrompt = result.prompt
    referenceInterrogate.notice = '已替换素材提示词。'
  } catch (err) {
    if (epoch === referenceInterrogateEpoch && scene.references[index]?.assetId === assetId) referenceInterrogate.error = err.message || '保存失败，请稍后重试。'
  } finally {
    if (epoch === referenceInterrogateEpoch) referenceInterrogate.saving = false
  }
}
function applyReferenceInterrogate(mode) {
  const applied = promptApply({ content: referenceInterrogate.text }, scene, mode)
  if (!applied) return
  scene.subject = applied.subject
  scene.negativePrompt = applied.negativePrompt
  resetReferenceInterrogate()
  notice.value = mode === 'append'
    ? '已把参考图反推结果追加到画面内容，保存草稿后生效。'
    : '已用参考图反推结果替换画面内容，保存草稿后生效。'
}
function reorderReference(index, offset) { scene.references = moveReference(scene.references, index, offset); resetReferenceInterrogate() }
async function addPage() {
  if (!project.value || busy.value || project.value.pages.length >= 12 || !await confirmExportDiscard()) return
  const pages = [...project.value.pages]; pages[activePage.value] = { ...pages[activePage.value], ...currentScene() }; pages.push({ subject: '', selections: {}, pageSelections: {} })
  project.value = { ...project.value, pages }; activePage.value = pages.length - 1; applyScene(pages[activePage.value]); dirty.value = true; restorePageJob(true); notice.value = '新页面尚未保存。'
}
async function copyPage() {
  if (!project.value || busy.value || project.value.pages.length >= 12 || !await confirmExportDiscard()) return
  const pages = [...project.value.pages]
  pages[activePage.value] = { ...pages[activePage.value], ...currentScene() }
  pages.splice(activePage.value + 1, 0, currentScene())
  project.value = { ...project.value, pages }
  activePage.value++
  dirty.value = true
  restorePageJob(true)
  notice.value = '已复制页面，保存草稿后生效。'
}
function movePage(offset) {
  if (!project.value || busy.value) return
  const target = activePage.value + offset
  if (target < 0 || target >= project.value.pages.length) return
  const pages = [...project.value.pages]
  pages[activePage.value] = { ...pages[activePage.value], ...currentScene() }
  ;[pages[activePage.value], pages[target]] = [pages[target], pages[activePage.value]]
  project.value = { ...project.value, pages }; activePage.value = target; dirty.value = true
  notice.value = '页面顺序已调整，保存草稿后生效。'
}
async function deletePage() {
  if (!project.value || busy.value || project.value.pages.length < 2) return
  const projectId = project.value.id; const pageIndex = activePage.value; const pageVersion = version
  if (!await confirmExportDiscard()) return
  if (!await confirm('删除当前页面的草稿？历史生成任务与素材不会删除。', '删除页面')) return
  if (busy.value || project.value?.id !== projectId || activePage.value !== pageIndex || version !== pageVersion) return
  const pages = [...project.value.pages]; pages.splice(pageIndex, 1)
  project.value = { ...project.value, pages }; activePage.value = Math.min(pageIndex, pages.length - 1)
  applyScene(pages[activePage.value]); dirty.value = true; restorePageJob(true)
  notice.value = '页面已从草稿移除，保存后生效；历史任务和素材仍保留。'
}
async function changePage(index) {
  if (!project.value || busy.value || index === activePage.value || !await confirmExportDiscard()) return
  const wasDirty = dirty.value
  const pages = [...project.value.pages]; pages[activePage.value] = { ...pages[activePage.value], ...currentScene() }; project.value = { ...project.value, pages }
  activePage.value = index; applyScene(pages[index]); dirty.value = wasDirty; restorePageJob(true)
  notice.value = wasDirty ? '页面编辑尚未保存。' : ''
}
async function refreshProjects(options) {
  const result = await api.get('/ai/image-studio/projects', options)
  if (!disposed) projects.value = result.items
}
async function load() {
  // 后端半死时 fetch 可能永不返回，挂载就一直卡在 initializing；
  // 用一个明确的上限把控制权交回界面（超时则报错并解锁，允许刷新重试）。
  const controller = typeof AbortController === 'function' ? new AbortController() : null
  const timer = controller ? setTimeout(() => controller.abort(), 15000) : null
  timer?.unref?.()
  const options = controller ? { signal: controller.signal } : undefined
  try {
    const providerStatus = await api.get('/ai/image-provider/status', options)
    if (disposed) return
    status.value = providerStatus
    if (!providers.value.some(item => (item.modelId || '') === modelId.value)) modelId.value = providers.value[0]?.modelId || ''
    await refreshProjects(options)
  } catch (err) {
    if (!disposed) error.value = controller?.signal.aborted
      ? '加载模型与项目超时，已解除编辑锁定；请刷新后重试。'
      : err.message
  } finally { if (timer) clearTimeout(timer) }
  if (!disposed) void loadRecentAssets()
}
async function applyHanddrawQuery() {
  const request = handdrawRouteRequest(route.query, scene.subject)
  if (!request) return
  const seq = ++handdrawSeq
  const sceneVersion = version
  const query = cleanHanddrawQuery(route.query)
  try {
    const failure = await router.replace({ name: route.name, query, hash: route.hash })
    if (failure || seq !== handdrawSeq || sceneVersion !== version) return
  } catch (err) {
    if (seq === handdrawSeq) error.value = `无法清除手绘跳转参数：${err.message}`
    return
  }
  if (!provider.value) { error.value = '图片模型未加载，请检查模型配置后重新选择手绘风格。'; return }
  if (request.shouldSetSubject && !scene.subject.trim()) scene.subject = request.theme
  handdraw.value = {
    styleNumber: request.styleNumber, styleName: '', promptZh: '', themeSnapshot: scene.subject.trim() || '自由创作',
    modelId: modelId.value || '__env__', colorId: request.colorId || '', accentColorId: request.accentColorId || '', needReference: null,
  }
  markHanddrawChanged()
  await recomposeHanddraw()
}
async function loadRecentAssets() {
  if (recentAssetsLoading.value) { recentAssetsRefreshPending = true; return }
  recentAssetsLoading.value = true
  try {
    do {
      recentAssetsRefreshPending = false
      recentAssetsError.value = ''
      try {
        const result = await api.get('/assets?limit=60')
        if (disposed) return
        recentAssets.value = recentGeneratedAssets(result)
      } catch (err) { if (!disposed) recentAssetsError.value = `最近生成加载失败：${err.message}` }
    } while (!disposed && recentAssetsRefreshPending)
  } finally { if (!disposed) recentAssetsLoading.value = false }
}
function applyInterrogated({ text, mode }) {
  if (disposed || editingLocked.value) return
  const applied = promptApply({ content: text }, scene, mode)
  if (!applied) return
  scene.subject = applied.subject
  scene.negativePrompt = applied.negativePrompt
  previewAsset.value = null
  notice.value = mode === 'append'
    ? '已把反推结果追加到画面内容，保存草稿后生效。'
    : '已用反推结果替换画面内容，保存草稿后生效。'
}
async function createProject() {
  if (busy.value || projectLoading.value || disposed) return
  const target = project.value, epoch = projectLoadEpoch
  if (!await confirmExportDiscard() || disposed || projectLoading.value || busy.value || project.value !== target || projectLoadEpoch !== epoch) return
  if (project.value && dirty.value) { error.value = '当前编辑尚未保存，请先保存后再新建项目。'; return }
  busy.value = true; error.value = ''
  try {
    const wasExisting = Boolean(project.value)
    // 建项目前的默认选项是用户此刻的意图，带入项目共享默认值而不是作废。
    const draftSelections = wasExisting ? {} : { ...scene.selections }
    resetBatch()
    project.value = await api.post('/ai/image-studio/projects', { title: title.value })
    draftRevision = 0; draftToken = null; draftBlocked = false; draftGeneration++; draftState.value = ''; staleDraft.value = null
    sharedSelections.value = { ...(project.value.sharedSelections || {}), ...draftSelections }
    if (wasExisting) applyScene({})
    else scene.selections = {}
    activePage.value = 0
    restorePageJob(true)
    dirty.value = true
    await syncProjectQuery(project.value.id)
    await refreshProjects()
    notice.value = '项目已创建，请保存当前草稿。'
  }
  catch (err) { error.value = err.message } finally { busy.value = false }
}
let syncingProjectQuery = false
async function syncProjectQuery(id) {
  if (route.query.project === id) return
  syncingProjectQuery = true
  const query = { ...route.query, project: id }
  if (!id) delete query.project
  try {
    const failure = await router.replace({ name: route.name, query, hash: route.hash })
    if (!disposed && (failure || (route.query.project || undefined) !== (id || undefined))) throw new Error('项目地址同步失败')
  } finally { syncingProjectQuery = false }
}
onBeforeRouteUpdate((to, from) => {
  if (syncingProjectQuery || to.query.project === from.query.project) return true
  if (busy.value || dirty.value || exportPanels.value.some(panel => panel?.hasUnsavedChanges())) {
    error.value = '当前项目或排版尚未保存，请先保存后再切换项目。'
    return false
  }
  return true
})
let routeApplyEpoch = 0
let projectLoadEpoch = 0
let routeProjectOpening = null
let routeProjectOpeningId = null
async function applyWorkspaceRoute() {
  const epoch = ++routeApplyEpoch
  const id = route.query.project
  try {
  if (routeProjectOpening && routeProjectOpeningId === id) {
    await routeProjectOpening
    if (disposed || epoch !== routeApplyEpoch || route.query.project !== id || project.value?.id !== id) return
  } else {
    ++projectLoadEpoch
    projectLoading.value = false
    if (disposed || epoch !== routeApplyEpoch) return
    if (typeof id === 'string' && id && id !== project.value?.id) {
      const opening = openProject(id, () => route.query.project === id)
      routeProjectOpening = opening
      routeProjectOpeningId = id
      try { await opening } finally {
        if (routeProjectOpening === opening) { routeProjectOpening = null; routeProjectOpeningId = null }
      }
      if (disposed || epoch !== routeApplyEpoch || route.query.project !== id || project.value?.id !== id) return
    } else if (!id && project.value) {
      resetBatch(); draftGeneration++; draftRetryDelay = 900; draftRevision = 0; draftToken = null; draftBlocked = false; staleDraft.value = null; draftState.value = ''
      project.value = null; sharedSelections.value = {}; activePage.value = 0; title.value = '新建生图项目'; applyScene({}); dirty.value = false
      if (pollTimer) clearTimeout(pollTimer)
      pollTimer = null; pollEpoch++; job.value = null
    }
  }
  if (!disposed && epoch === routeApplyEpoch) await applyHanddrawQuery()
  } finally {
    if (!disposed && epoch === routeApplyEpoch) initializing.value = false
  }
}
watch(() => route.query, () => {
  if (workspaceReady && !disposed && !syncingProjectQuery) void applyWorkspaceRoute()
})
async function openProject(id, isCurrent = () => true) {
  if (busy.value || projectLoading.value || !id || disposed || !isCurrent()) return
  const epoch = ++projectLoadEpoch
  const valid = () => !disposed && epoch === projectLoadEpoch && isCurrent()
  if (dirty.value) { error.value = '当前编辑尚未保存，请先保存后再切换项目。'; return }
  if (id === project.value?.id) return
  projectLoading.value = true; error.value = ''
  try {
    const loaded = await api.get(`/ai/image-studio/projects/${id}`)
    if (!valid()) return
    const draft = await api.get(`/ai/image-studio/projects/${id}/draft`)
    if (!valid() || !await confirmExportDiscard() || !valid()) return
    // 确认框/加载期间若出现新的编辑（例如从弹层选了手绘风格），不能静默丢弃：
    // 留在当前项目并恢复地址，让用户先保存。
    if (dirty.value) {
      error.value = '项目加载期间内容已被修改，已取消切换；请先保存。'
      if (route.query.project !== project.value?.id) {
        try { await syncProjectQuery(project.value?.id) } catch (err) { error.value += `；项目地址恢复失败：${err.message}` }
      }
      return
    }
    const conflict = Boolean(draft.stale || (draft.draftRevision && draft.baseRevision !== loaded.revision))
    resetBatch(); draftGeneration++; draftRetryDelay = 900; draftRevision = draft.draftRevision || 0; draftToken = draft.draftToken || null; draftBlocked = conflict; staleDraft.value = conflict ? draft : null
    const restored = draft.draft !== null && !conflict && draft.draftRevision
    project.value = restored ? { ...loaded, pages: draft.pages } : loaded
    sharedSelections.value = { ...((restored ? draft.sharedSelections : loaded.sharedSelections) || {}) }
    title.value = restored ? draft.title : loaded.title; activePage.value = 0; applyScene(project.value.pages[0] || {})
    dirty.value = Boolean(restored); restorePageJob(true); void recoverLatestBatch()
    draftState.value = conflict ? '项目或草稿版本不一致，已保留服务器草稿，自动保存暂停；请刷新项目并处理冲突。' : restored ? '已恢复自动保存的草稿。' : ''
    await syncProjectQuery(id)
    if (valid()) notice.value = '已打开项目。'
  }
  catch (err) {
    if (!valid()) return
    error.value = err.message
    if (route.query.project !== project.value?.id) {
      try { await syncProjectQuery(project.value?.id) } catch { error.value += '；项目地址恢复失败。' }
    }
  } finally { if (!disposed && epoch === projectLoadEpoch) projectLoading.value = false }
}
async function saveProject() {
  if (!project.value || busy.value || projectLoading.value || projectSaving) return
  const target = project.value
  const generation = draftGeneration
  const valid = () => !disposed && !busy.value && !projectLoading.value && project.value === target && draftGeneration === generation
  projectSaving = true
  try {
  if (draftTimer) { clearTimeout(draftTimer); draftTimer = null }
  if (draftPending) await draftPending.catch(() => {})
  if (!valid()) return
  if (draftBlocked) { error.value = '草稿存在冲突，当前编辑已保留；请先处理冲突。'; return }
  if (!await confirmExportDiscard() || !valid()) return
  busy.value = true; error.value = ''
  const saveVersion = version
  const savedTitle = title.value
  const pages = [...project.value.pages]; pages[activePage.value] = { ...pages[activePage.value], ...currentScene() }
  try {
    const saved = await api.put(`/ai/image-studio/projects/${project.value.id}`, { title: savedTitle, revision: project.value.revision, draftRevision, draftToken, pages, sharedSelections: sharedSelections.value })
    draftRevision = 0; draftToken = null; draftGeneration++; draftState.value = ''
    if (version !== saveVersion) saved.pages[activePage.value] = { ...saved.pages[activePage.value], ...currentScene() }
    project.value = saved
    resetBatch()
    dirty.value = version !== saveVersion || title.value !== savedTitle
    restorePageJob(true)
    notice.value = !dirty.value ? '草稿已保存。' : '已保存提交时的草稿；之后的编辑尚未保存。'
    try { await refreshProjects() } catch (err) { notice.value += ` 项目列表刷新失败：${err.message}` }
  } catch (err) { error.value = err.message } finally { busy.value = false }
  } finally { projectSaving = false }
}
async function showPreview() {
  if (busy.value) return
  if (handdrawBusy.value || handdrawError.value) { error.value = handdrawError.value || '手绘风格正在合成，请稍候。'; return }
  if (handdraw.value && handdraw.value.modelId !== (modelId.value || '__env__')) { error.value = '手绘风格与当前模型不一致，请重新选择风格。'; return }
  busy.value = true; error.value = ''; const seq = version
  try {
    const result = await api.post('/ai/image-studio/preview', effectiveScene())
    if (seq === version) {
      preview.value = result.prompt
      previewNote.value = result.builtinReferencePlan?.textOnlyFallback
        ? '当前模型不支持参考图：手绘风格将仅使用文字描述，不发送内置风格图。'
        : ''
    }
  }
  catch (err) { if (seq === version) error.value = err.message }
  finally { busy.value = false }
}
async function loadPromptLibrary() {
  if (promptLibrary.value.length || promptLibraryLoading.value) return
  promptLibraryLoading.value = true; promptLibraryError.value = ''
  try { promptLibrary.value = await api.get('/prompts') }
  catch (err) { promptLibraryError.value = `提示词库不可用：${err.message}` }
  finally { promptLibraryLoading.value = false }
}
let promptPickerVersion = 0
let promptPickerProjectId = null
let promptPickerPage = 0
function openPromptPicker() {
  if (editingLocked.value) return
  promptPickerVersion = version
  promptPickerProjectId = project.value?.id || null
  promptPickerPage = activePage.value
  promptPickerOpen.value = true
  void loadPromptLibrary()
}
function applyPromptItem(item, mode) {
  if (editingLocked.value || disposed) return
  if (version !== promptPickerVersion || (project.value?.id || null) !== promptPickerProjectId || activePage.value !== promptPickerPage) {
    promptPickerOpen.value = false
    error.value = '当前画面已变化，请重新打开提示词库。'
    return
  }
  const applied = promptApply(item, scene, mode)
  if (!applied) return
  scene.subject = applied.subject
  scene.negativePrompt = applied.negativePrompt
  promptPickerVersion = version
  notice.value = mode === 'append'
    ? '已追加提示词库内容，保存草稿后生效。'
    : '已填入提示词库内容，保存草稿后生效。'
}
async function generate() {
  if (!preview.value || !ratio.value || busy.value || !await confirmExportDiscard()) return
  if (handdrawBusy.value || handdrawError.value) { error.value = handdrawError.value || '手绘风格正在合成，请稍候。'; return }
  if (handdraw.value && handdraw.value.modelId !== (modelId.value || '__env__')) { error.value = '手绘风格与当前模型不一致，请重新选择风格。'; return }
  if (project.value && (dirty.value || !project.value.pages[activePage.value]?.id)) { error.value = '请先保存项目草稿，再提交页面生成。'; return }
  busy.value = true; error.value = ''; const prompt = preview.value; const snapshot = effectiveScene()
  if (pollTimer) clearTimeout(pollTimer)
  pollTimer = null; pollEpoch++
  try {
    const settings = { modelId: modelId.value || '__env__', aspectRatio: ratio.value, count: count.value, expectedPrompt: prompt }
    const result = project.value
      ? await api.post(`/ai/image-studio/projects/${project.value.id}/pages/${project.value.pages[activePage.value].id}/generate`, { ...settings, revision: project.value.revision })
      : await api.post('/ai/image-studio/generations', { ...settings, scene: snapshot })
    job.value = { id: result.jobId, status: 'queued' }; notice.value = '任务已提交；进度会自动更新。'; startPolling(result.jobId)
  } catch (err) { error.value = err.message } finally { busy.value = false }
}
async function createPlan() {
  if (busy.value || !planTheme.value.trim()) return
  const theme = planTheme.value.trim(); const audience = planAudience.value; const count = Number(planCount.value)
  if (!Number.isInteger(count) || count < 1 || count > 12) { error.value = '策划页数需在 1 到 12 之间。'; return }
  if (!await confirm('将使用当前默认文本模型生成策划，可能产生费用。策划结果不会自动覆盖草稿。继续吗？', 'AI 策划')) return
  if (busy.value || planTheme.value.trim() !== theme || planAudience.value !== audience || Number(planCount.value) !== count) return
  busy.value = true; error.value = ''
  try { proposal.value = await api.post('/ai/image-studio/plan', { theme, audience, pageCount: count }) }
  catch (err) { error.value = err.message } finally { busy.value = false }
}
async function applyPlan() {
  if (!project.value || !proposal.value || busy.value) return
  const existing = project.value; const planned = proposal.value; const seq = version
  if (!await confirmExportDiscard()) return
  if (!await confirm('应用策划将替换当前项目的页面草稿；已生成的素材和历史任务不会删除。继续吗？', '应用策划')) return
  if (busy.value || project.value !== existing || proposal.value !== planned || seq !== version) return
  project.value = { ...existing, pages: planned.pages.map(page => ({ ...page })) }
  activePage.value = 0; applyScene(project.value.pages[0]); dirty.value = true; proposal.value = null; restorePageJob(true)
  notice.value = '策划已应用到草稿；请逐页检查并保存。'
}
function markHanddrawChanged() {
  version++; preview.value = ''; dirty.value = true; queueDraftSave()
}
function applyHanddraw(payload) {
  // 弹层在 fieldset 之外，加载/提交期间必须在这里再挡一次：
  // 否则会把脏编辑写进旧项目草稿，或被随后加载的新项目静默覆盖。
  if (editingLocked.value) { error.value = '项目正在加载或提交，暂不能更换手绘风格。'; return }
  if (payload.modelId !== (modelId.value || '__env__')) return
  handdrawSeq++
  handdrawBusy.value = false
  handdraw.value = { ...payload }
  handdrawPickerOpen.value = false
  handdrawError.value = ''
  markHanddrawChanged()
  notice.value = '已选择手绘风格；最终提示词由服务端编译。'
}
function clearHanddraw() {
  if (editingLocked.value) return
  handdrawSeq++
  handdraw.value = null; handdrawBusy.value = false; handdrawError.value = ''
  markHanddrawChanged()
  notice.value = '已移除手绘风格，恢复结构化提示词。'
}
async function recomposeHanddraw() {
  const current = handdraw.value
  if (!current) return
  const seq = ++handdrawSeq
  const boundModelId = modelId.value || '__env__'
  handdrawBusy.value = true; handdrawError.value = ''
  const theme = (scene.subject || '').trim() || current.themeSnapshot || '自由创作'
  try {
    const composed = await api.post('/handdraw/compose', {
      styleNumber: current.styleNumber,
      theme,
      colorId: current.colorId || null,
      accentColorId: current.accentColorId || null,
      modelId: modelId.value || undefined,
    })
    // 结果只对发起请求时的风格与模型有效；期间换了页、换了风格或换了模型都作废。
    if (
      seq !== handdrawSeq
      || handdraw.value?.styleNumber !== current.styleNumber
      || (modelId.value || '__env__') !== boundModelId
    ) return
    handdraw.value = {
      ...current, promptZh: composed.promptZh, themeSnapshot: theme,
      modelId: boundModelId, needReference: Boolean(composed.needReference),
    }
    markHanddrawChanged()
  } catch (err) {
    if (seq === handdrawSeq) handdrawError.value = `手绘风格重新合成失败：${err.message}。请重试或移除风格。`
  } finally { if (seq === handdrawSeq) handdrawBusy.value = false }
}
// 切换模型会改变「是否需要/能否发送参考图」：重新合成，避免文案承诺一张不会发出的参考图。
watch(modelId, () => { if (handdraw.value) recomposeHanddraw(); else if (handdrawBusy.value) { handdrawSeq++; handdrawBusy.value = false } }, { flush: 'sync' })
async function downloadOriginals() {
  if (!project.value || busy.value || dirty.value) return
  busy.value = true; error.value = ''
  try {
    await downloadAuthenticated(`/ai/image-studio/projects/${project.value.id}/originals.zip`, 'image-studio-originals.zip')
    notice.value = '已开始下载当前项目版本已完成页面的模型原图。'
  } catch (err) { error.value = err.message } finally { busy.value = false }
}
// 成品 ZIP：把当前版本每页已成功的模型结果按页序渲染上文字排版后打包。
// 与「原图 ZIP」区分：那个是模型原图，这个是本地合成过的成品。
async function downloadFinished() {
  if (!project.value || busy.value || dirty.value) return
  const currentProject = project.value
  busy.value = true; error.value = ''
  try {
    const manifest = await api.get(`/ai/image-studio/projects/${currentProject.id}/finished-manifest?revision=${currentProject.revision}`)
    const blob = await buildFinishedZip(manifest, {
      fetchAsset: (assetId) => fetchBlob(`/assets/${encodeURIComponent(assetId)}/raw`),
      createZip: (items, options) => createFinishedZip(items, options),
    })
    saveBlob(blob, 'image-studio-finished.zip')
    notice.value = '已开始下载当前版本带文字排版的成品 ZIP（不是模型原图）。'
  } catch (err) { error.value = err.message } finally { busy.value = false }
}
async function generateBatch() {
  if (!project.value || dirty.value || busy.value || !ratio.value || !project.value.pages.length) return
  if (project.value.pages.some(page => page.handdrawStyleNumber && page.handdrawModelId !== (modelId.value || '__env__'))) {
    error.value = '存在手绘风格与当前模型不一致的页面，请逐页重新选择风格并保存。'
    return
  }
  const currentProject = project.value
  const selectedModel = modelId.value; const selectedRatio = ratio.value; const currentVersion = version
  const pages = currentProject.pages.filter(page => page.id)
  if (pages.length !== currentProject.pages.length) { error.value = '请先保存全部页面。'; return }
  if (!await confirm(`将提交 ${pages.length} 个页面的生成任务，可能产生费用。各页会使用已保存的内容和当前模型、比例。继续吗？`, '批量生成')) return
  if (busy.value || dirty.value || project.value !== currentProject || version !== currentVersion || modelId.value !== selectedModel || ratio.value !== selectedRatio) { error.value = '项目或生成设置已变化，请重新确认。'; return }
  busy.value = true; error.value = ''; batchStatus.value = {}; stopBatchPoll(); batchRecoveryEpoch++; batchId.value = ''
  try {
    const result = await createBatch(api, {
      projectId: currentProject.id,
      revision: currentProject.revision,
      pageIds: pages.map(page => page.id),
      modelId: selectedModel || '__env__',
      aspectRatio: selectedRatio,
      idempotencyKey: batchKey(),
    })
    batchId.value = result.batchId
    batchStatus.value = batchStatusFromJobs(result.jobs)
    notice.value = `已提交 ${result.jobs?.length || 0} 个页面任务；各页面可能分别成功或失败，可逐页查看任务。`
    pollBatch(currentProject.id, result.batchId)
  } catch (err) { error.value = err.message } finally { busy.value = false }
}
function batchKey() {
  return globalThis.crypto?.randomUUID?.() || `batch-${Date.now()}-${Math.random().toString(16).slice(2)}`
}
function stopBatchPoll() { batchPollEpoch++; if (batchTimer) clearTimeout(batchTimer); batchTimer = null }
function resetBatch() { stopBatchPoll(); batchRecoveryEpoch++; batchId.value = ''; batchStatus.value = {} }
async function recoverLatestBatch() {
  const id = project.value?.id, revision = project.value?.revision, epoch = ++batchRecoveryEpoch
  if (!id || disposed) return
  try {
    const result = await api.get(`/ai/image-studio/projects/${id}/latest-batch`)
    if (disposed || epoch !== batchRecoveryEpoch || project.value?.id !== id || project.value?.revision !== revision || batchId.value) return
    if (!result.batchId) return
    batchId.value = result.batchId
    batchStatus.value = batchStatusFromJobs(result.jobs)
    if (batchHasActiveJobs(result.jobs)) void pollBatch(id, result.batchId)
  } catch (err) {
    if (!disposed && epoch === batchRecoveryEpoch && project.value?.id === id && project.value?.revision === revision) error.value = `无法恢复批次状态：${err.message}`
  }
}
async function pollBatch(projectId = project.value?.id, id = batchId.value, { silent = true } = {}) {
  stopBatchPoll()
  const epoch = batchPollEpoch
  if (disposed || !projectId || !id) return
  try {
    const result = await api.get(`/ai/image-studio/projects/${projectId}/batches/${id}`)
    if (disposed || epoch !== batchPollEpoch || project.value?.id !== projectId || batchId.value !== id) return
    batchStatus.value = batchStatusFromJobs(result.jobs)
    if (batchHasActiveJobs(result.jobs)) batchTimer = setTimeout(() => pollBatch(projectId, id), 3000)
    else { restorePageJob(); loadRecentAssets(); historyPanel.value?.refresh() }
  } catch (err) {
    if (!disposed && epoch === batchPollEpoch && project.value?.id === projectId && batchId.value === id) {
      if (!silent) error.value = `批次状态查询中断：${err.message}`
      batchTimer = setTimeout(() => pollBatch(projectId, id, { silent: false }), 5000)
    }
  }
}
async function failBatchJob(index, item) {
  if (!project.value || !batchId.value || !item?.jobId) return
  if (!await confirm(`标记第 ${index + 1} 页任务为失败？已发出的供应商请求无法取消，结果会被丢弃且不会自动重试。`, '终止过期任务')) return
  try {
    await api.post(`/ai/image-studio/projects/${project.value.id}/batches/${batchId.value}/jobs/${item.jobId}/fail`, {})
    notice.value = `第 ${index + 1} 页任务已标记为失败。`
    await pollBatch(project.value.id, batchId.value, { silent: false })
  } catch (err) { error.value = err.message }
}
async function restorePageJob(discardConfirmed = false) {
  if (!discardConfirmed && exportPanels.value.some(panel => panel?.hasUnsavedChanges())) {
    notice.value = '文字排版尚未保存；暂不刷新当前结果。'
    return
  }
  if (pollTimer) clearTimeout(pollTimer)
  pollTimer = null
  const epoch = ++pollEpoch
  job.value = null
  const projectId = project.value?.id
  const pageId = project.value?.pages[activePage.value]?.id
  if (!projectId || !pageId) return
  try {
    const result = await api.get(`/ai/image-studio/projects/${projectId}/pages/${pageId}/jobs/latest`)
    if (epoch !== pollEpoch || !result.jobId) return
    job.value = { id: result.jobId, status: '查询中' }
    startPolling(result.jobId)
  } catch (err) {
    if (epoch === pollEpoch) error.value = `无法恢复页面任务：${err.message}`
  }
}
function startPolling(id) {
  if (pollTimer) clearTimeout(pollTimer)
  const epoch = ++pollEpoch
  let rounds = 0
  async function tick() {
    if (epoch !== pollEpoch) return
    try {
      const result = await api.get(`/jobs/${id}`)
      if (epoch !== pollEpoch) return
      job.value = result
      if (['succeeded', 'failed', 'cancelled', 'stopped'].includes(result.status)) {
        pollTimer = null
        if (result.status === 'succeeded') loadRecentAssets()
        historyPanel.value?.refresh()
        return
      }
      if (++rounds >= 150) { error.value = '查询超时，任务可能仍在运行，请稍后到任务历史查看。'; pollTimer = null; return }
      pollTimer = setTimeout(tick, 2000)
    } catch (err) {
      if (epoch !== pollEpoch) return
      pollTimer = null; error.value = `任务查询中断：${err.message}`
    }
  }
  pollTimer = setTimeout(tick, 2000)
}
onBeforeRouteLeave(async () => {
  if (busy.value) { error.value = '正在保存或提交，请稍候。'; return false }
  if (!dirty.value) return true
  return await confirm('当前内容尚未保存，离开后会丢失。确定离开吗？', '未保存的草稿')
})
function beforeUnload(event) { if (dirty.value || busy.value) { event.preventDefault(); event.returnValue = '' } }
onMounted(async () => {
  window.addEventListener('beforeunload', beforeUnload)
  const initialSeq = handdrawSeq
  const initialVersion = version
  await load()
  if (disposed) return
  if (initialSeq === handdrawSeq && initialVersion === version) {
    workspaceReady = true
    await applyWorkspaceRoute()
    return
  } else {
    if (route.query.handdrawStyle) {
      try { await router.replace({ name: route.name, query: cleanHanddrawQuery(route.query), hash: route.hash }) }
      catch (err) { if (!disposed) error.value = `无法清除手绘跳转参数：${err.message}` }
    }
    if (!disposed) workspaceReady = true
  }
  if (!disposed) initializing.value = false
})
onBeforeUnmount(() => { disposed = true; handdrawSeq++; referenceInterrogateEpoch++; pollEpoch++; if (pollTimer) clearTimeout(pollTimer); if (draftTimer) clearTimeout(draftTimer); stopBatchPoll(); window.removeEventListener('beforeunload', beforeUnload) })
</script>

<template>
  <section class="image-studio">
    <header class="studio-header">
      <h1>图片生成</h1>
      <button type="button" class="studio-button" aria-controls="studio-history" @click="openHistory"><HistoryOutlined aria-hidden="true" />任务历史</button>
    </header>

    <fieldset :disabled="editingLocked" class="studio-editor">
      <StudioProjectBar
        v-model:title="title" :project="project" :projects="projects" :active-page="activePage" :dirty="dirty"
        :can-batch="Boolean(project?.pages.length && !dirty && ratio)"
        @open="openProject" @create="createProject" @save="saveProject" @page="changePage" @add="addPage"
        @copy="copyPage" @move="movePage" @remove="deletePage" @batch="generateBatch"
        @originals="downloadOriginals" @finished="downloadFinished"
      />
      <div class="studio-feedback">
        <p v-if="initializing || projectLoading" class="studio-hint" role="status">{{ projectLoading ? '正在打开项目…' : '正在加载工作台…' }}</p>
        <p v-if="error" class="studio-alert" role="alert">{{ error }}</p>
        <p v-if="notice" class="studio-notice" role="status">{{ notice }}</p>
        <p v-if="draftState" class="studio-hint" role="status">{{ draftState }}</p>
        <details v-if="staleDraft" class="studio-disclosure">
          <summary>恢复旧草稿</summary>
          <div class="studio-disclosure-body">
            <p class="studio-hint">这份草稿基于旧版本。丢弃前可先复制内容。</p>
            <textarea class="studio-textarea" readonly :value="JSON.stringify(staleDraft, null, 2)" rows="8" aria-label="旧草稿内容"></textarea>
            <div class="studio-actions"><button type="button" class="studio-button" @click="discardStaleDraft">丢弃服务器旧草稿</button></div>
          </div>
        </details>
      </div>

      <div class="studio-grid">
        <section class="studio-composer" aria-labelledby="studio-compose-heading">
          <div class="studio-stack">
            <div class="studio-section-head"><h2 id="studio-compose-heading">画面描述</h2></div>
            <textarea id="studio-subject" v-model="scene.subject" class="studio-textarea studio-subject" aria-labelledby="studio-compose-heading" maxlength="4000" rows="4" placeholder="例如：窗边的书桌，午后阳光穿过窗帘，画面留出右侧空白"></textarea>
            <div class="studio-settings" aria-label="生成设置">
              <label class="studio-label">生图模型
                <select v-model="modelId" :disabled="!providers.length">
                  <option v-if="!providers.length" value="">暂无可用模型</option>
                  <option v-for="item in providers" :key="item.modelId || '__env__'" :value="item.modelId || ''">{{ item.label }}</option>
                </select>
              </label>
              <label class="studio-label">画面比例
                <select v-model="ratio" :disabled="!ratios.length">
                  <option v-if="!ratios.length" value="">暂无尺寸</option>
                  <option v-for="item in ratios" :key="item" :value="item">{{ item }}</option>
                </select>
              </label>
              <label class="studio-label">生成数量
                <select v-model.number="count"><option v-for="value in 4" :key="value" :value="value">{{ value }} 张</option></select>
              </label>
            </div>
            <p v-if="!initializing && !providers.length" class="studio-hint">当前没有可用的生图模型。</p>
            <p v-else-if="!initializing && !ratios.length" class="studio-hint">当前模型未配置可用尺寸。</p>
            <div class="studio-actions studio-generate-actions">
              <button type="button" class="studio-button" :disabled="!scene.subject.trim()" @click="showPreview"><EyeOutlined aria-hidden="true" />预览提示词</button>
              <button type="button" class="studio-button studio-button-primary" :disabled="!preview || !ratio || Boolean(project && dirty)" @click="generate"><ThunderboltOutlined aria-hidden="true" />{{ project ? '生成本页' : '生成图片' }}</button>
            </div>
            <p v-if="project && dirty" class="studio-hint">项目版本尚未保存。</p>
            <p v-else-if="scene.subject.trim() && !preview && ratio" class="studio-hint">提示词尚未预览。</p>
            <p v-if="preview && previewNote" class="studio-notice" role="status">{{ previewNote }}</p>
            <details v-if="preview" class="studio-disclosure" open>
              <summary>编译后的提示词</summary>
              <pre class="studio-preview">{{ preview }}</pre>
            </details>
          </div>

          <div class="studio-optional">
            <button type="button" class="studio-button" @click="openPromptPicker">打开提示词库</button>

            <details class="studio-disclosure" @toggle="activateStyles">
              <summary>风格与构图 <span v-if="handdraw" class="studio-hint">{{ handdraw.styleName || handdraw.styleNumber }}</span></summary>
              <div class="studio-disclosure-body">
                <div class="studio-actions">
                  <button type="button" class="studio-button" @click="handdrawPickerOpen = true">{{ handdraw ? '更换手绘风格' : '选择手绘风格' }}</button>
                  <button v-if="handdraw" type="button" class="studio-button" @click="clearHanddraw">移除风格</button>
                  <button v-if="handdraw && handdrawError" type="button" class="studio-button" @click="recomposeHanddraw">重试合成</button>
                  <span v-if="handdrawBusy" class="studio-hint" role="status">正在重新合成…</span>
                </div>
                <p class="studio-hint">{{ project ? '选择仅影响当前页；其他页面不受影响。' : '选择用于当前画面。' }}</p>
                <StudioSelections v-if="stylesActivated" server :read-only="editingLocked" :catalogs="catalogs" :selections="project ? sharedSelections : scene.selections" :overrides="visibleOverrides" @select="select" @override="override" />
              </div>
            </details>
            <p v-if="handdrawError" class="studio-alert" role="alert">{{ handdrawError }}</p>

            <details class="studio-disclosure">
              <summary>参考图 <span class="studio-hint">{{ scene.references.length }} / 4</span></summary>
              <div class="studio-disclosure-body">
                <label class="studio-label">上传参考图 <input type="file" multiple accept="image/png,image/jpeg,image/webp,image/gif" :disabled="scene.references.length >= 4" @change="addReference"></label>
                <p class="studio-hint">参考图按顺序发送；如果模型不支持，不会自动丢弃参考图重试。</p>
                <div v-for="(reference, index) in scene.references" :key="`${reference.assetId}-${index}`" class="studio-reference studio-stack">
                  <label class="studio-label">第 {{ index + 1 }} 张的作用
                    <select v-model="reference.role">
                      <option value="pose">姿势</option><option value="clothes">服装</option><option value="portrait">人像</option><option value="style">主体画风</option><option value="sceneStyle">场景画风</option><option value="anchor">主体一致性</option><option value="other">辅助参考</option>
                    </select>
                  </label>
                  <div class="studio-actions">
                    <button type="button" class="studio-button" :disabled="index === 0" :aria-label="`上移第 ${index + 1} 张参考图`" @click="reorderReference(index, -1)">上移</button>
                    <button type="button" class="studio-button" :disabled="index === scene.references.length - 1" :aria-label="`下移第 ${index + 1} 张参考图`" @click="reorderReference(index, 1)">下移</button>
                    <button type="button" class="studio-button" @click="removeReference(index)">移除参考图</button>
                    <button type="button" class="studio-button" :disabled="referenceInterrogate.busy" @click="interrogateReference(index)">{{ referenceInterrogate.busy && referenceInterrogate.index === index ? '反推中…' : '反推提示词' }}</button>
                  </div>
                  <div v-if="referenceInterrogate.index === index && (referenceInterrogate.text || referenceInterrogate.error)" class="studio-stack">
                    <p v-if="referenceInterrogate.error" class="studio-alert" role="alert">{{ referenceInterrogate.error }}</p>
                    <template v-if="referenceInterrogate.text">
                      <p class="studio-preview">{{ referenceInterrogate.text }}</p>
                      <p v-if="referenceInterrogate.notice" class="studio-hint" role="status">{{ referenceInterrogate.notice }}</p>
                      <p v-if="referenceInterrogate.expectedPrompt === undefined" class="studio-hint">无法获取素材原提示词，暂不能保存。</p>
                      <div class="studio-actions">
                        <button type="button" class="studio-button" :disabled="referenceInterrogate.saving || referenceInterrogate.expectedPrompt === undefined" @click="saveReferenceInterrogation">{{ referenceInterrogate.saving ? '保存中…' : '保存为素材提示词（替换现有提示词）' }}</button>
                        <button type="button" class="studio-button" @click="applyReferenceInterrogate('replace')">替换画面内容</button>
                        <button type="button" class="studio-button" @click="applyReferenceInterrogate('append')">追加到画面内容</button>
                      </div>
                    </template>
                  </div>
                </div>
              </div>
            </details>

            <details class="studio-disclosure">
              <summary>进阶设置</summary>
              <div class="studio-disclosure-body">
                <label class="studio-label">不希望出现的内容<textarea v-model="scene.negativePrompt" class="studio-textarea" maxlength="2000" rows="2" placeholder="例如：模糊、文字水印"></textarea></label>
                <label class="studio-label">随机种子<input v-model.number="scene.seed" type="number" min="0" max="2147483647" step="1" placeholder="留空为随机"></label>
                <p class="studio-hint">负向词和种子的支持方式取决于模型。</p>
              </div>
            </details>
            <details class="studio-disclosure">
              <summary>AI 策划</summary>
              <div class="studio-disclosure-body">
                <label class="studio-label">主题<input v-model="planTheme" maxlength="2000"></label>
                <label class="studio-label">目标受众<input v-model="planAudience" maxlength="500"></label>
                <label class="studio-label">页数<input v-model.number="planCount" type="number" min="1" max="12"></label>
                <p class="studio-hint">调用默认文本模型，可能产生费用。</p>
                <div class="studio-actions"><button type="button" class="studio-button" :disabled="!planTheme.trim()" @click="createPlan">生成策划方案</button><button type="button" class="studio-button" :disabled="!proposal || !project" @click="applyPlan">应用到项目</button></div>
                <div v-if="proposal"><p class="studio-hint">实际模型：{{ proposal.modelCode || '未知' }}{{ proposal.fallbackUsed ? '（使用了备用模型）' : '' }}</p><ol class="studio-list"><li v-for="(page, index) in proposal.pages" :key="index">{{ page.subject }}</li></ol></div>
              </div>
            </details>
          </div>
        </section>

        <div class="studio-output">
          <StudioResultStage :job="job" :project="project" :active-page="activePage">
            <div v-for="(url, index) in job?.result?.assetUrls || []" :key="job.result.assetIds?.[index] || index" class="studio-stack">
              <img class="studio-result-image" :src="url" :alt="`生成结果 ${index + 1}`">
              <StudioImageExport v-if="job.result.assetIds?.[index]" ref="exportPanels" :key="job.result.assetIds[index]" :asset-id="job.result.assetIds[index]" />
            </div>
          </StudioResultStage>
          <details v-if="project && Object.keys(batchStatus).length" open class="studio-disclosure">
            <summary>批量生成进度</summary>
            <ul class="studio-list">
              <li v-for="(page, index) in project.pages" :key="page.id">
                第 {{ index + 1 }} 页：{{ batchStatus[page.id]?.status || '等待' }} {{ batchStatus[page.id]?.error || '' }}
                <button v-if="batchStatus[page.id]?.leaseExpired" type="button" class="studio-button" @click="failBatchJob(index, batchStatus[page.id])">终止过期任务</button>
              </li>
            </ul>
          </details>
          <details class="studio-disclosure">
            <summary>最近生成 <span v-if="recentAssets.length" class="studio-hint">{{ recentAssets.length }} 张</span></summary>
            <StudioGallery :assets="recentAssets" :loading="recentAssetsLoading" :error="recentAssetsError" @open="previewAsset = $event" />
          </details>
        </div>
      </div>
    </fieldset>

    <details id="studio-history" ref="historyDisclosure" class="studio-disclosure studio-archive" @toggle="activateHistory">
      <summary><HistoryOutlined aria-hidden="true" />任务历史</summary>
      <StudioLegacyHistory v-if="historyActivated" ref="historyPanel" @preview="previewAsset = $event" />
    </details>
    <StudioPromptPicker v-if="promptPickerOpen" v-model:keyword="promptKeyword" v-model:type="promptType" v-model:category="promptCategory" :items="filteredPrompts" :categories="promptCategoryOptions" :total="promptLibrary.length" :loading="promptLibraryLoading" :error="promptLibraryError" :can-append="Boolean(scene.subject.trim())" :read-only="editingLocked" @close="promptPickerOpen = false" @retry="loadPromptLibrary" @apply="applyPromptItem" />
    <StudioAssetPreview v-if="previewAsset" :asset="previewAsset" :read-only="editingLocked" @close="previewAsset = null" @apply="applyInterrogated" @saved="onAssetPromptSaved" />
    <StudioHanddrawStyle v-if="handdrawPickerOpen" :model-id="modelId" :subject="scene.subject" :read-only="editingLocked" @close="handdrawPickerOpen = false" @select="applyHanddraw" />
  </section>
</template>
