import type {
  Analysis,
  AnalysisComparison,
  AnalysisOptions,
  AuthResponse,
  CreateProjectRequest,
  FileContent,
  Issue,
  Project,
  SourceFile,
  Triage,
  User,
} from './types'

/** 화면은 이 인터페이스에만 의존한다. Mock / HTTP 구현을 교체할 수 있다. */
export interface ApiClient {
  register(email: string, password: string): Promise<AuthResponse>
  login(email: string, password: string): Promise<AuthResponse>
  me(): Promise<User>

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
  updateIssueTriage(issueId: string, triage: Triage): Promise<Issue>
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

const TOKEN_KEY = 'cg.token'

export const tokenStore = {
  get(): string | null {
    try {
      return localStorage.getItem(TOKEN_KEY)
    } catch {
      return null
    }
  },
  set(token: string | null) {
    try {
      if (token) localStorage.setItem(TOKEN_KEY, token)
      else localStorage.removeItem(TOKEN_KEY)
    } catch {
      /* 저장소 사용 불가: 메모리 세션으로만 동작 */
    }
  },
}
