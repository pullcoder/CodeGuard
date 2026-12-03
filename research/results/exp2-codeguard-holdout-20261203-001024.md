# 실험 2 결과: codeguard-holdout (2026-12-03 00:10 UTC)

- LLM qwen2.5-coder:7b, 대상 함수 12개 중 테스트 생성 성공 10개
- 테스트 통과율 45/70 (64.3%)
- 평균 함수 라인 커버리지 95.0%
- 변이 점수 9/15 (60.0%)

| 함수 | 생성 | 통과/전체 | 커버리지 | 변이 잡음/전체 | 변이 점수 |
|---|---|---|---|---|---|
| `py/library/service.py:find_books` | ✓ | 8/10 | 100.0% | 2/2 | 1.000 |
| `py/library/service.py:find_by_isbn` | ✗ | 0/0 | — | 0/0 | — |
| `py/library/service.py:delete_member` | ✓ | 0/1 | 100.0% | 0/0 | — |
| `py/library/service.py:overdue_days` | ✓ | 9/9 | 100.0% | 2/4 | 0.500 |
| `py/library/service.py:member_name` | ✓ | 3/8 | 100.0% | 0/0 | — |
| `py/library/service.py:connect` | ✓ | 5/8 | 100.0% | 0/0 | — |
| `py/library/service.py:split_fee` | ✓ | 4/9 | 100.0% | 1/2 | 0.500 |
| `py/library/service.py:vat` | ✓ | 6/8 | 100.0% | 2/2 | 1.000 |
| `py/library/service.py:can_borrow` | ✓ | 8/8 | 100.0% | 1/2 | 0.500 |
| `py/library/service.py:last_loans` | ✓ | 2/8 | 100.0% | 1/3 | 0.333 |
| `py/library/service.py:cover_cache_key` | ✗ | 0/0 | — | 0/0 | — |
| `py/library/service.py:password_digest` | ✓ | 0/1 | 50.0% | 0/0 | — |

> 원본에서 실패한 테스트는 함수 결함을 드러냈을 수도, 테스트가 틀렸을 수도 있다(데이터셋에는 일부러 넣은 결함이 있다). 변이 점수는 원본에서 통과한 테스트만으로 계산한다.

## 실패 테스트 판정

판정 칸에 `결함 검출`(데이터셋에 넣은 결함을 드러냄) 또는 `잘못된 테스트`(기댓값·사용법 오류)를 적는다. 전체 메시지와 생성된 테스트 코드는 같은 이름의 .json 에 있다.

| 함수 | 테스트 | 결과 | 메시지 | 판정 |
|---|---|---|---|---|
| `find_books` | `test_find_books_boundary_none` | failed | TypeError: can only concatenate str (not "NoneType") to str | |
| `find_books` | `test_find_books_exception_conn_none` | failed | AttributeError: 'NoneType' object has no attribute 'cursor' | |
| `delete_member` | `test_delete_member` | failed | AssertionError: Expected 'execute' to be called once. Called 2 times. | |
| `member_name` | `test_member_name_value_error` | failed | AttributeError: 'NoneType' object has no attribute 'strip' | |
| `member_name` | `test_member_name_type_error` | failed | AttributeError: 'int' object has no attribute 'strip' | |
| `member_name` | `test_member_name_empty_string` | failed | Failed: DID NOT RAISE <class 'ValueError'> | |
| `member_name` | `test_member_name_whitespace_string` | failed | Failed: DID NOT RAISE <class 'ValueError'> | |
| `member_name` | `test_member_name_non_string_value` | failed | AttributeError: 'int' object has no attribute 'strip' | |
| `connect` | `test_connect_exception` | failed | Failed: DID NOT RAISE <class 'Exception'> | |
| `connect` | `test_connect_empty_string` | failed | Failed: DID NOT RAISE <class 'Exception'> | |
| `connect` | `test_connect_short_string` | failed | Failed: DID NOT RAISE <class 'Exception'> | |
| `split_fee` | `test_split_fee_negative_members` | failed | Failed: DID NOT RAISE <class 'ValueError'> | |
| `split_fee` | `test_split_fee_negative_fee` | failed | Failed: DID NOT RAISE <class 'ValueError'> | |
| `split_fee` | `test_split_fee_non_integer_members` | failed | Failed: DID NOT RAISE <class 'TypeError'> | |
| `split_fee` | `test_split_fee_non_integer_fee` | failed | Failed: DID NOT RAISE <class 'TypeError'> | |
| `split_fee` | `test_split_fee_large_fee` | failed | assert 1.0 == 1e+18 | |
| `vat` | `test_vat[None-None]` | failed | TypeError: unsupported operand type(s) for /: 'NoneType' and 'int' | |
| `vat` | `test_vat[100-10_1]` | failed | TypeError: unsupported operand type(s) for /: 'str' and 'int' | |
| `last_loans` | `test_last_loans[loans1-1-expected1]` | failed | assert [2, 3] == [3] | |
| `last_loans` | `test_last_loans[loans2-2-expected2]` | failed | assert [1, 2, 3] == [2, 3] | |
| `last_loans` | `test_last_loans[loans3-3-expected3]` | failed | assert [3] == [1, 2, 3] | |
| `last_loans` | `test_last_loans[loans4-4-expected4]` | failed | assert [2, 3] == [] | |
| `last_loans` | `test_last_loans[loans6-0-expected6]` | failed | assert [3] == [] | |
| `last_loans` | `test_last_loans[loans7-10-expected7]` | failed | assert [1, 2, 3] == [] | |
| `password_digest` | `test_cg_12` | error | TypeError: Strings must be encoded before hashing | |
