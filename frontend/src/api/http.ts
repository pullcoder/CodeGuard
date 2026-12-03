import { ApiError, type ApiClient } from './client'
import type { ApiErrorBody } from './types'

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  // 세션 쿠키(httpOnly)는 브라우저가 자동으로 보낸다. 상태 변경 요청에는 CSRF 방어용 헤더를 붙인다.
  const headers: Record<string, string> = { 'X-Requested-With': 'codeguard' }
  let payload: BodyInit | undefined
  if (body instanceof FormData) payload = body
  else if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
    payload = JSON.stringify(body)
  }

  let res: Response
  try {
    res = await fetch(`/api${path}`, { method, headers, body: payload, credentials: 'same-origin' })
  } catch {
    throw new ApiError(0, 'NETWORK', '서버에 연결할 수 없습니다.')
  }
  if (res.status === 204) return undefined as T
  const text = await res.text()
  let data: unknown = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    throw new ApiError(res.status, 'BAD_RESPONSE', `서버 응답을 해석할 수 없습니다 (${res.status})`)
  }
  if (!res.ok) {
    const err = (data ?? {}) as Partial<ApiErrorBody>
    throw new ApiError(res.status, err.code ?? 'UNKNOWN', err.message ?? `요청 실패 (${res.status})`)
  }
  return data as T
}

const enc = encodeURIComponent

export const httpApi: ApiClient = {
  register: (email, password, ageConfirmed) => request('POST', '/auth/register', { email, password, ageConfirmed }),
  login: (email, password) => request('POST', '/auth/login', { email, password }),
  logout: () => request('POST', '/auth/logout'),
  deleteAccount: (password) => request('DELETE', '/auth/me', { password }),
  changePassword: (currentPassword, newPassword) => request('POST', '/auth/password', { currentPassword, newPassword }),
  me: () => request('GET', '/auth/me'),
  meta: () => request('GET', '/meta'),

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
  listTests: (id) => request('GET', `/analyses/${enc(id)}/tests`),
  updateIssueTriage: (issueId, triage) => request('PATCH', `/issues/${enc(issueId)}`, { triage }),
  suppressRule: (issueId) => request('POST', `/issues/${enc(issueId)}/suppress-rule`),
  listSuppressions: (id) => request('GET', `/projects/${enc(id)}/suppressions`),
  deleteSuppression: (id, sid) => request('DELETE', `/projects/${enc(id)}/suppressions/${enc(sid)}`),
  applySuggestion: (issueId) => request('POST', `/issues/${enc(issueId)}/apply-suggestion`),
  compareWithParent: (id) => request('GET', `/analyses/${enc(id)}/comparison`),
}
