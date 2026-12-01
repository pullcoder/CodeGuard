# 실험 1 결과: codeguard-mini-web (2026-12-01 08:44 UTC)

- 라벨 19개 (보안 13 / 논리 6), 안전한 유사 코드(negative) 6개, 줄 허용 오차 ±2
- Semgrep 1.97.0, 규칙 codeguard@c7e7661013d0, LLM qwen2.5-coder:7b

| 방식 | TP | FP | FN | Precision | Recall | F1 | negative 오탐 | 시간(s) |
|---|---|---|---|---|---|---|---|---|
| A. Semgrep | 12 | 1 | 7 | 0.923 | 0.632 | 0.750 | 1 | 2.3 |
| B. LLM | 15 | 6 | 4 | 0.714 | 0.789 | 0.750 | 3 | 39.0 |
| C. Semgrep + LLM | 16 | 6 | 3 | 0.727 | 0.842 | 0.780 | 1 | 132.6 |

## 라벨별 탐지 여부

| # | 위치 | CWE | 종류 | A. Semgrep | B. LLM | C. Semgrep + LLM |
|---|---|---|---|---|---|---|
| 1 | web/routes/orders.js:6 | CWE-89 | security | ✓ | ✓ | ✓ |
| 2 | web/routes/orders.js:16 | CWE-78 | security | ✓ | ✓ | ✓ |
| 3 | web/routes/orders.js:28 | CWE-369 | logic |  |  | ✓ |
| 4 | web/routes/orders.js:32 | CWE-193 | logic |  |  | ✓ |
| 5 | web/lib/view.js:2 | CWE-79 | security |  |  |  |
| 6 | web/lib/view.js:6 | CWE-79 | security | ✓ |  | ✓ |
| 7 | web/lib/view.js:14 | CWE-95 | security | ✓ | ✓ | ✓ |
| 8 | web/lib/view.js:18 | CWE-330 | security | ✓ | ✓ | ✓ |
| 9 | web/lib/view.js:23 | CWE-476 | logic |  | ✓ | ✓ |
| 10 | web/lib/db.js:3 | CWE-798 | security | ✓ | ✓ | ✓ |
| 11 | web/lib/db.js:4 | CWE-295 | security | ✓ | ✓ | ✓ |
| 12 | web/server.js:16 | CWE-601 | security | ✓ | ✓ | ✓ |
| 13 | api/src/main/java/shop/OrderDao.java:14 | CWE-89 | security | ✓ | ✓ | ✓ |
| 14 | api/src/main/java/shop/OrderDao.java:16 | CWE-390 | logic | ✓ | ✓ | ✓ |
| 15 | api/src/main/java/shop/OrderDao.java:31 | CWE-502 | security | ✓ | ✓ | ✓ |
| 16 | api/src/main/java/shop/OrderDao.java:35 | CWE-916 | security | ✓ | ✓ | ✓ |
| 17 | api/src/main/java/shop/OrderDao.java:43 | CWE-193 | logic |  | ✓ |  |
| 18 | api/src/main/java/shop/OrderController.java:16 | CWE-369 | logic |  | ✓ | ✓ |
| 19 | api/src/main/java/shop/OrderController.java:20 | CWE-862 | security |  | ✓ |  |

> 소규모 자체 제작 데이터셋 결과이며 통계적 일반화에는 한계가 있다. LLM 결과는 실행마다 달라질 수 있으므로 반복 측정을 권장한다.
