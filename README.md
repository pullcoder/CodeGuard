# CodeGuard

정적 분석(Semgrep)과 LLM을 결합해 Python 코드의 오류·보안 취약점을 탐지하고, 원인과 개선안을 제시하는 웹 서비스.

## 구성

```text
codeguard/
├── frontend/   React + TypeScript + Tailwind (완료, Mock API로 동작)
├── backend/    FastAPI (예정)
└── docs/
    ├── API.md         프론트·백엔드 API 계약
    └── DECISIONS.md   설계 결정 기록
```

## 프론트엔드 실행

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

실제 백엔드에 연결하려면 `frontend/.env.local`에 다음을 넣습니다.

```bash
VITE_USE_MOCK=false
VITE_API_PROXY=http://localhost:8000
```

## 화면

- 로그인 / 회원가입
- 프로젝트 목록 · 생성 (ZIP 업로드, 공개 GitHub URL)
- 프로젝트 상세 (분석 이력, 파일 목록, 분석 실행, 수정·삭제)
- 분석 결과 (진행 상태 → 심각도 요약, 파일 트리/이슈 목록, 코드 뷰어, 이슈 상세·AI 리뷰·제안 diff, 오탐 표시, 제안 적용 후 재분석과 전후 비교)
- 보고서 (HTML 다운로드, 인쇄로 PDF 저장)
- 라이트/다크 모드
