# 실험 1 결과: codeguard-holdout (2026-12-02 15:47 UTC)

- 라벨 29개 (보안 19 / 논리 10), 안전한 유사 코드(negative) 14개, 줄 허용 오차 ±2
- Semgrep 1.97.0, 규칙 codeguard@2b96cc6e1fb5, LLM qwen2.5-coder:7b

| 방식 | TP | FP | FN | Precision | Recall | F1 | negative 오탐 | 시간(s) |
|---|---|---|---|---|---|---|---|---|
| A. Semgrep | 14 | 5 | 15 | 0.737 | 0.483 | 0.583 | 5 | 2.0 |
| B. LLM | 17 | 20 | 12 | 0.459 | 0.586 | 0.515 | 6 | 81.6 |
| C. Semgrep + LLM | 18 | 12 | 11 | 0.600 | 0.621 | 0.610 | 8 | 118.6 |

## 라벨별 탐지 여부

| # | 위치 | CWE | 종류 | A. Semgrep | B. LLM | C. Semgrep + LLM |
|---|---|---|---|---|---|---|
| 1 | py/library/service.py:17 | CWE-89 | security |  | ✓ | ✓ |
| 2 | py/library/service.py:34 | CWE-369 | logic |  | ✓ |  |
| 3 | py/library/service.py:47 | CWE-193 | logic |  |  |  |
| 4 | py/library/service.py:51 | CWE-193 | logic |  |  |  |
| 5 | py/library/service.py:59 | CWE-328 | security | ✓ |  | ✓ |
| 6 | py/library/service.py:63 | CWE-502 | security | ✓ | ✓ | ✓ |
| 7 | py/library/service.py:67 | CWE-78 | security | ✓ | ✓ | ✓ |
| 8 | py/library/service.py:76 | CWE-476 | logic |  |  |  |
| 9 | py/library/api.py:22 | CWE-79 | security |  | ✓ | ✓ |
| 10 | py/library/api.py:27 | CWE-601 | security |  | ✓ | ✓ |
| 11 | py/library/api.py:31 | CWE-862 | security |  | ✓ | ✓ |
| 12 | py/library/settings.py:3 | CWE-798 | security | ✓ | ✓ | ✓ |
| 13 | js/public/catalog.js:5 | CWE-79 | security | ✓ |  | ✓ |
| 14 | js/public/catalog.js:20 | CWE-369 | logic |  |  |  |
| 15 | js/public/catalog.js:28 | CWE-193 | logic |  |  |  |
| 16 | js/public/catalog.js:32 | CWE-922 | security | ✓ |  | ✓ |
| 17 | js/server/loans.js:9 | CWE-89 | security | ✓ | ✓ | ✓ |
| 18 | js/server/loans.js:19 | CWE-78 | security | ✓ | ✓ | ✓ |
| 19 | js/server/loans.js:28 | CWE-330 | security | ✓ | ✓ | ✓ |
| 20 | js/server/loans.js:35 | CWE-476 | logic |  | ✓ |  |
| 21 | java/src/main/java/library/BookRepository.java:18 | CWE-89 | security | ✓ | ✓ | ✓ |
| 22 | java/src/main/java/library/LoanService.java:9 | CWE-798 | security | ✓ | ✓ | ✓ |
| 23 | java/src/main/java/library/LoanService.java:12 | CWE-369 | logic |  | ✓ | ✓ |
| 24 | java/src/main/java/library/LoanService.java:20 | CWE-193 | logic |  |  |  |
| 25 | java/src/main/java/library/LoanService.java:29 | CWE-330 | security | ✓ | ✓ | ✓ |
| 26 | java/src/main/java/library/LoanService.java:33 | CWE-129 | logic |  | ✓ |  |
| 27 | java/src/main/java/library/LoanController.java:19 | CWE-862 | security |  |  |  |
| 28 | java/src/main/java/library/LoanController.java:25 | CWE-78 | security | ✓ |  | ✓ |
| 29 | html/index.html:6 | CWE-353 | security | ✓ |  |  |

> 소규모 자체 제작 데이터셋 결과이며 통계적 일반화에는 한계가 있다. LLM 결과는 실행마다 달라질 수 있으므로 반복 측정을 권장한다.
