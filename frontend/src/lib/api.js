const API_BASE = import.meta.env.VITE_API_BASE || '/api'

async function handle(res) {
  if (!res.ok) {
    const text = await res.text().catch(() => '')
    throw new Error(`${res.status} ${res.statusText}: ${text.slice(0, 200)}`)
  }
  return res.json()
}

export function listRuns({ source } = {}) {
  const qs = source ? `?source=${encodeURIComponent(source)}` : ''
  return fetch(`${API_BASE}/runs${qs}`).then(handle)
}

export function getRun(id) {
  return fetch(`${API_BASE}/runs/${id}`).then(handle)
}

export function listExamples(id, { status, persona, difficulty, limit = 200, offset = 0 } = {}) {
  const p = new URLSearchParams()
  if (status) p.set('status', status)
  if (persona) p.set('persona', persona)
  if (difficulty) p.set('difficulty', difficulty)
  p.set('limit', limit)
  p.set('offset', offset)
  return fetch(`${API_BASE}/runs/${id}/examples?${p}`).then(handle)
}

export function deleteRun(id) {
  return fetch(`${API_BASE}/runs/${id}`, { method: 'DELETE' }).then(handle)
}

export function uploadResults({ name, file, datasetId, model, fewShot, precision, trainingParams }) {
  const fd = new FormData()
  fd.set('file', file)
  fd.set('dataset_id', String(datasetId))
  if (name) fd.set('name', name)
  if (model) fd.set('model', model)
  if (fewShot !== undefined && fewShot !== '') fd.set('few_shot', String(fewShot))
  if (precision) fd.set('precision', precision)
  if (trainingParams) fd.set('training_params', trainingParams)
  return fetch(`${API_BASE}/runs/upload`, { method: 'POST', body: fd }).then(handle)
}

export function listDatasets() {
  return fetch(`${API_BASE}/datasets`).then(handle)
}

export function getDataset(id) {
  return fetch(`${API_BASE}/datasets/${id}`).then(handle)
}

export function listDatasetExamples(id, { difficulty, persona, limit = 500, offset = 0 } = {}) {
  const p = new URLSearchParams()
  if (difficulty) p.set('difficulty', difficulty)
  if (persona) p.set('persona', persona)
  p.set('limit', limit)
  p.set('offset', offset)
  return fetch(`${API_BASE}/datasets/${id}/examples?${p}`).then(handle)
}

export function createDataset({ name, description, file }) {
  const fd = new FormData()
  fd.set('file', file)
  fd.set('name', name)
  if (description) fd.set('description', description)
  return fetch(`${API_BASE}/datasets`, { method: 'POST', body: fd }).then(handle)
}

export function deleteDataset(id) {
  return fetch(`${API_BASE}/datasets/${id}`, { method: 'DELETE' }).then(handle)
}

export function splitDataset(id, { trainName, evalName, evalRatio, mode, seed }) {
  return fetch(`${API_BASE}/datasets/${id}/split`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      train_name: trainName,
      eval_name: evalName,
      eval_ratio: evalRatio,
      mode,
      seed,
    }),
  }).then(handle)
}

export function datasetJsonlUrl(id) {
  return `${API_BASE}/datasets/${id}/jsonl`
}
