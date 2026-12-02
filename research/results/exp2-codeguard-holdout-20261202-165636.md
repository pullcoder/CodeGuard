# 실험 2 결과: codeguard-holdout (2026-12-02 16:56 UTC)

- LLM qwen2.5-coder:7b, 대상 함수 12개 중 테스트 생성 성공 10개
- 테스트 통과율 46/77 (59.7%)
- 평균 함수 라인 커버리지 100.0%
- 변이 점수 9/15 (60.0%)

| 함수 | 생성 | 통과/전체 | 커버리지 | 변이 잡음/전체 | 변이 점수 |
|---|---|---|---|---|---|
| `py/library/service.py:find_books` | ✓ | 2/9 | 100.0% | 2/2 | 1.000 |
| `py/library/service.py:find_by_isbn` | ✗ | 0/0 | — | 0/0 | — |
| `py/library/service.py:delete_member` | ✓ | 0/1 | 100.0% | 0/0 | — |
| `py/library/service.py:overdue_days` | ✓ | 9/9 | 100.0% | 2/4 | 0.500 |
| `py/library/service.py:member_name` | ✓ | 7/8 | 100.0% | 0/0 | — |
| `py/library/service.py:connect` | ✓ | 5/8 | 100.0% | 0/0 | — |
| `py/library/service.py:split_fee` | ✓ | 4/8 | 100.0% | 1/2 | 0.500 |
| `py/library/service.py:vat` | ✓ | 6/8 | 100.0% | 2/2 | 1.000 |
| `py/library/service.py:can_borrow` | ✓ | 8/8 | 100.0% | 1/2 | 0.500 |
| `py/library/service.py:last_loans` | ✓ | 2/8 | 100.0% | 1/3 | 0.333 |
| `py/library/service.py:cover_cache_key` | ✗ | 0/0 | — | 0/0 | — |
| `py/library/service.py:password_digest` | ✓ | 3/10 | 100.0% | 0/0 | — |

> 원본에서 실패한 테스트는 함수 결함을 드러냈을 수도, 테스트가 틀렸을 수도 있다(데이터셋에는 일부러 넣은 결함이 있다). 변이 점수는 원본에서 통과한 테스트만으로 계산한다.
