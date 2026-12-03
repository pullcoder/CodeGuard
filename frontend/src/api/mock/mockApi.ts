// 브라우저 안에서 동작하는 Mock 백엔드. 실제 API(docs/API.md)와 같은 입출력·오류 형식을 따른다.
import { unzipSync, strFromU8 } from 'fflate'
import { ApiError, type ApiClient } from '../client'
import {
  SEVERITIES,
  isRunning,
  type Analysis,
  type AnalysisOptions,
  type AnalysisStatus,
  type AnalysisSummary,
  type FileContent,
  type Issue,
  type Meta,
  type Project,
  type SeverityCounts,
  type SourceFile,
  type Suppression,
  type TestCase,
  type User,
} from '../types'
import { inspectZipEntries, normalizeEntryPath, parseGithubUrl, validateEmail, validatePassword, validateProjectName, validateZipFile } from '../../lib/validation'
import { analyze, applyPatch, checksum } from './analyzer'
import { GITHUB_SAMPLE_FILES, SAMPLE_FILES } from './fixtures'

interface StoredUser extends User {
  passwordHash: string
}
interface StoredFile extends SourceFile {
  content: string
}
interface StoredProject extends Omit<Project, 'latestAnalysis' | 'fileCount' | 'lineCount'> {
  userId: string
}
interface StoredAnalysis extends Analysis {
  /** 분석 시점의 파일 스냅샷 */
  files: StoredFile[]
}
interface DB {
  users: StoredUser[]
  projects: StoredProject[]
  files: Record<string, StoredFile[]>
  analyses: StoredAnalysis[]
  issues: Issue[]
  tests?: TestCase[]
  suppressions?: (Suppression & { projectId: string; key: string })[]
  seq: number
}

const STORAGE_KEY = 'cg.mockdb.v2'
const TOKEN_KEY = 'cg.mock.session'

/** Mock 전용 세션 (실제 서버는 httpOnly 쿠키를 사용한다) */
export const mockSession = {
  get(): string | null {
    try {
      return sessionStorage.getItem(TOKEN_KEY)
    } catch {
      return null
    }
  },
  set(userId: string | null) {
    try {
      if (userId) sessionStorage.setItem(TOKEN_KEY, userId)
      else sessionStorage.removeItem(TOKEN_KEY)
    } catch {
      /* noop */
    }
  },
}
const MODEL = 'mock-llm (미연결)'
const SEMGREP = { semgrep: '1.97.0', ruleset: 'p/python' }

/** 단계별 소요 시간(ms). 테스트에서 줄일 수 있다. */
export const mockTiming = {
  latency: 150,
  stages: { PENDING: 600, PREPROCESSING: 900, STATIC_ANALYSIS: 1500, AI_ANALYSIS: 2000, TEST_GENERATION: 1500, TEST_EXECUTION: 1500 } as Record<string, number>,
}

const emptyDb = (): DB => ({ users: [], projects: [], files: {}, analyses: [], issues: [], seq: 1 })

function load(): DB {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (raw) return { ...emptyDb(), ...JSON.parse(raw) }
  } catch {
    /* 손상되었거나 저장소 사용 불가 */
  }
  return emptyDb()
}

let db: DB = load()

function save() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(db))
  } catch {
    /* 용량 초과 등: 메모리에서만 유지 */
  }
}

export function resetMockDb() {
  db = emptyDb()
  try {
    localStorage.removeItem(STORAGE_KEY)
  } catch {
    /* noop */
  }
}

const id = (prefix: string) => `${prefix}_${(db.seq++).toString(36)}${Math.random().toString(36).slice(2, 6)}`
const now = () => new Date().toISOString()
const delay = () => new Promise((r) => setTimeout(r, mockTiming.latency))
const clone = <T>(v: T): T => structuredClone(v)

const fail = (status: number, code: string, message: string): never => {
  throw new ApiError(status, code, message)
}

async function sha256(s: string): Promise<string> {
  const buf = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(s))
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, '0')).join('')
}

function currentUser(): StoredUser {
  const userId = mockSession.get()
  const user = db.users.find((u) => u.id === userId)
  if (!user) fail(401, 'UNAUTHORIZED', '로그인이 필요합니다.')
  return user!
}

function ownProject(projectId: string): StoredProject {
  const user = currentUser()
  const p = db.projects.find((x) => x.id === projectId)
  // 다른 사용자 프로젝트는 존재 여부도 노출하지 않는다.
  if (!p || p.userId !== user.id) fail(404, 'NOT_FOUND', '프로젝트를 찾을 수 없습니다.')
  return p!
}

function ownAnalysis(analysisId: string): StoredAnalysis {
  const a = db.analyses.find((x) => x.id === analysisId)
  if (!a) fail(404, 'NOT_FOUND', '분석을 찾을 수 없습니다.')
  ownProject(a!.projectId)
  return a!
}

const zeroCounts = (): SeverityCounts => Object.fromEntries(SEVERITIES.map((s) => [s, 0])) as SeverityCounts

function makeFiles(map: Record<string, string>): StoredFile[] {
  return Object.entries(map)
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([path, content]) => ({
      id: id('f'),
      path,
      language: path.endsWith('.py') ? 'python' : 'text',
      analyzed: path.endsWith('.py'),
      checksum: checksum(content),
      size: new TextEncoder().encode(content).length,
      lineCount: content === '' ? 0 : content.split('\n').length,
      content,
    }))
}

/** 경과 시간에 따라 분석 단계를 진행시킨다 (서버 워커를 흉내낸다). */
function advance(a: StoredAnalysis) {
  if (!isRunning(a.status)) return
  const order: AnalysisStatus[] = [
    'PENDING',
    'PREPROCESSING',
    'STATIC_ANALYSIS',
    ...(a.options.aiReview ? (['AI_ANALYSIS'] as AnalysisStatus[]) : []),
    ...(a.options.generateTests ? (['TEST_GENERATION', 'TEST_EXECUTION'] as AnalysisStatus[]) : []),
  ]
  let t = Date.now() - new Date(a.createdAt).getTime()
  let status: AnalysisStatus | null = null
  for (const s of order) {
    t -= mockTiming.stages[s]
    if (t < 0) {
      status = s
      break
    }
  }
  if (status) {
    if (status !== a.status) {
      a.status = status
      if (status !== 'PENDING' && !a.startedAt) a.startedAt = now()
      save()
    }
    return
  }
  finalize(a)
}

function finalize(a: StoredAnalysis) {
  a.startedAt ??= a.createdAt
  const py = a.files.filter((f) => f.path.endsWith('.py'))
  if (py.length === 0) {
    a.status = 'FAILED'
    a.error = '분석할 Python 파일이 없습니다.'
  } else {
    const raw = analyze(py, { aiReview: a.options.aiReview })
    const sups = (db.suppressions ?? []).filter((s) => s.projectId === a.projectId)
    const issues: Issue[] = raw.map((r) => {
      const byIssue = sups.some((s) => s.kind === 'issue' && s.key === r.fingerprint)
      const byRule = !byIssue && sups.some((s) => s.kind === 'rule' && s.key === r.ruleId)
      return { ...r, triage: byIssue || byRule ? 'false_positive' : 'open', triageBy: byIssue ? 'memory' : byRule ? 'rule' : null } as const
    }).map((r) => ({
      ...r,
      id: id('i'),
      analysisId: a.id,
      aiReview: r.aiReview ? { ...r.aiReview, modelName: MODEL } : null,
    }))
    db.issues.push(...issues)
    if (a.options.generateTests) {
      const tests = mockTests(a.id, py)
      db.tests = [...(db.tests ?? []), ...tests]
      const covered = tests.filter((t) => t.coverage !== null)
      a.testCoverage = covered.length ? Math.round((covered.reduce((s, t) => s + (t.coverage ?? 0), 0) / covered.length) * 10) / 10 : null
    }
    a.languages = [{ language: 'python', files: py.length, analyzed: true }]
    if (a.options.aiReview) {
      const worst = [...issues].sort((x, y) => SEVERITIES.indexOf(x.severity) - SEVERITIES.indexOf(y.severity)).slice(0, 3)
      a.aiSummary = {
        summary: `Python ${py.length}개 파일로 된 프로젝트입니다. (Mock 요약)`,
        architecture: 'Mock 모드에서는 실제 AI 대신 정적 결과로 요약을 만듭니다.',
        riskAreas: [...new Set(worst.map((i) => i.path))].map((path) => ({ path, reason: worst.find((i) => i.path === path)!.title })),
        recommendations: worst.map((i) => `${i.path.split('/').at(-1)}:${i.lineStart} ${i.title} 수정`),
      }
    }
    a.status = 'COMPLETED'
    const open = issues.filter((i) => i.triage === 'open')
    a.severityCounts = zeroCounts()
    for (const i of open) a.severityCounts[i.severity]++
    a.issueCount = open.length
    a.falsePositiveCount = issues.length - open.length
    a.sourceCounts = { semgrep: open.filter((i) => i.source === 'semgrep').length, llm: open.filter((i) => i.source === 'llm').length, osv: open.filter((i) => i.source === 'osv').length }
  }
  a.completedAt = now()
  a.durationMs = new Date(a.completedAt).getTime() - new Date(a.createdAt).getTime()
  save()
}

/** Mock 테스트 생성: 최상위 함수마다 가짜 pytest 와 결과를 만든다 (실제로 실행하지 않음). */
function mockTests(analysisId: string, files: StoredFile[]): TestCase[] {
  const out: TestCase[] = []
  for (const f of files) {
    if (f.path.startsWith('tests/')) continue
    const lines = f.content.split('\n')
    lines.forEach((line, i) => {
      const m = /^def (\w+)\(([^)]*)\)/.exec(line)
      if (!m || out.length >= 6) return
      let end = i + 1
      while (end < lines.length && (lines[end].startsWith(' ') || lines[end] === '')) end++
      const body = lines.slice(i, end).join('\n')
      const divides = /\/\/|\s\/\s/.test(body)
      const module = f.path.replace(/\.py$/, '').replaceAll('/', '.')
      out.push({
        id: id('t'),
        analysisId,
        fileId: f.id,
        path: f.path,
        function: m[1],
        lineStart: i + 1,
        lineEnd: end,
        framework: 'pytest',
        code: `from ${module} import ${m[1]}\n\n\ndef test_${m[1]}_normal():\n    assert ${m[1]} is not None\n` + (divides ? `\n\ndef test_${m[1]}_zero():\n    import pytest\n    with pytest.raises(ValueError):\n        ${m[1]}(1, 0)\n` : ''),
        rationale: 'Mock: 정상 입력과 경계값(0)을 확인합니다.',
        modelName: MODEL,
        status: divides ? 'failed' : 'passed',
        testsTotal: divides ? 2 : 1,
        testsPassed: 1,
        testsFailed: divides ? 1 : 0,
        testsError: 0,
        durationMs: 12,
        coverage: divides ? 100 : 66.7,
        output: divides ? '[failed] test_zero\nZeroDivisionError: integer division or modulo by zero' : '',
      })
    })
  }
  return out
}

/** 열린 이슈 기준으로 요약 수치를 다시 센다 */
function recount(a: StoredAnalysis) {
  if (a.status !== 'COMPLETED') return
  const all = db.issues.filter((i) => i.analysisId === a.id)
  const open = all.filter((i) => i.triage === 'open')
  a.severityCounts = zeroCounts()
  for (const i of open) a.severityCounts[i.severity]++
  a.issueCount = open.length
  a.falsePositiveCount = all.length - open.length
  a.sourceCounts = { semgrep: open.filter((i) => i.source === 'semgrep').length, llm: open.filter((i) => i.source === 'llm').length, osv: open.filter((i) => i.source === 'osv').length }
}

const publicAnalysis = (a: StoredAnalysis): Analysis => {
  const { files: _files, ...rest } = a
  return clone(rest)
}

function summarize(projectId: string): AnalysisSummary | null {
  const list = db.analyses.filter((a) => a.projectId === projectId)
  list.forEach(advance)
  const a = list.at(-1)
  return a ? { id: a.id, number: a.number, status: a.status, createdAt: a.createdAt, severityCounts: clone(a.severityCounts), issueCount: a.issueCount } : null
}

function toProject(p: StoredProject): Project {
  const files = db.files[p.id] ?? []
  const { userId: _u, ...rest } = p
  return clone({
    ...rest,
    fileCount: files.length,
    lineCount: files.reduce((s, f) => s + f.lineCount, 0),
    latestAnalysis: summarize(p.id),
  })
}

const stripContent = (f: StoredFile): SourceFile => {
  const { content: _c, ...rest } = f
  return rest
}

function newAnalysis(projectId: string, files: StoredFile[], options: AnalysisOptions, extra?: Partial<Analysis>): StoredAnalysis {
  const number = db.analyses.filter((a) => a.projectId === projectId).length + 1
  const a: StoredAnalysis = {
    id: id('a'),
    projectId,
    number,
    status: 'PENDING',
    options,
    createdAt: now(),
    startedAt: null,
    completedAt: null,
    durationMs: null,
    severityCounts: zeroCounts(),
    issueCount: 0,
    sourceCounts: { semgrep: 0, llm: 0, osv: 0 },
    fileCount: files.length,
    toolVersions: { ...SEMGREP, model: options.aiReview ? MODEL : null },
    error: null,
    parentAnalysisId: null,
    appliedIssueId: null,
    ...extra,
    files: clone(files),
  }
  db.analyses.push(a)
  save()
  return a
}

function seedDemo(user: StoredUser) {
  const p: StoredProject = {
    id: id('p'),
    userId: user.id,
    name: 'payment-service',
    description: '결제·리포트 API (데모 프로젝트)',
    language: 'python',
    source: { type: 'zip', fileName: 'payment-service.zip' },
    createdAt: now(),
    updatedAt: now(),
  }
  db.projects.push(p)
  db.files[p.id] = makeFiles(SAMPLE_FILES)
  const a = newAnalysis(p.id, db.files[p.id], { aiReview: true })
  const created = Date.now() - 60 * 60 * 1000
  a.createdAt = new Date(created).toISOString()
  finalize(a)
  // 데모 이력: 1시간 전에 2분 14초 걸린 분석으로 표시
  a.startedAt = new Date(created + 600).toISOString()
  a.completedAt = new Date(created + 134_000).toISOString()
  a.durationMs = 134_000
  save()
}

async function readZip(file: File): Promise<Record<string, string>> {
  const err = validateZipFile(file)
  if (err) fail(400, 'INVALID_FILE', err)
  let entries: Record<string, Uint8Array>
  try {
    entries = unzipSync(new Uint8Array(await file.arrayBuffer()))
  } catch {
    return fail(400, 'INVALID_ZIP', 'ZIP 파일을 읽을 수 없습니다.')
  }
  const check = inspectZipEntries(Object.entries(entries).map(([name, data]) => ({ name, size: data.length })))
  if (!check.ok) return fail(400, 'INVALID_ZIP', check.error)
  const out: Record<string, string> = {}
  for (const [name, data] of Object.entries(entries)) {
    const path = normalizeEntryPath(name)
    if (path && check.value.sources.includes(path)) out[path] = strFromU8(data)
  }
  return stripCommonRoot(out)
}

/** project-main/app/x.py 처럼 최상위 폴더 하나로 감싼 ZIP이면 그 폴더를 벗긴다. 그 폴더가 Python 패키지면 유지한다. */
function stripCommonRoot(map: Record<string, string>): Record<string, string> {
  const paths = Object.keys(map)
  const first = paths[0]?.split('/')[0]
  if (!first || `${first}/__init__.py` in map || !paths.every((p) => p.includes('/') && p.split('/')[0] === first)) return map
  return Object.fromEntries(Object.entries(map).map(([p, c]) => [p.slice(first.length + 1), c]))
}

export const mockApi: ApiClient = {
  async register(email, password, ageConfirmed) {
    await delay()
    const e = validateEmail(email) ?? validatePassword(password, email)
    if (e) fail(422, 'VALIDATION', e)
    if (!ageConfirmed) fail(422, 'AGE_REQUIRED', '만 14세 이상만 가입할 수 있습니다.')
    const normalized = email.trim().toLowerCase()
    if (db.users.some((u) => u.email === normalized)) fail(409, 'EMAIL_TAKEN', '이미 가입된 이메일입니다.')
    const user: StoredUser = { id: id('u'), email: normalized, createdAt: now(), passwordHash: await sha256(password) }
    db.users.push(user)
    seedDemo(user)
    save()
    const { passwordHash: _p, ...pub } = user
    mockSession.set(user.id)
    return { user: pub }
  },

  async login(email, password) {
    await delay()
    const user = db.users.find((u) => u.email === email.trim().toLowerCase())
    // 계정 존재 여부를 구분하지 않는 동일 메시지
    if (!user || user.passwordHash !== (await sha256(password))) fail(401, 'INVALID_CREDENTIALS', '이메일 또는 비밀번호가 올바르지 않습니다.')
    const { passwordHash: _p, ...pub } = user!
    mockSession.set(user!.id)
    return { user: pub }
  },

  async logout() {
    await delay()
    mockSession.set(null)
  },

  async changePassword(currentPassword, newPassword) {
    await delay()
    const user = currentUser()
    if (user.passwordHash !== (await sha256(currentPassword))) fail(401, 'INVALID_CREDENTIALS', '현재 비밀번호가 올바르지 않습니다.')
    const e = validatePassword(newPassword, user.email)
    if (e) fail(422, 'VALIDATION', e)
    if (newPassword === currentPassword) fail(422, 'VALIDATION', '현재 비밀번호와 다른 비밀번호를 입력하세요.')
    user.passwordHash = await sha256(newPassword)
    save()
  },

  async deleteAccount(password) {
    await delay()
    const user = currentUser()
    if (user.passwordHash !== (await sha256(password))) fail(401, 'INVALID_CREDENTIALS', '비밀번호가 올바르지 않습니다.')
    for (const p of db.projects.filter((x) => x.userId === user.id)) {
      const ids = new Set(db.analyses.filter((a) => a.projectId === p.id).map((a) => a.id))
      db.issues = db.issues.filter((i) => !ids.has(i.analysisId))
      db.tests = (db.tests ?? []).filter((t) => !ids.has(t.analysisId))
      db.analyses = db.analyses.filter((a) => a.projectId !== p.id)
      delete db.files[p.id]
    }
    db.projects = db.projects.filter((p) => p.userId !== user.id)
    db.users = db.users.filter((u) => u.id !== user.id)
    mockSession.set(null)
    save()
  },

  async meta(): Promise<Meta> {
    await delay()
    return { aiAvailable: true, model: MODEL, semgrep: SEMGREP.semgrep, ruleset: SEMGREP.ruleset, consentVersion: 'mock' }
  },

  async me() {
    await delay()
    const { passwordHash: _p, ...pub } = currentUser()
    return pub
  },

  async listProjects() {
    await delay()
    const user = currentUser()
    return db.projects
      .filter((p) => p.userId === user.id)
      .sort((a, b) => b.updatedAt.localeCompare(a.updatedAt))
      .map(toProject)
  },

  async getProject(projectId) {
    await delay()
    return toProject(ownProject(projectId))
  },

  async createProject(req) {
    await delay()
    const user = currentUser()
    const err = validateProjectName(req.name)
    if (err) fail(422, 'VALIDATION', err)
    const name = req.name.trim()
    if (db.projects.some((p) => p.userId === user.id && p.name === name)) fail(409, 'NAME_TAKEN', '같은 이름의 프로젝트가 있습니다.')
    const description = (req.description ?? '').trim().slice(0, 300)
    const p: StoredProject = { id: id('p'), userId: user.id, name, description, language: 'python', source: null, createdAt: now(), updatedAt: now() }
    db.projects.push(p)
    db.files[p.id] = []
    save()
    return toProject(p)
  },

  async updateProject(projectId, req) {
    await delay()
    const p = ownProject(projectId)
    const err = validateProjectName(req.name)
    if (err) fail(422, 'VALIDATION', err)
    p.name = req.name.trim()
    p.description = (req.description ?? '').trim().slice(0, 300)
    p.updatedAt = now()
    save()
    return toProject(p)
  },

  async deleteProject(projectId) {
    await delay()
    ownProject(projectId)
    const ids = new Set(db.analyses.filter((a) => a.projectId === projectId).map((a) => a.id))
    db.issues = db.issues.filter((i) => !ids.has(i.analysisId))
    db.tests = (db.tests ?? []).filter((t) => !ids.has(t.analysisId))
    db.analyses = db.analyses.filter((a) => a.projectId !== projectId)
    delete db.files[projectId]
    db.projects = db.projects.filter((p) => p.id !== projectId)
    save()
  },

  async uploadZip(projectId, file) {
    await delay()
    const p = ownProject(projectId)
    const map = await readZip(file)
    db.files[p.id] = makeFiles(map)
    p.source = { type: 'zip', fileName: file.name }
    p.updatedAt = now()
    save()
    return toProject(p)
  },

  async importGithub(projectId, url) {
    await delay()
    const p = ownProject(projectId)
    const parsed = parseGithubUrl(url)
    if (!parsed.ok) return fail(422, 'VALIDATION', parsed.error)
    // Mock: 실제로 clone하지 않고 샘플 저장소를 사용한다.
    db.files[p.id] = makeFiles(GITHUB_SAMPLE_FILES)
    p.source = { type: 'github', url: parsed.value.url, commit: checksum(parsed.value.url).slice(0, 7) }
    p.updatedAt = now()
    save()
    return toProject(p)
  },

  async listFiles(projectId) {
    await delay()
    ownProject(projectId)
    return (db.files[projectId] ?? []).map(stripContent)
  },

  async listAnalyses(projectId) {
    await delay()
    ownProject(projectId)
    const list = db.analyses.filter((a) => a.projectId === projectId)
    list.forEach(advance)
    return list.map(publicAnalysis).reverse()
  },

  async createAnalysis(projectId, options) {
    await delay()
    const p = ownProject(projectId)
    const files = db.files[projectId] ?? []
    if (files.length === 0) fail(409, 'NO_SOURCE', '먼저 소스코드를 업로드하세요.')
    if (db.analyses.some((a) => a.projectId === projectId && isRunning(a.status))) fail(409, 'ALREADY_RUNNING', '이미 진행 중인 분석이 있습니다.')
    p.updatedAt = now()
    return publicAnalysis(newAnalysis(projectId, files, { aiReview: !!options.aiReview, generateTests: !!options.generateTests && !!options.aiReview }))
  },

  async getAnalysis(analysisId) {
    await delay()
    const a = ownAnalysis(analysisId)
    advance(a)
    return publicAnalysis(a)
  },

  async cancelAnalysis(analysisId) {
    await delay()
    const a = ownAnalysis(analysisId)
    advance(a)
    if (!isRunning(a.status)) fail(409, 'NOT_RUNNING', '진행 중인 분석만 취소할 수 있습니다.')
    a.status = 'CANCELLED'
    a.completedAt = now()
    a.durationMs = Date.now() - new Date(a.createdAt).getTime()
    save()
    return publicAnalysis(a)
  },

  async listAnalysisFiles(analysisId) {
    await delay()
    return ownAnalysis(analysisId).files.map(stripContent)
  },

  async getAnalysisFileContent(analysisId, fileId): Promise<FileContent> {
    await delay()
    const f = ownAnalysis(analysisId).files.find((x) => x.id === fileId)
    if (!f) fail(404, 'NOT_FOUND', '파일을 찾을 수 없습니다.')
    return { fileId: f!.id, path: f!.path, content: f!.content }
  },

  async listIssues(analysisId) {
    await delay()
    const a = ownAnalysis(analysisId)
    advance(a)
    return clone(db.issues.filter((i) => i.analysisId === analysisId))
  },

  async listTests(analysisId) {
    await delay()
    const a = ownAnalysis(analysisId)
    advance(a)
    const cases = clone((db.tests ?? []).filter((t) => t.analysisId === analysisId))
    return {
      summary: {
        generated: cases.length,
        passed: cases.filter((c) => c.status === 'passed').length,
        failed: cases.filter((c) => c.status === 'failed').length,
        error: cases.filter((c) => c.status === 'error').length,
        notRun: cases.filter((c) => c.status === 'not_run').length,
        testsTotal: cases.reduce((s, c) => s + c.testsTotal, 0),
        testsPassed: cases.reduce((s, c) => s + c.testsPassed, 0),
        coverage: a.testCoverage ?? null,
      },
      cases,
    }
  },

  async updateIssueTriage(issueId, triage) {
    await delay()
    const issue = db.issues.find((i) => i.id === issueId)
    if (!issue) return fail(404, 'NOT_FOUND', '이슈를 찾을 수 없습니다.')
    const an = ownAnalysis(issue.analysisId)
    if (triage !== 'open' && triage !== 'false_positive') fail(422, 'VALIDATION', '잘못된 상태입니다.')
    issue.triage = triage
    issue.triageBy = triage === 'false_positive' ? 'user' : null
    db.suppressions = (db.suppressions ?? []).filter((s) => !(s.projectId === an.projectId && s.kind === 'issue' && s.key === issue.fingerprint))
    if (triage === 'false_positive')
      db.suppressions.push({ id: id('s'), projectId: an.projectId, kind: 'issue', key: issue.fingerprint, ruleId: issue.ruleId, path: issue.path, title: issue.title, createdAt: now() })
    recount(an)
    save()
    return clone(issue)
  },

  async suppressRule(issueId) {
    await delay()
    const issue = db.issues.find((i) => i.id === issueId)
    if (!issue) return fail(404, 'NOT_FOUND', '이슈를 찾을 수 없습니다.')
    const an = ownAnalysis(issue.analysisId)
    db.suppressions = db.suppressions ?? []
    if (!db.suppressions.some((s) => s.projectId === an.projectId && s.kind === 'rule' && s.key === issue.ruleId))
      db.suppressions.push({ id: id('s'), projectId: an.projectId, kind: 'rule', key: issue.ruleId, ruleId: issue.ruleId, path: null, title: issue.title, createdAt: now() })
    const changed = db.issues.filter((i) => i.analysisId === an.id && i.ruleId === issue.ruleId)
    for (const i of changed) if (i.triage === 'open') Object.assign(i, { triage: 'false_positive', triageBy: 'rule' })
    recount(an)
    save()
    return clone(changed)
  },

  async listSuppressions(projectId) {
    await delay()
    ownProject(projectId)
    return clone((db.suppressions ?? []).filter((s) => s.projectId === projectId).map(({ projectId: _p, key: _k, ...rest }) => rest)).reverse()
  },

  async deleteSuppression(projectId, sid) {
    await delay()
    ownProject(projectId)
    const s = (db.suppressions ?? []).find((x) => x.id === sid && x.projectId === projectId)
    if (!s) return fail(404, 'NOT_FOUND', '오탐 기억을 찾을 수 없습니다.')
    const jobs = db.analyses.filter((x) => x.projectId === projectId)
    for (const i of db.issues) {
      if (!jobs.some((j) => j.id === i.analysisId) || i.triage !== 'false_positive') continue
      if ((s.kind === 'issue' && i.fingerprint === s.key && (i.triageBy === 'memory' || i.triageBy === 'user')) || (s.kind === 'rule' && i.ruleId === s.key && i.triageBy === 'rule'))
        Object.assign(i, { triage: 'open', triageBy: null })
    }
    jobs.forEach(recount)
    db.suppressions = (db.suppressions ?? []).filter((x) => x !== s)
    save()
  },

  async applySuggestion(issueId) {
    await delay()
    const issue = db.issues.find((i) => i.id === issueId)
    if (!issue) return fail(404, 'NOT_FOUND', '이슈를 찾을 수 없습니다.')
    const parent = ownAnalysis(issue.analysisId)
    const patch = issue.aiReview?.patch
    if (!patch) return fail(409, 'NO_PATCH', '적용할 수정안이 없습니다.')
    if (db.analyses.some((a) => a.projectId === parent.projectId && isRunning(a.status))) fail(409, 'ALREADY_RUNNING', '이미 진행 중인 분석이 있습니다.')
    // 원본 프로젝트 파일은 건드리지 않고, 부모 분석 스냅샷을 복사한 임시 작업 공간에만 적용한다.
    const files = clone(parent.files)
    const target = files.find((f) => f.id === issue.fileId)
    if (!target) return fail(404, 'NOT_FOUND', '파일을 찾을 수 없습니다.')
    try {
      target.content = applyPatch(target.content, patch)
    } catch (e) {
      return fail(409, 'PATCH_CONFLICT', (e as Error).message)
    }
    target.checksum = checksum(target.content)
    target.lineCount = target.content.split('\n').length
    target.size = new TextEncoder().encode(target.content).length
    return publicAnalysis(newAnalysis(parent.projectId, files, parent.options, { parentAnalysisId: parent.id, appliedIssueId: issue.id }))
  },

  async compareWithParent(analysisId) {
    await delay()
    const a = ownAnalysis(analysisId)
    advance(a)
    if (!a.parentAnalysisId || a.status !== 'COMPLETED') return null
    const base = db.issues.filter((i) => i.analysisId === a.parentAnalysisId)
    const cur = db.issues.filter((i) => i.analysisId === a.id)
    const baseFp = new Set(base.map((i) => i.fingerprint))
    const curFp = new Set(cur.map((i) => i.fingerprint))
    return clone({
      baseAnalysisId: a.parentAnalysisId,
      resolved: base.filter((i) => !curFp.has(i.fingerprint)),
      introduced: cur.filter((i) => !baseFp.has(i.fingerprint)),
      unchanged: cur.filter((i) => baseFp.has(i.fingerprint)).length,
    })
  },
}
