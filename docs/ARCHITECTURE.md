# 시스템 아키텍처

## 구성 요소

```mermaid
flowchart LR
  U[사용자 브라우저] -->|HTTPS 운영 시| W[web: nginx + React]
  W -->|/api| A[api: FastAPI]
  A --> D[(db: PostgreSQL)]
  K[worker: 분석 워커] --> D
  K -->|docker run, 분석마다 일회용| S1[Semgrep 샌드박스]
  K -->|docker run, 분석마다 일회용| S2[테스트 러너 샌드박스]
  K -->|OpenAI 호환 API| L[LLM: Ollama / OpenAI 등]
  A -->|git clone --depth 1| G[GitHub 공개 저장소]
```

| 컨테이너 | 역할 | 권한 |
|---|---|---|
| web | 정적 파일 제공, `/api` 프록시, CSP 등 보안 헤더 | 없음 |
| api | 인증, 프로젝트·업로드, 분석 작업 생성, 결과 조회 | DB 접근. Docker 소켓 없음 |
| worker | 작업 큐 처리: 전처리 → 정적 분석 → AI 분석 → 테스트 생성·실행 | DB, Docker 소켓, 작업 볼륨 |
| Semgrep 샌드박스 | 업로드 코드 정적 분석 | 네트워크 차단, 읽기 전용, nobody, 자원·시간 제한 |
| 테스트 러너 샌드박스 | AI 생성 테스트 실행 (업로드 코드가 실제로 실행되는 유일한 곳) | 위와 같음 + 테스트당 10초 |
| db | PostgreSQL 16 | 내부 네트워크만 |

## 분석 처리 흐름

```mermaid
sequenceDiagram
  participant B as 브라우저
  participant A as api
  participant DB as PostgreSQL
  participant W as worker
  participant S as 샌드박스
  participant L as LLM
  B->>A: POST /projects/{id}/analyses
  A->>DB: analysis_jobs (PENDING) + 파일 스냅샷
  A-->>B: 201 Analysis
  loop 1초마다
    B->>A: GET /analyses/{id}
  end
  W->>DB: FOR UPDATE SKIP LOCKED 로 작업 가져오기
  W->>W: PREPROCESSING: 스냅샷을 작업 디렉터리에 기록
  W->>S: STATIC_ANALYSIS: Semgrep (네트워크 차단)
  W->>L: AI_ANALYSIS: 이슈별 리뷰(호출부 문맥 포함), 추가 탐지 (마스킹 후)
  W->>L: TEST_GENERATION: 함수별 pytest·Jest 생성
  W->>S: TEST_EXECUTION: 테스트 러너 (junit, coverage)
  W->>DB: 결과 저장, COMPLETED (취소 여부 재확인 후)
  W->>W: 작업 디렉터리 삭제
```

- 단계마다 별도 트랜잭션으로 상태를 기록하고, 취소(`CANCELLED`)되었으면 즉시 중단한다.
- 워커가 비정상 종료해 멈춘 작업은 30분 뒤 `FAILED` 처리된다.
- LLM 호출이 실패하거나 응답 형식이 틀리면 해당 이슈의 AI 리뷰만 건너뛰고 분석은 완료한다.

## 백엔드 코드 구조

```text
backend/app/
├── main.py            FastAPI 앱, CSRF 미들웨어, /api/meta, /api/health
├── config.py          설정 (CG_ 환경 변수)
├── models.py          SQLAlchemy 모델
├── schemas.py         API 스키마 (camelCase)
├── security.py        비밀번호 규칙·Argon2id·세션 토큰
├── deps.py            인증, 소유권 확인
├── routers/           auth, projects, analyses(+issues, tests)
├── services/
│   ├── sources.py     ZIP·GitHub 수집, 경로 검증, 설정 파일 분류, .env 마스킹, blob 저장
│   ├── jobs.py        분석 생성, 제안 적용 재분석
│   └── views.py       모델 → 응답 변환
├── analysis/
│   ├── pipeline.py    단계별 실행
│   ├── semgrep.py     샌드박스 명령, Semgrep 결과 파싱
│   ├── context.py     구조 색인: 함수·import·호출부·진입점 (Python AST)
│   ├── context_clike.py  JS/TS·Java 경량 색인: 주석·문자열 제거 후 정규식+중괄호 매칭, Express·Next.js·Spring 진입점
│   ├── llm.py         프롬프트, 응답 검증, 패치 안전성 검사
│   ├── masking.py     비밀값·개인정보 마스킹
│   └── testgen.py     테스트 대상 선택, 생성, 실행, 커버리지 집계
├── research/          실험 1(evaluate), 실험 2(testgen_eval)
├── worker.py          작업 큐 루프, 멈춘 작업 복구, 주기적 정리
└── maintenance.py     보관 기간 정리
backend/rules/         Semgrep 규칙 (python.yml 14개, config.yml 5개)
backend/sandbox/testrunner/  테스트 러너 이미지
```

## 프론트엔드 구조

```text
frontend/src/
├── api/               타입, ApiClient 인터페이스, HTTP 구현, Mock 구현(브라우저 내 가짜 백엔드)
├── auth/              세션 상태 (서버 쿠키 기반)
├── components/        UI 기본 요소, 코드 뷰어·diff, 이슈 상세, 테스트 패널
├── pages/             로그인·가입, 프로젝트, 프로젝트 상세, 분석, 보고서, 계정, 처리방침
└── lib/               입력 검증, 포맷, 파일 트리, diff, 보고서 HTML
```

`VITE_USE_MOCK=false`이면 실제 API, 그 외에는 Mock으로 동작한다. 화면은 `ApiClient` 인터페이스에만 의존한다.
