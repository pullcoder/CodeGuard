// 프론트엔드와 백엔드(FastAPI)가 공유하는 API 계약.
// docs/API.md 와 동일하게 유지한다.

export type Severity = 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW' | 'INFO'
export const SEVERITIES: Severity[] = ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'INFO']

export type AnalysisStatus =
  | 'PENDING'
  | 'PREPROCESSING'
  | 'STATIC_ANALYSIS'
  | 'AI_ANALYSIS'
  | 'TEST_GENERATION'
  | 'TEST_EXECUTION'
  | 'COMPLETED'
  | 'FAILED'
  | 'CANCELLED'

export const RUNNING_STATUSES: AnalysisStatus[] = ['PENDING', 'PREPROCESSING', 'STATIC_ANALYSIS', 'AI_ANALYSIS', 'TEST_GENERATION', 'TEST_EXECUTION']
export const isRunning = (s: AnalysisStatus) => RUNNING_STATUSES.includes(s)

/** osv: 의존성 버전을 공개 취약점 DB(osv.dev)에 조회한 결과 */
export type IssueSource = 'semgrep' | 'llm' | 'osv'
export type Triage = 'open' | 'false_positive'

export interface User {
  id: string
  email: string
  createdAt: string
}

export interface AuthResponse {
  user: User
}

export interface Meta {
  aiAvailable: boolean
  model: string | null
  semgrep: string
  ruleset: string
  consentVersion: string
  /** 의존성 취약점(CVE) 조회 사용 여부 */
  cveLookup?: boolean
}

export type ProjectSource = { type: 'zip'; fileName: string } | { type: 'github'; url: string; commit: string }

export type SeverityCounts = Record<Severity, number>

export interface AnalysisSummary {
  id: string
  number: number
  status: AnalysisStatus
  createdAt: string
  severityCounts: SeverityCounts
  issueCount: number
}

export interface Project {
  id: string
  name: string
  description: string
  language: 'python'
  source: ProjectSource | null
  fileCount: number
  lineCount: number
  createdAt: string
  updatedAt: string
  latestAnalysis: AnalysisSummary | null
}

export interface CreateProjectRequest {
  name: string
  description?: string
}

export interface SourceFile {
  id: string
  path: string
  language: string
  /** 규칙·AI 분석 지원 언어인지 (아니면 수집·표시와 비밀값 검사만) */
  analyzed?: boolean
  checksum: string
  size: number
  lineCount: number
}

export interface FileContent {
  fileId: string
  path: string
  content: string
}

export interface AnalysisOptions {
  aiReview: boolean
  generateTests?: boolean
}

export interface Analysis {
  id: string
  projectId: string
  number: number
  status: AnalysisStatus
  options: AnalysisOptions
  createdAt: string
  startedAt: string | null
  completedAt: string | null
  durationMs: number | null
  severityCounts: SeverityCounts
  issueCount: number
  /** 오탐으로 분류되어 요약에서 제외된 이슈 수 */
  falsePositiveCount?: number
  sourceCounts: Record<IssueSource, number>
  fileCount: number
  toolVersions: { semgrep: string; ruleset: string; model: string | null }
  error: string | null
  /** 언어별 파일 수와 분석 지원 여부 */
  languages?: LanguageStat[]
  /** AI 저장소 요약 */
  aiSummary?: AiSummary | null
  /** 생성 테스트 실행 시 대상 파일 라인 커버리지(%) */
  testCoverage?: number | null
  /** 의존성 취약점 조회 결과. 서버에서 꺼져 있으면 null */
  depScan?: { status: 'ok' | 'failed'; packages: number; vulnerable: number } | null
  /** 제안 적용 후 재분석인 경우 원래 분석 */
  parentAnalysisId: string | null
  /** 재분석에 적용한 이슈 */
  appliedIssueId: string | null
}

export interface SuggestedPatch {
  lineStart: number
  lineEnd: number
  original: string[]
  replacement: string[]
}

export interface AiReview {
  cause: string
  impact: string
  condition: string
  recommendation: string
  confidence: 'low' | 'medium' | 'high'
  modelName: string
  patch: SuggestedPatch | null
  /** AI 가 정적 분석 결과를 오탐으로 판단 */
  falsePositiveLikely?: boolean
}

export interface Issue {
  id: string
  analysisId: string
  fileId: string
  path: string
  ruleId: string
  source: IssueSource
  severity: Severity
  cwe: string | null
  title: string
  message: string
  lineStart: number
  lineEnd: number
  fingerprint: string
  triage: Triage
  /** 오탐 처리 주체: 직접 표시 / 이전 표시 기억 / 숨긴 규칙 / AI 판단 */
  triageBy?: 'user' | 'memory' | 'rule' | 'ai' | null
  aiReview: AiReview | null
}

export interface AnalysisComparison {
  baseAnalysisId: string
  resolved: Issue[]
  introduced: Issue[]
  unchanged: number
}

export interface ApiErrorBody {
  code: string
  message: string
}

export type TestStatus = 'passed' | 'failed' | 'error' | 'not_run'

export interface TestCase {
  id: string
  analysisId: string
  fileId: string
  path: string
  function: string
  lineStart: number
  lineEnd: number
  framework: string
  code: string
  rationale: string
  modelName: string
  status: TestStatus
  testsTotal: number
  testsPassed: number
  testsFailed: number
  testsError: number
  durationMs: number
  coverage: number | null
  output: string
}

export interface TestSummary {
  generated: number
  passed: number
  failed: number
  error: number
  notRun: number
  testsTotal: number
  testsPassed: number
  coverage: number | null
}

export interface TestsResponse {
  summary: TestSummary
  cases: TestCase[]
}

export interface LanguageStat {
  language: string
  files: number
  analyzed: boolean
}

export interface AiSummary {
  summary: string
  architecture: string
  riskAreas: { path: string; reason: string }[]
  recommendations: string[]
}

export interface Suppression {
  id: string
  kind: 'issue' | 'rule'
  ruleId: string
  path: string | null
  title: string
  createdAt: string
}
