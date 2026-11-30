# API 명세 (프론트엔드 ↔ FastAPI)

프론트엔드가 사용하는 REST API 계약이다. 타입 정의의 원본은 `frontend/src/api/types.ts`이며,
브라우저 내 Mock(`frontend/src/api/mock/mockApi.ts`)이 이 명세대로 동작한다. 백엔드는 이 계약을 그대로 구현한다.

## 공통

- 기본 경로: `/api`
- 인증: `Authorization: Bearer <accessToken>` (가입·로그인 제외 전부 필요)
- 요청·응답 본문: JSON (업로드만 `multipart/form-data`)
- 시간: ISO 8601 UTC 문자열
- 오류 응답 형식:

```json
{ "code": "NOT_FOUND", "message": "프로젝트를 찾을 수 없습니다." }
```

| 상태 | 사용 |
|---|---|
| 400 | 잘못된 파일 (`INVALID_FILE`, `INVALID_ZIP`) |
| 401 | 인증 필요·실패 (`UNAUTHORIZED`, `INVALID_CREDENTIALS`) |
| 404 | 없음 **또는 다른 사용자의 리소스** (존재 여부를 노출하지 않음) |
| 409 | 상태 충돌 (`EMAIL_TAKEN`, `NAME_TAKEN`, `NO_SOURCE`, `ALREADY_RUNNING`, `NOT_RUNNING`, `NO_PATCH`, `PATCH_CONFLICT`) |
| 422 | 입력 검증 실패 (`VALIDATION`) |

## 인증

| Method | Path | 요청 | 응답 |
|---|---|---|---|
| POST | `/auth/register` | `{ email, password }` | `AuthResponse` |
| POST | `/auth/login` | `{ email, password }` | `AuthResponse` |
| GET | `/auth/me` | — | `User` |

- 비밀번호: 8~128자, 영문·숫자 포함. 서버는 bcrypt/argon2로 해시 저장.
- 로그인 실패 메시지는 계정 존재 여부와 무관하게 동일.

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
- 절대 경로·`..`·역슬래시·드라이브 경로가 하나라도 있으면 **전체 거부** (Zip Slip)
- 실행 파일(.exe .dll .so .jar .pyc 등) 포함 시 거부
- `.py`만 저장, 숨김 폴더·`__pycache__`는 건너뜀, 최상위 공통 폴더 하나는 벗김
- GitHub: `https://github.com/{owner}/{repo}` 형식의 공개 저장소만. 기본 브랜치 `--depth 1` clone 후 ZIP과 같은 검증

## 분석

| Method | Path | 요청 | 응답 |
|---|---|---|---|
| GET | `/projects/{projectId}/analyses` | — | `Analysis[]` (최신순) |
| POST | `/projects/{projectId}/analyses` | `{ aiReview: boolean }` | `Analysis` (`PENDING`) |
| GET | `/analyses/{analysisId}` | — | `Analysis` |
| POST | `/analyses/{analysisId}/cancel` | — | `Analysis` (`CANCELLED`) |
| GET | `/analyses/{analysisId}/files` | — | `SourceFile[]` (분석 시점 스냅샷) |
| GET | `/analyses/{analysisId}/files/{fileId}/content` | — | `FileContent` |
| GET | `/analyses/{analysisId}/issues` | — | `Issue[]` |
| GET | `/analyses/{analysisId}/comparison` | — | `AnalysisComparison \| null` |

- 프로젝트당 진행 중인 분석은 하나만 허용 (`409 ALREADY_RUNNING`).
- 상태: `PENDING → PREPROCESSING → STATIC_ANALYSIS → AI_ANALYSIS(aiReview일 때) → COMPLETED | FAILED | CANCELLED`
- 프론트는 진행 중일 때 `GET /analyses/{id}`를 1초 간격으로 폴링한다.
- `comparison`은 제안 적용 재분석(`parentAnalysisId` 있음)이 완료된 경우에만 값이 있다. 이슈 비교는 `fingerprint` 기준.

## 이슈

| Method | Path | 요청 | 응답 |
|---|---|---|---|
| PATCH | `/issues/{issueId}` | `{ triage: "open" \| "false_positive" }` | `Issue` |
| POST | `/issues/{issueId}/apply-suggestion` | — | `Analysis` (새 분석, `PENDING`) |

`apply-suggestion`: 원본 프로젝트 파일은 변경하지 않는다. 해당 이슈가 속한 분석의 파일 스냅샷을 복사해 패치를 적용하고,
`parentAnalysisId`·`appliedIssueId`를 채운 새 분석을 시작한다. 패치의 `original`이 스냅샷과 다르면 `409 PATCH_CONFLICT`.

## 주요 타입

```ts
type Severity = 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW' | 'INFO'
type AnalysisStatus = 'PENDING' | 'PREPROCESSING' | 'STATIC_ANALYSIS' | 'AI_ANALYSIS' | 'COMPLETED' | 'FAILED' | 'CANCELLED'

interface AuthResponse { accessToken: string; user: User }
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
  ruleId: string; source: 'semgrep' | 'llm'; severity: Severity; cwe: string | null
  title: string; message: string; lineStart: number; lineEnd: number
  fingerprint: string            // 재분석 간 같은 이슈 식별
  triage: 'open' | 'false_positive'
  aiReview: {
    cause: string; impact: string; condition: string; recommendation: string
    confidence: 'low' | 'medium' | 'high'; modelName: string
    patch: { lineStart: number; lineEnd: number; original: string[]; replacement: string[] } | null
  } | null
}

interface AnalysisComparison { baseAnalysisId: string; resolved: Issue[]; introduced: Issue[]; unchanged: number }
```
