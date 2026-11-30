import { ApiError, tokenStore, type ApiClient } from './client'
import type { ApiErrorBody } from './types'

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {}
  const token = tokenStore.get()
  if (token) headers.Authorization = `Bearer ${token}`
  let payload: BodyInit | undefined
  if (body instanceof FormData) payload = body
  else if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
    payload = JSON.stringify(body)
  }

  let res: Response
  try {
    res = await fetch(`/api${path}`, { method, headers, body: payload })
  } catch {
    throw new ApiError(0, 'NETWORK', '서버에 연결할 수 없습니다.')
  }
  if (res.status === 204) return undefined as T
  const text = await res.text()
  const data = text ? JSON.parse(text) : null
  if (!res.ok) {
    const err = (data ?? {}) as Partial<ApiErrorBody>
    throw new ApiError(res.status, err.code ?? 'UNKNOWN', err.message ?? `요청 실패 (${res.status})`)
  }
  return data as T
}

const enc = encodeURIComponent

export const httpApi: ApiClient = {
  register: (email, password) => request('POST', '/auth/register', { email, password }),
  login: (email, password) => request('POST', '/auth/login', { email, password }),
  me: () => request('GET', '/auth/me'),

  listProjects: () => request('GET', '/projects'),
  getProject: (id) => request('GET', `/projects/${enc(id)}`),
  createProject: (req) => request('POST', '/projects', req),
  updateProject: (id, req) => request('PATCH', `/projects/${enc(id)}`, req),
  deleteProject: (id) => request('DELETE', `/projects/${enc(id)}`),
  uploadZip: (id, file) => {
    const form = new FormData()
    form.append('file', file)
    return request('POST', `/projects/${enc(id)}/files`, form)
  },
  importGithub: (id, url) => request('POST', `/projects/${enc(id)}/github`, { url }),
  listFiles: (id) => request('GET', `/projects/${enc(id)}/files`),

  listAnalyses: (id) => request('GET', `/projects/${enc(id)}/analyses`),
  createAnalysis: (id, options) => request('POST', `/projects/${enc(id)}/analyses`, options),
  getAnalysis: (id) => request('GET', `/analyses/${enc(id)}`),
  cancelAnalysis: (id) => request('POST', `/analyses/${enc(id)}/cancel`),
  listAnalysisFiles: (id) => request('GET', `/analyses/${enc(id)}/files`),
  getAnalysisFileContent: (id, fileId) => request('GET', `/analyses/${enc(id)}/files/${enc(fileId)}/content`),
  listIssues: (id) => request('GET', `/analyses/${enc(id)}/issues`),
  updateIssueTriage: (issueId, triage) => request('PATCH', `/issues/${enc(issueId)}`, { triage }),
  applySuggestion: (issueId) => request('POST', `/issues/${enc(issueId)}/apply-suggestion`),
  compareWithParent: (id) => request('GET', `/analyses/${enc(id)}/comparison`),
}
