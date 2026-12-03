# API 명세 (프론트엔드 ↔ FastAPI)

프론트엔드가 사용하는 REST API 계약이다. 타입 정의의 원본은 `frontend/src/api/types.ts`이며,
브라우저 내 Mock(`frontend/src/api/mock/mockApi.ts`)이 이 명세대로 동작한다. 백엔드는 이 계약을 그대로 구현한다.

## 공통

- 기본 경로: `/api`
- 인증: 세션 쿠키 `cg_session` (httpOnly, SameSite=Lax, Path=/api). 가입·로그인 응답이 설정한다.
- **CSRF**: GET/HEAD/OPTIONS 외 모든 요청에 `X-Requested-With: codeguard` 헤더 필수 (없으면 403 `CSRF`)
- API 문서(Swagger): `/api/docs`
- 요청·응답 본문: JSON (업로드만 `multipart/form-data`)
- 시간: ISO 8601 UTC 문자열
- 오류 응답 형식:

```json
{ "code": "NOT_FOUND", "message": "프로젝트를 찾을 수 없습니다." }
```

| 상태 | 사용 |
|---|---|
| 400 | 잘못된 파일·저장소 (`INVALID_FILE`, `INVALID_ZIP`, `NO_SOURCE`, `INVALID_REPO`, `CLONE_FAILED`) |
| 401 | 인증 필요·실패 (`UNAUTHORIZED`, `INVALID_CREDENTIALS`) |
| 403 | CSRF 헤더 누락 (`CSRF`) |
| 429 | 로그인 실패 반복으로 잠김 (`ACCOUNT_LOCKED`), IP 단위 요청 초과 (`RATE_LIMITED`, 비밀번호 변경 실패 반복 포함) |
| 404 | 없음 **또는 다른 사용자의 리소스** (존재 여부를 노출하지 않음) |
| 409 | 상태 충돌 (`EMAIL_TAKEN`, `NAME_TAKEN`, `NO_SOURCE`, `ALREADY_RUNNING`, `NOT_RUNNING`, `NO_PATCH`, `PATCH_CONFLICT`) |
| 422 | 입력 검증 실패 (`VALIDATION`, `AGE_REQUIRED`) |

## 인증

| Method | Path | 요청 | 응답 |
|---|---|---|---|
| POST | `/auth/register` | `{ email, password, ageConfirmed: true }` | 201 `AuthResponse` + 쿠키 |
| POST | `/auth/login` | `{ email, password }` | `AuthResponse` + 쿠키 |
| POST | `/auth/logout` | — | 204 (서버 세션 삭제) |
| POST | `/auth/password` | `{ currentPassword, newPassword }` | 204 + 새 쿠키 (다른 세션 모두 삭제) |
| DELETE | `/auth/me` | `{ password }` | 204 (회원 탈퇴: 모든 데이터 삭제) |
| GET | `/auth/me` | — | `User` |
| GET | `/meta` | — | `{ aiAvailable, model, semgrep, ruleset, consentVersion, cveLookup }` (인증 불필요) |

- 비밀번호: 영문 대·소문자·숫자·특수문자 중 3종류 이상 8자 이상 또는 2종류 이상 10자 이상, 이메일 아이디 포함 금지. Argon2id 해시 저장.
- 만 14세 이상 확인(`ageConfirmed`)이 없으면 422 `AGE_REQUIRED`. 회원 정보는 계약 이행 근거로 처리하므로 별도 수집·이용 동의는 받지 않고 가입 화면과 처리방침으로 알린다.
- 비밀번호 변경: 현재 비밀번호가 틀리면 401, 새 비밀번호가 규칙에 맞지 않거나 현재와 같으면 422. 성공하면 이 요청의 세션을 포함한 모든 세션을 지우고 새 세션 쿠키를 준다.
- 로그인 5회 실패 시 10분 잠금 (429). 실패 메시지는 계정 존재 여부와 무관하게 동일.
- 자세한 내용: `docs/SECURITY.md`

## 프로젝트

| Method | Path | 요청 | 응답 |
|---|---|---|---|
| GET | `/projects` | — | `Project[]` (최근 수정순) |
| POST | `/projects` | `{ name, description? }` | `Project` |
| GET | `/projects/{projectId}` | — | `Project` |
| PATCH | `/projects/{projectId}` | `{ name, description? }` | `Project` |
| DELETE | `/projects/{projectId}` | — | 204 (분석 이력 포함 삭제) |
| POST | `/projects/{projectId}/files` | form `file` (ZIP) | `Project` (소스 교체) |
| POST | `/projects/{projectId}/github` | `{ url }` | `Project` (소스 교체) |
| GET | `/projects/{projectId}/files` | — | `SourceFile[]` |

업로드 규칙 (서버에서 반드시 재검증):

- ZIP ≤ 50 MB, 엔트리 ≤ 2000개, 압축 해제 총량 ≤ 200 MB, 파일당 ≤ 1 MB
- 역슬래시 구분자(Windows 압축 도구)는 `/`로 바꾼 뒤 검사. 절대 경로·`..`·드라이브 경로가 하나라도 있으면 **전체 거부** (Zip Slip)
- 실행 파일(.exe .dll .so .jar .pyc 등) 포함 시 거부
- 저장 대상: UTF-8 텍스트 파일 전체 (코드 또는 HTML 파일이 최소 1개 필요). 숨김 폴더, `node_modules`·`dist`·`build`·`target`·`vendor`, 미디어·압축·잠금·최소화 파일은 건너뜀
- `.env` 계열은 값을 `***MASKED***`로 바꿔 저장
- 최상위 공통 폴더 하나는 벗김 (그 폴더가 Python 패키지면 유지)
- `SourceFile.language`: `python | javascript | typescript | java | html | css | requirements | npm | maven | gradle | toml | yaml | ini | dockerfile | env | markdown | json | xml | text …`, `analyzed`: 정적 분석 대상 여부
- GitHub: `https://github.com/{owner}/{repo}` 또는 `…/tree/{branch}` 형식의 공개 저장소만. 해당 브랜치(없으면 기본 브랜치) `--depth 1` clone 후 ZIP과 같은 검증

## 분석

| Method | Path | 요청 | 응답 |
|---|---|---|---|
| GET | `/projects/{projectId}/analyses` | — | `Analysis[]` (최신순) |
| POST | `/projects/{projectId}/analyses` | `{ aiReview: boolean, generateTests?: boolean }` | `Analysis` (`PENDING`) |
| GET | `/analyses/{analysisId}` | — | `Analysis` |
| POST | `/analyses/{analysisId}/cancel` | — | `Analysis` (`CANCELLED`) |
| GET | `/analyses/{analysisId}/files` | — | `SourceFile[]` (분석 시점 스냅샷) |
| GET | `/analyses/{analysisId}/files/{fileId}/content` | — | `FileContent` |
| GET | `/analyses/{analysisId}/issues` | — | `Issue[]` |
| GET | `/analyses/{analysisId}/comparison` | — | `AnalysisComparison \| null` |
| GET | `/analyses/{analysisId}/tests` | — | `{ summary: TestSummary, cases: TestCase[] }` |

- 프로젝트당 진행 중인 분석은 하나만 허용 (`409 ALREADY_RUNNING`).
- 서버에 LLM이 설정되지 않았으면 `aiReview`는 무시되고 `AI_ANALYSIS` 단계를 건너뛴다 (`toolVersions.model = null`).
- 분석 완료 전에는 `issues`가 빈 배열이다.
- 상태: `PENDING → PREPROCESSING → STATIC_ANALYSIS → AI_ANALYSIS(aiReview) → TEST_GENERATION → TEST_EXECUTION(generateTests) → COMPLETED | FAILED | CANCELLED`
- `generateTests`: LLM 이 함수별 테스트(Python 최상위 함수·공개 메서드는 pytest, JS/TS 의 export 함수는 Jest)를 만들고 테스트 러너 샌드박스(네트워크 차단)에서 실행. `Analysis.testCoverage`는 대상 파일 라인 커버리지(%)
- 프론트는 진행 중일 때 `GET /analyses/{id}`를 1초 간격으로 폴링한다.
- `CG_CVE_LOOKUP=true`면 정적 분석 단계에서 `requirements*.txt`·`pyproject.toml`·`package.json`·`pom.xml`·`build.gradle(.kts)`의 버전을 osv.dev 에 조회해 `source: 'osv'` 이슈를 만든다 (패키지당 1건, AI 리뷰 없음). `Analysis.depScan = { status: 'ok'|'failed', packages, vulnerable }`, 꺼져 있으면 `null`. 조회 실패해도 분석은 완료된다
- `comparison`은 제안 적용 재분석(`parentAnalysisId` 있음)이 완료된 경우에만 값이 있다. 이슈 비교는 `fingerprint` 기준.

## 이슈

| Method | Path | 요청 | 응답 |
|---|---|---|---|
| PATCH | `/issues/{issueId}` | `{ triage: "open" \| "false_positive" }` | `Issue` (오탐 표시는 프로젝트에 기억됨) |
| POST | `/issues/{issueId}/suppress-rule` | — | `Issue[]` (이 프로젝트에서 규칙 숨김, 바뀐 이슈들) |
| GET | `/projects/{projectId}/suppressions` | — | `Suppression[]` |
| DELETE | `/projects/{projectId}/suppressions/{id}` | — | 204 (기억 해제, 그 기억으로 처리된 이슈를 다시 엶) |
| POST | `/issues/{issueId}/apply-suggestion` | — | `Analysis` (새 분석, `PENDING`) |

`apply-suggestion`: 원본 프로젝트 파일은 변경하지 않는다. 해당 이슈가 속한 분석의 파일 스냅샷을 복사해 패치를 적용하고,
`parentAnalysisId`·`appliedIssueId`를 채운 새 분석을 시작한다. 패치의 `original`이 스냅샷과 다르면 `409 PATCH_CONFLICT`.

## 주요 타입

```ts
type Severity = 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW' | 'INFO'
type AnalysisStatus = 'PENDING' | 'PREPROCESSING' | 'STATIC_ANALYSIS' | 'AI_ANALYSIS' | 'COMPLETED' | 'FAILED' | 'CANCELLED'

interface AuthResponse { user: User }
interface User { id: string; email: string; createdAt: string }

interface Project {
  id: string; name: string; description: string; language: 'python'
  source: { type: 'zip'; fileName: string } | { type: 'github'; url: string; commit: string } | null
  fileCount: number; lineCount: number; createdAt: string; updatedAt: string
  latestAnalysis: { id; number; status; createdAt; severityCounts; issueCount } | null
}

interface SourceFile { id: string; path: string; language: string; checksum: string; size: number; lineCount: number }
interface FileContent { fileId: string; path: string; content: string }

interface Analysis {
  id: string; projectId: string; number: number; status: AnalysisStatus
  options: { aiReview: boolean }
  createdAt: string; startedAt: string | null; completedAt: string | null; durationMs: number | null
  severityCounts: Record<Severity, number>; issueCount: number
  sourceCounts: { semgrep: number; llm: number }; fileCount: number
  toolVersions: { semgrep: string; ruleset: string; model: string | null }
  error: string | null; parentAnalysisId: string | null; appliedIssueId: string | null
}

interface Issue {
  id: string; analysisId: string; fileId: string; path: string
  ruleId: string; source: 'semgrep' | 'llm' | 'osv'; severity: Severity; cwe: string | null
  title: string; message: string; lineStart: number; lineEnd: number
  fingerprint: string            // 재분석 간 같은 이슈 식별
  triage: 'open' | 'false_positive'
  triageBy: 'user' | 'memory' | 'rule' | 'ai' | null  // 직접 표시 / 이전 표시 기억 / 숨긴 규칙 / AI 판단
  aiReview: {
    cause: string; impact: string; condition: string; recommendation: string
    confidence: 'low' | 'medium' | 'high'; modelName: string
    falsePositiveLikely: boolean   // AI 가 오탐으로 판단
    patch: { lineStart: number; lineEnd: number; original: string[]; replacement: string[] } | null
  } | null
}

interface TestCase {
  id: string; analysisId: string; fileId: string; path: string
  function: string; lineStart: number; lineEnd: number; framework: 'pytest' | 'jest'
  code: string; rationale: string; modelName: string
  status: 'passed' | 'failed' | 'error' | 'not_run'
  testsTotal: number; testsPassed: number; testsFailed: number; testsError: number
  durationMs: number; coverage: number | null; output: string
}
interface TestSummary { generated; passed; failed; error; notRun; testsTotal; testsPassed: number; coverage: number | null }

interface AnalysisComparison { baseAnalysisId: string; resolved: Issue[]; introduced: Issue[]; unchanged: number }
```
