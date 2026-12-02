# 연구 및 실험 설계

연구 제목: **정적 코드 분석과 대규모 언어 모델(LLM)을 결합한 소프트웨어 오류 탐지 및 자동 테스트 생성 시스템의 성능 평가**

## 가설

| | 가설 | 측정 도구 |
|---|---|---|
| H1 | 정적 분석과 LLM을 결합하면 정적 분석 단독보다 논리적·문맥적 오류를 더 잘 식별한다 | 실험 1 (`app.research.evaluate`) |
| H2 | AI가 생성한 테스트는 테스트 작성 시간을 줄인다 | 실험 2 (`app.research.testgen_eval`) + 시간 기록 |
| H3 | 생성 테스트를 실제 실행하고 커버리지·변이 점수를 측정하면 유효성을 더 객관적으로 평가할 수 있다 | 실험 2 |

개선 효과가 나타나지 않는 결과도 그대로 기록한다.

## 데이터셋

### codeguard-mini (자체 제작)

`research/datasets/codeguard-mini/` — Python 17개 라벨(보안 10, 논리 7)과 안전한 유사 코드(negative) 6개.

- 라벨 형식: `labels.json`의 `{path, line, cwe, kind, note}`. 줄 허용 오차 ±2
- negative: 정적 규칙에는 걸리지만 실제로는 안전한 코드(고정 명령 `shell=True`, 파일 지문용 MD5, 상수 `eval` 등). 오탐 측정용
- 소규모 통제 데이터라 통계적 일반화에는 한계가 있다. 본 실험 전에 데이터셋을 확장해야 한다

### codeguard-mini-web (자체 제작, JavaScript·Java)

`research/datasets/codeguard-mini-web/` — Express 스타일 JavaScript 와 Spring 스타일 Java. 라벨 19개(보안 13, 논리 6) + negative 6개.
웹 요청 진입점(라우트·@RequestParam)에서 들어온 값이 다른 파일의 함수로 전달되는 경우를 포함해, 호출 관계 문맥의 효과를 볼 수 있게 했다.

### codeguard-holdout (자체 제작, 평가 전용)

`research/datasets/codeguard-holdout/` — 도서관 서비스 형태의 Python(FastAPI)·JavaScript(Express·브라우저)·Java(Spring)·HTML. 라벨 29개(보안 19, 논리 10) + negative 14개.

- 2026-12-01 오탐 조정 **이후** 작성했고, 프롬프트·규칙 조정에 쓰지 않는다. 조정 후 성능은 이 데이터셋으로 보고한다
- 조정에서 다룬 유형(상수 문자열 innerHTML, 상수 제수 나눗셈, 캐시·ETag·파일 지문용 MD5)을 negative 로, 같은 형태의 실제 결함(외부 입력 innerHTML, 변수 제수)을 라벨로 넣어 조정이 과하게 걸러내는지도 본다
- 이 데이터셋 결과를 보고 규칙·프롬프트를 고치면 다시 held-out 이 아니게 된다. 고친 뒤에는 새 데이터셋을 만들어야 한다
- 한계: 작성자가 조정 내용을 알고 만들었으므로 완전히 독립적이지 않다. 외부 데이터셋(BugsInPy 등)으로 보완이 필요하다

### 확장 후보

| 데이터셋 | 내용 | 비고 |
|---|---|---|
| BugsInPy | 실제 Python 프로젝트의 재현 가능한 버그 | 버그 수정 커밋의 변경 줄을 라벨로 변환 |
| CVEfixes / PyPI 취약점 수정 커밋 | 실제 취약점과 수정 | 라이선스·재현성 확인 후 사용 |
| 자체 제작 추가분 | 경계값·예외 처리·인가 누락 등 | 학습(프롬프트 조정)용과 평가용을 분리 |

각 데이터셋의 버전, 라이선스, 전처리 방법, 샘플 수를 결과와 함께 기록한다. **프롬프트를 조정할 때 본 평가 데이터를 보지 않는다.**

## 실험 1: 오류 탐지 성능 비교

| 실험군 | 방식 |
|---|---|
| A | Semgrep 정적 분석만 (CodeGuard 규칙셋) |
| B | LLM만: 파일마다 "보안 취약점과 결함을 모두 찾아라" |
| C | Semgrep + LLM: 정적 분석 결과를 호출부 문맥과 함께 LLM이 검토해 오탐으로 판단하면 제외하고, LLM이 추가 결함을 탐지 (CodeGuard 방식) |

- 지표: Precision = TP/(TP+FP), Recall = TP/(TP+FN), F1, negative 오탐 수, 소요 시간
- 매칭: 같은 파일에서 줄이 라벨 ±2 안이면 일치. 탐지 하나는 라벨 하나에만 대응(같은 CWE 우선, 가까운 줄 우선)
- 재현성: Semgrep 버전, 규칙셋 해시, LLM 모델명을 결과에 기록. LLM은 `temperature=0`이지만 결과가 달라질 수 있어 `--repeat`로 반복 측정

```bash
docker compose run --rm -v ./research:/research worker python -m app.research.evaluate /research/datasets/codeguard-mini --out /research/results --repeat 3
docker compose run --rm -v ./research:/research worker python -m app.research.evaluate /research/datasets/codeguard-mini-web --out /research/results --repeat 3
```

### 기준선 (Semgrep 단독, codeguard-mini)

| 방식 | TP | FP | FN | Precision | Recall | F1 | negative 오탐 |
|---|---|---|---|---|---|---|---|
| A. Semgrep | 8 | 2 | 9 | 0.800 | 0.471 | 0.593 | 2 |

정적 규칙은 논리 오류 7개를 하나도 찾지 못했고, 안전한 코드 2곳(고정 명령 `shell=True`, 파일 지문 MD5)을 오탐했다.

| 데이터셋 | 방식 | TP | FP | FN | Precision | Recall | F1 | negative 오탐 |
|---|---|---|---|---|---|---|---|---|
| codeguard-mini-web | A. Semgrep | 12 | 1 | 7 | 0.923 | 0.632 | 0.750 | 1 |

웹 데이터셋에서도 논리 오류(0으로 나누기, off-by-one, null 접근, 경계값)와 인가 누락, 문자열로 HTML 을 만드는 서버 측 XSS 는 정적 규칙으로 찾지 못했고, ETag 용 MD5 를 오탐했다.

### 1차 측정 (codeguard-mini-web, qwen2.5-coder:7b, 2026-12-01, 1회)

원자료: `research/results/exp1-codeguard-mini-web-20261201-084412-1.{md,json}`

| 방식 | TP | FP | FN | Precision | Recall | F1 | negative 오탐 | 시간(s) |
|---|---|---|---|---|---|---|---|---|
| A. Semgrep | 12 | 1 | 7 | 0.923 | 0.632 | 0.750 | 1 | 2.3 |
| B. LLM | 15 | 6 | 4 | 0.714 | 0.789 | 0.750 | 3 | 39.0 |
| C. Semgrep + LLM | 16 | 6 | 3 | 0.727 | 0.842 | **0.780** | 1 | 132.6 |

관찰
- **재현율:** C 가 가장 높다(0.632 → 0.842). 정적 규칙이 놓친 논리 결함 4개(0으로 나누기 2, off-by-one, null 접근)를 LLM 추가 탐지가 찾았다 — H1 을 지지하는 방향.
- **정밀도:** LLM 이 들어가면 떨어진다(0.923 → 0.727). C 의 FP 6건 중 2건은 정적 분석의 오탐(ETag 용 MD5, 고정 문자열 명령)을 LLM 리뷰가 걸러내지 못한 것이고, 2건은 서버 측 XSS 를 싱크(라벨 위치 `view.js:2`)가 아닌 호출 위치(`server.js:11~12`)에서 보고한 것이다.
- **B 만 찾은 것:** 경계값(`days > 7`)과 인가 누락(관리자 삭제 API). C 의 추가 탐지 프롬프트는 "정적 규칙으로 잡기 어려운 논리 결함"으로 범위를 좁혀 이 둘을 놓쳤다.
- **비용:** C 는 A 의 약 57배 시간(LLM 호출이 이슈 수만큼 늘어남).
- 1회 측정이며 LLM 결과는 실행마다 달라질 수 있다. 반복 측정(`--repeat 3`)과 데이터셋 확장 전에는 결론을 일반화하지 않는다.

> **주의 (데이터 누수):** 이 측정 이후 오탐 판단 기준·추가 탐지 범위·규칙을 조정했다(2026-12-01, `docs/DECISIONS.md`).
> 조정은 이 데이터셋과 실사용 저장소 결과를 보고 했으므로, 조정 후 성능은 **이 데이터셋이 아닌 새 평가용 데이터셋**으로 측정해야 공정하다.
> 위 표는 "조정 전" 결과로 남긴다.
B·C는 실제 LLM으로 측정해 추가한다.

### 조정 후 평가: codeguard-holdout 기준선 (Semgrep 단독, 2026-12-02)

| 방식 | TP | FP | FN | Precision | Recall | F1 | negative 오탐 |
|---|---|---|---|---|---|---|---|
| A. Semgrep | 14 | 5 | 15 | 0.737 | 0.483 | 0.583 | 5 / 14 |

- 보안 19개 중 14개, 논리 10개 중 0개를 찾았다
- 놓친 보안 결함: Python 문자열 연결 SQL(`cur.execute("..." + keyword + "...")`), FastAPI 의 HTML 응답 XSS·오픈 리다이렉트, 인가 누락 2건(Python·Java)
- negative 오탐 5건: 캐시 키·ETag·파일 지문용 MD5 3건, 고정 명령 `shell=True`, 상수끼리 연결한 Java SQL
- 정적 규칙만의 결과이므로 조정의 영향은 B·C(LLM 포함) 측정에서 확인한다. **이 결과를 보고 규칙을 고치지 않는다** (held-out 유지)

### codeguard-holdout B·C 반복 측정 (qwen2.5-coder:7b, 3회 평균)

| 측정 | 방식 | Precision | Recall | F1 | negative 오탐 |
|---|---|---|---|---|---|
| (가) 2026-12-01, held-out | A. Semgrep | 0.737 | 0.483 | 0.583 | 5 |
| | B. LLM | 0.436 | 0.563 | 0.488 | 5 |
| | C. Semgrep + LLM | 0.628 | 0.483 | 0.546 | 5.7 |
| (나) 2026-12-02 UTC, 오탐 판단 범위 제한 후 | B. LLM | 0.473 | 0.586 | 0.523 | 5.3 |
| | C. Semgrep + LLM | 0.620 | 0.598 | 0.608 | 8 |

- (가)에서 AI 리뷰가 실제 결함을 오탐으로 판단해 지워 C 가 A 보다 낮았다. 그래서 고위험 보안 결함은 AI 판단으로 지우지 않도록 바꿨다(`docs/DECISIONS.md` 2026-12-03)
- **(나)는 held-out 이 아니다.** (가)의 결과를 보고 조정했기 때문이다. 공정한 조정 후 평가에는 새 데이터셋이 필요하다
- 회차별 수치와 해석: `docs/REPORT.md` 6.3

```bash
docker compose run --rm -v ./research:/research worker python -m app.research.evaluate /research/datasets/codeguard-holdout --out /research/results --repeat 3
```

## 실험 2: AI 테스트 생성 성능

데이터셋의 Python 함수(모듈 최상위 함수·공개 메서드)마다 LLM으로 pytest를 생성하고 격리 샌드박스에서 실행한다.

- **통과율:** 원본 코드에서 통과한 테스트 비율. 데이터셋에는 일부러 넣은 결함이 있어, 실패가 "결함 검출"인지 "잘못된 테스트"인지 사람이 판정해 함께 기록한다
- **함수 라인 커버리지**
- **의존성 대체:** 격리 환경은 네트워크가 없어 프로젝트 의존성을 설치하지 않는다. 찾을 수 없는 모듈은 가짜 모듈(MagicMock)로 대체하고 목록을 결과에 남긴다. 대체된 모듈에 의존하는 동작은 검증되지 않으므로 결과 해석 시 함께 보고한다
- **변이 점수:** 함수에 연산자 교체(`+`↔`-`, `>`↔`>=` 등)와 상수 변경 변이체를 만들고, 원본에서 통과하던 테스트가 실패하면 "잡음"으로 센다. 통과율만으로 품질을 판단하지 않기 위해 사용한다

```bash
docker compose run --rm -v ./research:/research worker python -m app.research.testgen_eval /research/datasets/codeguard-mini --out /research/results
```

개발자 작성 테스트와의 비교(작성 시간 포함)는 같은 함수에 대해 사람이 작성한 테스트를 `research/` 아래에 두고 같은 지표로 측정한다.

## 실험 3: 코드 개선 효과

서비스의 "제안 적용 후 재분석"으로 측정한다. 원본은 그대로 두고 분석 스냅샷 복사본에 패치를 적용한다.

- 개선 전후 이슈 수 비교: 재분석 결과의 해결 / 신규 / 유지 (fingerprint 기준)
- 새 오류 발생 여부: 신규 이슈 수, 테스트 생성 옵션을 켠 경우 테스트 결과 비교
- 문법 오류이거나 return/raise를 빠뜨리는 수정안은 생성 단계에서 거부되며, 그 비율도 로그로 기록된다

## 결과 기록 위치

`research/results/` 에 실행마다 `.md`(표)와 `.json`(원자료, 탐지 목록 포함)이 저장된다.
