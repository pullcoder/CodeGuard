# CodeGuard

정적 분석(Semgrep)과 LLM을 결합해 Python 코드의 오류·보안 취약점을 탐지하고, 원인과 개선안을 제시하는 웹 서비스.

## 구성

```text
codeguard/
├── frontend/          React + TypeScript + Tailwind (nginx 로 배포)
├── backend/           FastAPI API + 분석 워커
│   ├── app/           API, 인증, 업로드, 분석 파이프라인, LLM 연동
│   ├── rules/         Semgrep 규칙셋 (오프라인)
│   ├── alembic/       DB 마이그레이션
│   └── tests/         pytest (실제 PostgreSQL·Docker 사용)
├── docker-compose.yml db · api · worker · web
└── docs/
    ├── ARCHITECTURE.md  시스템 구조·처리 흐름
    ├── DATABASE.md      ERD·설계 원칙
    ├── API.md           API 명세
    ├── SECURITY.md      보안·개인정보 보호 대응
    ├── RESEARCH.md      연구·실험 설계와 실행 방법
    └── DECISIONS.md     설계 결정 기록
research/datasets/     실험용 라벨 데이터셋
samples/               분석 확인용 샘플 프로젝트
```

## 전체 실행 (Docker Compose)

Docker Desktop(또는 Docker Engine 26 이상)이 필요합니다.

```bash
cp .env.example .env
```

`.env`의 `POSTGRES_PASSWORD`를 바꾼 뒤:

```bash
docker compose up -d --build
```

http://localhost:8080 에 접속해 회원가입 후 사용합니다. 첫 분석 때 Semgrep 이미지(`semgrep/semgrep:1.97.0`)를 내려받느라 시간이 걸릴 수 있습니다.

### LLM 연결 (선택)

`.env`에서 설정하고 `docker compose up -d` 로 다시 띄웁니다. OpenAI 호환 API면 모두 사용할 수 있습니다.

| 사용 | 설정 |
|---|---|
| 로컬 Ollama (GPU 8GB) | `CG_LLM_PROVIDER=openai_compatible`, `CG_LLM_BASE_URL=http://host.docker.internal:11434/v1`, `CG_LLM_MODEL=qwen2.5-coder:7b`, `CG_LLM_MAX_REVIEWS=15`, `CG_LLM_MAX_SCAN_FILES=8` |
| OpenAI | `CG_LLM_PROVIDER=openai_compatible`, `CG_LLM_BASE_URL=https://api.openai.com/v1`, `CG_LLM_MODEL=<모델명>`, `CG_LLM_API_KEY=<키>` |

설정하지 않으면 정적 분석(Semgrep)만 수행하고 화면의 AI 옵션이 비활성화됩니다.

## 백엔드 개발

Python 3.12, [uv](https://docs.astral.sh/uv/), Docker 필요.

```bash
docker run -d --name cg-pg -e POSTGRES_USER=codeguard -e POSTGRES_PASSWORD=devpass -e POSTGRES_DB=codeguard -p 5432:5432 postgres:16-alpine
```

```bash
cd backend && uv sync && uv run alembic upgrade head
```

```bash
uv run uvicorn app.main:app --reload --port 8000
```

다른 터미널에서 워커를 띄웁니다.

```bash
cd backend && uv run python -m app.worker
```

테스트(실제 PostgreSQL과 Docker의 Semgrep 이미지를 사용):

```bash
cd backend && uv run pytest
```

## CI

`.github/workflows/ci.yml`: push·PR 마다 백엔드(ruff, 실제 PostgreSQL·Docker 샌드박스로 pytest), 프론트엔드(lint, 테스트, 빌드), docker compose 이미지 빌드를 실행합니다.

## 프론트엔드 개발

Node.js 20 이상 필요.

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173
```

로그인 화면의 **데모 계정으로 시작**을 누르면 샘플 프로젝트와 분석 결과가 준비됩니다.
기본값은 브라우저 내 Mock API이며, 데이터는 브라우저 localStorage에 저장됩니다.

| 명령 | 내용 |
|---|---|
| `npm run build` | 타입 검사 + 프로덕션 빌드 |
| `npm test` | 단위·통합 테스트 (Vitest) |
| `npm run lint` | oxlint |

개발 서버에서 실제 백엔드(위 uvicorn)에 연결하려면 `frontend/.env.local`에 다음을 넣습니다.

```bash
VITE_USE_MOCK=false
VITE_API_PROXY=http://localhost:8000
```

## 기능

- 로그인 / 회원가입(개인정보 수집·이용 동의) / 계정·회원 탈퇴 / 개인정보 처리방침
- 프로젝트: ZIP 업로드, 공개 GitHub URL(브랜치 지정 `…/tree/브랜치`). 모든 텍스트 파일 수집(바이너리·잠금·빌드 산출물 제외)
- 분석 언어: Python, JavaScript/TypeScript(JSX/TSX), Java, HTML, 설정·의존성 파일(requirements, package.json, pom.xml, Gradle, toml, yaml, ini, Dockerfile, .env). 그 밖의 언어는 비밀값 검사만 하고 "미분석"으로 표시
- 분석: 격리 컨테이너의 Semgrep(규칙 약 50개) → AI 저장소 요약(구조·위험 영역·우선 조치) → AI 리뷰(호출부 문맥, 원인·영향·조건·개선·수정안, 오탐 판단) → AI 추가 탐지
- AI 테스트 생성: 함수별 pytest(Python 함수·메서드)·Jest(JS/TS export 함수) 생성 → 격리 실행 → 통과/실패, 함수·파일 커버리지
- 결과 화면: 심각도 요약, 파일 트리/이슈 목록, 코드 뷰어, 제안 diff, 오탐 표시, 제안 적용 후 재분석과 전후 비교, 테스트 탭
- 보고서: HTML 다운로드, 인쇄로 PDF 저장
- 연구 실험: `python -m app.research.evaluate`(실험 1), `python -m app.research.testgen_eval`(실험 2) — `docs/RESEARCH.md`
- 라이트/다크 모드
