const ACTIVE = new Set(['queued', 'running'])

export function batchStatusFromJobs(jobs) {
  const state = {}
  for (const item of jobs || []) {
    if (!item?.pageId) continue
    state[item.pageId] = {
      status: item.status || 'queued',
      jobId: item.jobId || '',
      error: item.errorCode || '',
      leaseExpired: Boolean(item.leaseExpired),
    }
  }
  return state
}

export function batchHasActiveJobs(jobs) {
  return (jobs || []).some(item => ACTIVE.has(item?.status))
}

export function createBatch(api, { projectId, revision, pageIds, modelId, aspectRatio, idempotencyKey }) {
  return api.post(`/ai/image-studio/projects/${projectId}/batches`, {
    revision, pageIds, modelId, aspectRatio, idempotencyKey,
  })
}
