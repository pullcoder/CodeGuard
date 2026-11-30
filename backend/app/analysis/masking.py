"""LLM 전송 전 민감정보 마스킹. 줄 수와 줄 위치는 유지한다."""

import re

MASK = "***MASKED***"

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # 비밀번호·키 할당: NAME = "value"
    (
        re.compile(r"""(?i)(\b[\w.]*(?:password|passwd|secret|api_?key|access_?key|private_?key|token)[\w.]*\s*[:=]\s*)(["'])[^"'\n]{1,}\2"""),
        r"\1\2" + MASK + r"\2",
    ),
    # 알려진 키 형식
    (re.compile(r"\b(?:sk|pk|rk)_(?:live|test)_[A-Za-z0-9]{8,}\b"), MASK),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), MASK),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), MASK),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), MASK),
    (re.compile(r"\bxox[abpr]-[A-Za-z0-9-]{10,}\b"), MASK),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"), MASK),  # JWT
    # URL 안의 자격증명 user:pass@
    (re.compile(r"(://[^/\s:@'\"]+:)[^@\s'\"]+@"), r"\1" + MASK + "@"),
    # 개인정보: 주민등록번호, 휴대전화, 이메일
    (re.compile(r"\b\d{6}-[1-4]\d{6}\b"), MASK),
    (re.compile(r"\b01[016789]-?\d{3,4}-?\d{4}\b"), MASK),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), MASK),
]

_PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S)


def mask(text: str) -> str:
    text = _PRIVATE_KEY.sub(lambda m: "\n".join(MASK for _ in m.group(0).split("\n")), text)
    for pat, repl in _PATTERNS:
        text = pat.sub(repl, text)
    return text
