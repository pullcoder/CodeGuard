import type {
  Analysis,
  AnalysisComparison,
  AnalysisOptions,
  AuthResponse,
  CreateProjectRequest,
  FileContent,
  Issue,
  Meta,
  Project,
  SourceFile,
  Suppression,
  TestsResponse,
  Triage,
  User,
} from './types'

/** 화면은 이 인터페이스에만 의존한다. Mock / HTTP 구현을 교체할 수 있다. */
export interface ApiClient {
  /** 세션은 httpOnly 쿠키로 유지된다 (JS에서 토큰을 다루지 않음). */
  /** ageConfirmed: 만 14세 이상 확인 (개인정보 보호법 제22조의2) */
  register(email: string, password: string, ageConfirmed: boolean): Promise<AuthResponse>
  login(email: string, password: string): Promise<AuthResponse>
  logout(): Promise<void>
  /** 회원 탈퇴: 비밀번호 확인 후 계정과 모든 데이터를 삭제 */
  deleteAccount(password: string): Promise<void>
  /** 비밀번호 변경: 성공하면 다른 기기의 세션이 모두 끊긴다 */
  changePassword(currentPassword: string, newPassword: string): Promise<void>
  me(): Promise<User>
  meta(): Promise<Meta>

  listProjects(): Promise<Project[]>
  getProject(projectId: string): Promise<Project>
  createProject(req: CreateProjectRequest): Promise<Project>
  updateProject(projectId: string, req: CreateProjectRequest): Promise<Project>
  deleteProject(projectId: string): Promise<void>
  uploadZip(projectId: string, file: File): Promise<Project>
  importGithub(projectId: string, url: string): Promise<Project>
  listFiles(projectId: string): Promise<SourceFile[]>

  listAnalyses(projectId: string): Promise<Analysis[]>
  createAnalysis(projectId: string, options: AnalysisOptions): Promise<Analysis>
  getAnalysis(analysisId: string): Promise<Analysis>
  cancelAnalysis(analysisId: string): Promise<Analysis>
  listAnalysisFiles(analysisId: string): Promise<SourceFile[]>
  getAnalysisFileContent(analysisId: string, fileId: string): Promise<FileContent>
  listIssues(analysisId: string): Promise<Issue[]>
  listTests(analysisId: string): Promise<TestsResponse>
  /** 오탐 표시는 프로젝트에 기억되어 다음 분석에도 적용된다 */
  updateIssueTriage(issueId: string, triage: Triage): Promise<Issue>
  /** 이 프로젝트에서 규칙 전체를 숨긴다. 바뀐 이슈들을 돌려준다 */
  suppressRule(issueId: string): Promise<Issue[]>
  listSuppressions(projectId: string): Promise<Suppression[]>
  deleteSuppression(projectId: string, suppressionId: string): Promise<void>
  /** 원본은 두고 임시 작업 공간에 제안을 적용해 재분석한다. */
  applySuggestion(issueId: string): Promise<Analysis>
  compareWithParent(analysisId: string): Promise<AnalysisComparison | null>
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  constructor(status: number, code: string, message: string) {
    super(message)
    this.status = status
    this.code = code
  }
}
