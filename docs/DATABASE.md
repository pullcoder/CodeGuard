# 데이터베이스 설계

PostgreSQL 16. 스키마는 Alembic 마이그레이션(`backend/alembic/versions/`)으로 관리한다.

```mermaid
erDiagram
  users ||--o{ sessions : has
  users ||--o{ projects : owns
  users |o--o{ auth_events : "logs (탈퇴 시 연결 해제)"
  projects ||--o{ source_files : contains
  projects ||--o{ analysis_jobs : has
  analysis_jobs ||--o{ analysis_files : snapshots
  analysis_jobs |o--o{ analysis_jobs : "parent (재분석)"
  analysis_jobs ||--o{ analysis_results : finds
  analysis_jobs ||--o{ test_cases : generates
  analysis_files ||--o{ analysis_results : in
  analysis_files ||--o{ test_cases : targets
  analysis_results ||--o| ai_reviews : reviewed
  file_blobs ||--o{ source_files : content
  file_blobs ||--o{ analysis_files : content

  users {
    uuid id PK
    varchar email UK
    varchar password_hash "Argon2id"
    varchar consent_version "처리 안내 버전"
    timestamptz consent_at
    timestamptz age_confirmed_at "만 14세 이상 확인"
    timestamptz password_changed_at
    int failed_login_count
    timestamptz locked_until
  }
  sessions {
    uuid id PK
    varchar token_hash UK "SHA-256"
    uuid user_id FK
    timestamptz expires_at
  }
  auth_events {
    bigint id PK
    uuid user_id FK "nullable"
    varchar event
    varchar ip
    varchar user_agent
    timestamptz created_at
  }
  projects {
    uuid id PK
    uuid user_id FK
    varchar name "user 내 unique"
    varchar source_type
    varchar source_name
    varchar source_commit
  }
  file_blobs {
    varchar checksum PK "SHA-256"
    text content
    int size
  }
  source_files {
    uuid id PK
    uuid project_id FK
    varchar path
    varchar checksum FK
    int line_count
  }
  analysis_jobs {
    uuid id PK
    uuid project_id FK
    int number "project 내 unique"
    varchar status
    jsonb options
    varchar semgrep_version
    varchar ruleset_version
    varchar model_name
    float test_coverage
    jsonb ai_summary
    jsonb dep_scan
    uuid parent_id FK
    uuid applied_issue_id
  }
  analysis_files {
    uuid id PK
    uuid job_id FK
    varchar path
    varchar checksum FK
    int line_count
  }
  analysis_results {
    uuid id PK
    uuid job_id FK
    uuid file_id FK
    varchar rule_id
    varchar source "semgrep|llm"
    varchar severity
    varchar cwe
    int line_start
    int line_end
    varchar fingerprint
    varchar triage
  }
  ai_reviews {
    uuid id PK
    uuid result_id FK, UK
    text cause
    text impact
    text condition
    text recommendation
    varchar confidence
    varchar model_name
    jsonb patch
    bool false_positive_likely
  }
  test_cases {
    uuid id PK
    uuid job_id FK
    uuid file_id FK
    varchar function
    text code
    varchar status
    int tests_total
    int tests_passed
    float coverage
    text output
  }
```

## 설계 원칙

- **소유권:** 모든 프로젝트 데이터는 `projects.user_id`로 사용자에 연결되고, 조회는 항상 소유자 조건을 포함한다.
- **이력 보존:** 분석은 `analysis_files`로 시점의 파일 스냅샷을 가진다. 원본 업로드를 바꾸거나 제안을 적용해도 과거 분석은 그대로다.
- **중복 제거:** 파일 내용은 SHA-256 체크섬을 키로 `file_blobs`에 한 번만 저장한다. 참조가 없어진 blob은 프로젝트 삭제·탈퇴·정리 작업 때 지운다.
- **원본과 AI 제안 분리:** AI 수정안은 `ai_reviews.patch`에만 저장한다. 적용은 새 분석의 스냅샷에서만 일어난다.
- **재분석 비교:** `analysis_results.fingerprint`는 규칙 ID, 경로, 정규화한 코드 줄로 만든 해시다. 줄 번호가 바뀌어도 같은 이슈를 식별한다.
- **비밀값:** 비밀번호는 Argon2id 해시, 세션 토큰은 SHA-256 해시만 저장한다. `.env` 파일 값은 저장 전에 가린다. API 키는 DB에 저장하지 않는다(환경 변수).
- **삭제:** 사용자 → 프로젝트 → 분석 → 결과·리뷰·테스트는 `ON DELETE CASCADE`. 접속 기록은 `SET NULL`로 연결만 끊는다.

## 기획서 대비 변경

| 기획서 | 구현 | 이유 |
|---|---|---|
| `test_cases` + `test_results` | `test_cases` 하나 | 함수 1개 = 테스트 파일 1개 = 실행 결과 1개라 분리 이득이 없음 |
| `reports` 테이블 | 없음 | 보고서는 분석 결과로 즉시 생성(HTML 다운로드, 인쇄 PDF). 파일 보관이 필요 없음 |
| — | `sessions`, `auth_events`, `file_blobs`, `analysis_files` 추가 | 서버 세션, 접속 기록, 중복 제거, 분석 스냅샷 |
