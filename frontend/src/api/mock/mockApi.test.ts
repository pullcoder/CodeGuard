import { beforeEach, describe, expect, it } from 'vitest'
import { zipSync, strToU8 } from 'fflate'
import { ApiError } from '../client'
import { mockApi as api, mockSession, mockTiming, resetMockDb } from './mockApi'

const zipFile = (entries: Record<string, string>, name = 'src.zip') =>
  new File([zipSync(Object.fromEntries(Object.entries(entries).map(([k, v]) => [k, strToU8(v)])))], name, { type: 'application/zip' })

const PW = 'Pass!word1'

async function signUp(email = 'a@test.dev') {
  return api.register(email, PW, true)
}

const fullStages = { ...mockTiming.stages }
async function waitDone(id: string) {
  for (let i = 0; i < 50; i++) {
    const a = await api.getAnalysis(id)
    if (!['PENDING', 'PREPROCESSING', 'STATIC_ANALYSIS', 'AI_ANALYSIS'].includes(a.status)) return a
    await new Promise((r) => setTimeout(r, 5))
  }
  throw new Error('analysis did not finish')
}

async function expectApiError(p: Promise<unknown>, status: number) {
  const e = await p.catch((x) => x)
  expect(e).toBeInstanceOf(ApiError)
  expect((e as ApiError).status).toBe(status)
}

beforeEach(() => {
  resetMockDb()
  mockSession.set(null)
  mockTiming.latency = 0
  for (const k of Object.keys(mockTiming.stages)) mockTiming.stages[k] = 1
})

describe('인증', () => {
  it('가입 후 로그인할 수 있고, 틀린 비밀번호는 거부된다', async () => {
    await signUp()
    expect((await api.login('A@test.dev', PW)).user.email).toBe('a@test.dev')
    await expectApiError(api.login('a@test.dev', 'Wrong!pass1'), 401)
    await expectApiError(api.login('nobody@test.dev', PW), 401)
  })
  it('중복 가입과 약한 비밀번호를 거부한다', async () => {
    await signUp()
    await expectApiError(api.register('a@test.dev', PW, true), 409)
    await expectApiError(api.register('b@test.dev', 'short', true), 422)
    await expectApiError(api.register('c@test.dev', PW, false), 422)
  })
  it('비밀번호 변경은 현재 비밀번호와 작성 규칙을 확인한다', async () => {
    await signUp()
    await expectApiError(api.changePassword('Wrong!pass1', 'Another#Pass9'), 401)
    await expectApiError(api.changePassword(PW, 'short'), 422)
    await expectApiError(api.changePassword(PW, PW), 422)
    await api.changePassword(PW, 'Another#Pass9')
    await api.logout()
    await expectApiError(api.login('a@test.dev', PW), 401)
    expect((await api.login('a@test.dev', 'Another#Pass9')).user.email).toBe('a@test.dev')
  })
  it('토큰 없이는 401', async () => {
    await expectApiError(api.listProjects(), 401)
  })
})

describe('프로젝트와 소유권', () => {
  it('가입하면 데모 프로젝트가 생긴다', async () => {
    await signUp()
    const list = await api.listProjects()
    expect(list).toHaveLength(1)
    expect(list[0].latestAnalysis?.status).toBe('COMPLETED')
  })
  it('다른 사용자의 프로젝트·분석·이슈에 접근할 수 없다 (404)', async () => {
    await signUp('owner@test.dev')
    const [p] = await api.listProjects()
    const [a] = await api.listAnalyses(p.id)
    const [issue] = await api.listIssues(a.id)
    await signUp('intruder@test.dev')
    await expectApiError(api.getProject(p.id), 404)
    await expectApiError(api.getAnalysis(a.id), 404)
    await expectApiError(api.listIssues(a.id), 404)
    await expectApiError(api.updateIssueTriage(issue.id, 'false_positive'), 404)
    await expectApiError(api.applySuggestion(issue.id), 404)
    await expectApiError(api.deleteProject(p.id), 404)
  })
  it('같은 이름의 프로젝트는 만들 수 없다', async () => {
    await signUp()
    await api.createProject({ name: 'x' })
    await expectApiError(api.createProject({ name: 'x' }), 409)
    await expectApiError(api.createProject({ name: '' }), 422)
  })
  it('삭제하면 분석 이력까지 지워진다', async () => {
    await signUp()
    const [p] = await api.listProjects()
    const [a] = await api.listAnalyses(p.id)
    await api.deleteProject(p.id)
    await expectApiError(api.getAnalysis(a.id), 404)
    expect(await api.listProjects()).toHaveLength(0)
  })
})

describe('업로드', () => {
  it('ZIP의 .py 파일만 저장하고 공통 최상위 폴더를 벗긴다', async () => {
    await signUp()
    const p = await api.createProject({ name: 'up' })
    const after = await api.uploadZip(p.id, zipFile({ 'proj-main/app.py': 'x = 1\n', 'proj-main/README.md': '# hi' }))
    expect(after.fileCount).toBe(1)
    expect((await api.listFiles(p.id)).map((f) => f.path)).toEqual(['app.py'])
  })
  it('경로 순회가 포함된 ZIP을 거부한다', async () => {
    await signUp()
    const p = await api.createProject({ name: 'evil' })
    await expectApiError(api.uploadZip(p.id, zipFile({ 'ok.py': '', '../../evil.py': 'x' })), 400)
  })
  it('ZIP이 아닌 파일, 손상된 ZIP을 거부한다', async () => {
    await signUp()
    const p = await api.createProject({ name: 'bad' })
    await expectApiError(api.uploadZip(p.id, new File(['x'], 'a.txt')), 400)
    await expectApiError(api.uploadZip(p.id, new File(['not a zip'], 'a.zip')), 400)
  })
  it('GitHub URL 형식을 검증한다', async () => {
    await signUp()
    const p = await api.createProject({ name: 'gh' })
    await expectApiError(api.importGithub(p.id, 'https://evil.com/a/b'), 422)
    const ok = await api.importGithub(p.id, 'https://github.com/team/blog')
    expect(ok.source).toMatchObject({ type: 'github', url: 'https://github.com/team/blog' })
  })
})

describe('분석 흐름', () => {
  it('단계를 거쳐 완료되고 이슈를 만든다', async () => {
    await signUp()
    const p = await api.createProject({ name: 'flow' })
    await api.uploadZip(p.id, zipFile({ 'a.py': 'import subprocess\nsubprocess.run(cmd, shell=True)\n' }))
    for (const k of Object.keys(mockTiming.stages)) mockTiming.stages[k] = fullStages[k]
    const a = await api.createAnalysis(p.id, { aiReview: true })
    expect(a.status).toBe('PENDING')
    await expectApiError(api.createAnalysis(p.id, { aiReview: true }), 409) // 중복 실행 방지
    for (const k of Object.keys(mockTiming.stages)) mockTiming.stages[k] = 1
    const done = await waitDone(a.id)
    expect(done.status).toBe('COMPLETED')
    expect(done.severityCounts.HIGH).toBe(1)
    expect((await api.listIssues(a.id))[0].aiReview?.patch).not.toBeNull()
  })

  it('진행 중인 분석을 취소할 수 있다', async () => {
    await signUp()
    const [p] = await api.listProjects()
    for (const k of Object.keys(mockTiming.stages)) mockTiming.stages[k] = 60_000
    const a = await api.createAnalysis(p.id, { aiReview: false })
    expect((await api.cancelAnalysis(a.id)).status).toBe('CANCELLED')
    await expectApiError(api.cancelAnalysis(a.id), 409)
  })

  it('소스가 없으면 분석을 시작할 수 없다', async () => {
    await signUp()
    const p = await api.createProject({ name: 'empty' })
    await expectApiError(api.createAnalysis(p.id, { aiReview: true }), 409)
  })

  it('제안 적용 재분석: 새 분석에서 해당 이슈만 해결되고 원본 파일은 그대로다', async () => {
    await signUp()
    const [p] = await api.listProjects()
    const [base] = await api.listAnalyses(p.id)
    const issues = await api.listIssues(base.id)
    const target = issues.find((i) => i.cwe === 'CWE-78')!
    const originalFiles = await api.listFiles(p.id)

    const re = await api.applySuggestion(target.id)
    expect(re.parentAnalysisId).toBe(base.id)
    const done = await waitDone(re.id)
    expect(done.issueCount).toBe(base.issueCount - 1)

    const cmp = (await api.compareWithParent(re.id))!
    expect(cmp.resolved.map((i) => i.id)).toEqual([target.id])
    expect(cmp.introduced).toEqual([])

    // 원본 프로젝트 파일은 변경되지 않는다
    expect(await api.listFiles(p.id)).toEqual(originalFiles)
    const file = (await api.listAnalysisFiles(re.id)).find((f) => f.id === target.fileId)!
    expect((await api.getAnalysisFileContent(re.id, file.id)).content).toContain('shlex.split(cmd)')
  })

  it('오탐 표시를 저장한다', async () => {
    await signUp()
    const [p] = await api.listProjects()
    const [a] = await api.listAnalyses(p.id)
    const [i] = await api.listIssues(a.id)
    await api.updateIssueTriage(i.id, 'false_positive')
    expect((await api.listIssues(a.id)).find((x) => x.id === i.id)?.triage).toBe('false_positive')
  })

  it('테스트 생성 옵션이면 테스트 결과를 만든다', async () => {
    await signUp()
    const [p] = await api.listProjects()
    const a = await api.createAnalysis(p.id, { aiReview: true, generateTests: true })
    const done = await waitDone(a.id)
    expect(done.status).toBe('COMPLETED')
    const t = await api.listTests(a.id)
    expect(t.summary.generated).toBeGreaterThan(0)
    expect(t.cases.some((c) => c.status === 'failed')).toBe(true)
  })

  it('분석 결과에 언어 통계와 AI 요약이 들어간다', async () => {
    await signUp()
    const [p] = await api.listProjects()
    const [a] = await api.listAnalyses(p.id)
    expect(a.languages?.[0]).toMatchObject({ language: 'python', analyzed: true })
    expect(a.aiSummary?.riskAreas.length).toBeGreaterThan(0)
  })

  it('오탐 표시는 기억되어 다음 분석에 적용되고, 해제하면 다시 열린다', async () => {
    await signUp()
    const [p] = await api.listProjects()
    const [a1] = await api.listAnalyses(p.id)
    const target = (await api.listIssues(a1.id)).find((i) => i.cwe === 'CWE-78')!
    await api.updateIssueTriage(target.id, 'false_positive')
    expect((await api.getAnalysis(a1.id)).falsePositiveCount).toBe(1)
    const a2 = await waitDone((await api.createAnalysis(p.id, { aiReview: false })).id)
    const again = (await api.listIssues(a2.id)).find((i) => i.fingerprint === target.fingerprint)!
    expect(again).toMatchObject({ triage: 'false_positive', triageBy: 'memory' })
    const [sup] = await api.listSuppressions(p.id)
    await api.deleteSuppression(p.id, sup.id)
    expect((await api.listIssues(a2.id)).find((i) => i.id === again.id)!.triage).toBe('open')
  })

  it('규칙 숨기기는 같은 규칙 이슈를 모두 오탐 처리한다', async () => {
    await signUp()
    const [p] = await api.listProjects()
    const [a] = await api.listAnalyses(p.id)
    const issue = (await api.listIssues(a.id))[0]
    const changed = await api.suppressRule(issue.id)
    expect(changed.every((i) => i.triage === 'false_positive')).toBe(true)
    expect((await api.listSuppressions(p.id))[0].kind).toBe('rule')
  })
})
