// Mock 전용 분석기. 실제 서비스에서는 백엔드가 Semgrep + LLM으로 같은 형태의 결과를 만든다.
// 화면 개발과 재분석 흐름 확인을 위해 패턴 기반으로 결정적인 결과를 낸다.
import type { AiReview, IssueSource, Severity, SuggestedPatch } from '../types'

export interface AnalyzerFile {
  id: string
  path: string
  content: string
}

export interface RawIssue {
  fileId: string
  path: string
  ruleId: string
  source: IssueSource
  severity: Severity
  cwe: string | null
  title: string
  message: string
  lineStart: number
  lineEnd: number
  fingerprint: string
  aiReview: Omit<AiReview, 'modelName'> | null
}

interface Rule {
  id: string
  source: IssueSource
  severity: Severity
  cwe: string | null
  title: string
  message: string
  match: (line: string, lines: string[], i: number, path: string) => boolean
  review: (line: string, lines: string[], i: number) => Omit<AiReview, 'modelName'>
}

const indentOf = (s: string) => /^\s*/.exec(s)?.[0] ?? ''
const single = (i: number, original: string, replacement: string[]): SuggestedPatch => ({
  lineStart: i + 1,
  lineEnd: i + 1,
  original: [original],
  replacement,
})
const isTestFile = (p: string) => /(^|\/)(test_[^/]*|[^/]*_test)\.py$/.test(p) || p.startsWith('tests/')

const RULES: Rule[] = [
  {
    id: 'python.lang.security.audit.formatted-sql-query.formatted-sql-query',
    source: 'semgrep',
    severity: 'CRITICAL',
    cwe: 'CWE-89',
    title: '문자열 포매팅으로 만든 SQL 쿼리',
    message: 'f-string으로 조립한 SQL이 실행됩니다. 파라미터 바인딩을 사용하세요.',
    match: (l) => /f(["'])(?:(?!\1).)*\b(SELECT|INSERT|UPDATE|DELETE)\b(?:(?!\1).)*\{[^}]+\}/i.test(l),
    review: (l, lines, i) => {
      const vars = [...l.matchAll(/\{(\w+)\}/g)].map((m) => m[1])
      const fixed = l.replace(/f(["'])/, 'text($1').replace(/'?\{(\w+)\}'?/g, ':$1').replace(/(["'])\s*$/, '$1)')
      const next = lines[i + 1] ?? ''
      const hasExec = /\.execute\(\s*\w+\s*\)/.test(next)
      const params = `{${vars.map((v) => `"${v}": ${v}`).join(', ')}}`
      const patch: SuggestedPatch = hasExec
        ? {
            lineStart: i + 1,
            lineEnd: i + 2,
            original: [l, next],
            replacement: [fixed, next.replace(/\.execute\(\s*(\w+)\s*\)/, `.execute($1, ${params})`)],
          }
        : single(i, l, [fixed])
      return {
        cause: `${vars.map((v) => `\`${v}\``).join(', ') || '외부 값'}이(가) 이스케이프 없이 SQL 문자열에 직접 삽입됩니다.`,
        impact: "`' OR '1'='1` 같은 입력으로 다른 사용자의 데이터 조회·변경이 가능합니다.",
        condition: '해당 값이 요청 파라미터 등 사용자 입력에서 올 때. 호출부 검증 여부는 코드에서 확인되지 않았습니다.',
        recommendation: 'SQLAlchemy `text()`와 바인딩 파라미터를 사용하세요.',
        confidence: 'high',
        patch,
      }
    },
  },
  {
    id: 'python.lang.security.audit.subprocess-shell-true.subprocess-shell-true',
    source: 'semgrep',
    severity: 'HIGH',
    cwe: 'CWE-78',
    title: 'shell=True로 셸 명령 실행',
    message: 'subprocess 호출에 shell=True가 사용되었습니다. 인자 리스트로 전달하세요.',
    match: (l) => /subprocess\.\w+\(.*shell\s*=\s*True/.test(l),
    review: (l, _lines, i) => ({
      cause: '명령 문자열을 셸이 해석하므로 문자열에 포함된 값이 추가 명령으로 실행될 수 있습니다.',
      impact: '`1; rm -rf /srv` 같은 값이 들어오면 서버에서 임의 명령이 실행됩니다.',
      condition: '명령 문자열에 외부 입력이 포함될 때. 입력 출처는 호출부에서 추가 확인이 필요합니다.',
      recommendation: '`shell=True`를 제거하고 `shlex.split()` 또는 인자 리스트를 사용하세요.',
      confidence: 'medium',
      patch: single(i, l, [l.replace(/,\s*shell\s*=\s*True/, '').replace(/(subprocess\.\w+\()\s*(\w+)/, '$1shlex.split($2)')]),
    }),
  },
  {
    id: 'python.lang.security.deserialization.pickle.avoid-pickle',
    source: 'semgrep',
    severity: 'HIGH',
    cwe: 'CWE-502',
    title: 'pickle 역직렬화',
    message: '신뢰할 수 없는 데이터를 pickle로 역직렬화하면 임의 코드가 실행될 수 있습니다.',
    match: (l) => /\bpickle\.loads?\(/.test(l),
    review: (l, _lines, i) => ({
      cause: 'pickle은 역직렬화 과정에서 객체 생성 코드를 실행합니다.',
      impact: '파일이나 입력이 조작되면 프로세스 권한으로 임의 코드가 실행됩니다.',
      condition: '읽는 데이터가 외부에서 쓰일 수 있는 위치일 때.',
      recommendation: '단순 데이터라면 JSON으로 저장·로드하세요. 파일 모드도 텍스트로 바꿔야 합니다.',
      confidence: 'medium',
      patch: single(i, l, [l.replace(/\bpickle\.load\(/, 'json.load(').replace(/\bpickle\.loads\(/, 'json.loads(')]),
    }),
  },
  {
    id: 'python.lang.security.audit.eval-detected.eval-detected',
    source: 'semgrep',
    severity: 'HIGH',
    cwe: 'CWE-95',
    title: 'eval() 사용',
    message: 'eval()은 문자열을 코드로 실행합니다.',
    match: (l) => /(^|[^\w.])eval\(/.test(l),
    review: (l, _lines, i) => ({
      cause: '문자열이 Python 코드로 그대로 실행됩니다.',
      impact: '입력이 조작되면 임의 코드 실행으로 이어집니다.',
      condition: '인자가 사용자 입력이나 외부 데이터에서 올 때.',
      recommendation: '리터럴 파싱이 목적이면 `ast.literal_eval()`을 사용하세요.',
      confidence: 'high',
      patch: single(i, l, [l.replace(/(^|[^\w.])eval\(/, '$1ast.literal_eval(')]),
    }),
  },
  {
    id: 'python.requests.security.disabled-cert-validation.disabled-cert-validation',
    source: 'semgrep',
    severity: 'HIGH',
    cwe: 'CWE-295',
    title: 'TLS 인증서 검증 비활성화',
    message: 'verify=False로 인증서 검증이 꺼져 있습니다.',
    match: (l) => /requests\.\w+\(.*verify\s*=\s*False/.test(l),
    review: (l, _lines, i) => ({
      cause: '서버 인증서를 검증하지 않습니다.',
      impact: '중간자 공격으로 요청·응답이 탈취되거나 변조될 수 있습니다.',
      condition: '신뢰할 수 없는 네트워크를 거치는 모든 요청.',
      recommendation: '`verify=False`를 제거하고 필요하면 CA 번들 경로를 지정하세요.',
      confidence: 'high',
      patch: single(i, l, [l.replace(/,\s*verify\s*=\s*False/, '')]),
    }),
  },
  {
    id: 'python.lang.security.audit.hardcoded-secret.hardcoded-secret',
    source: 'semgrep',
    severity: 'HIGH',
    cwe: 'CWE-798',
    title: '하드코딩된 비밀값',
    message: '소스코드에 비밀번호·키로 보이는 값이 있습니다.',
    match: (l) => /^\s*\w*(PASSWORD|SECRET|API_KEY|TOKEN)\w*\s*=\s*["'][^"']{4,}["']/i.test(l),
    review: (l, _lines, i) => {
      const name = /^\s*(\w+)/.exec(l)?.[1] ?? 'SECRET'
      return {
        cause: '비밀값이 저장소에 그대로 포함됩니다.',
        impact: '저장소에 접근할 수 있는 누구나 값을 볼 수 있고, 커밋 이력에 영구히 남습니다.',
        condition: '항상. 이미 커밋되었다면 값을 폐기하고 새로 발급해야 합니다.',
        recommendation: '환경 변수나 비밀 관리 도구에서 읽으세요.',
        confidence: 'medium',
        patch: single(i, l, [`${indentOf(l)}${name} = os.environ["${name}"]`]),
      }
    },
  },
  {
    id: 'python.lang.security.insecure-hash-algorithms.insecure-hash-algorithm-md5',
    source: 'semgrep',
    severity: 'MEDIUM',
    cwe: 'CWE-327',
    title: '취약한 해시 알고리즘',
    message: 'MD5/SHA1은 충돌 공격에 취약합니다.',
    match: (l) => /hashlib\.(md5|sha1)\(/.test(l),
    review: (l, _lines, i) => ({
      cause: '충돌이 알려진 해시 함수를 사용합니다.',
      impact: '무결성 검증이나 서명 용도라면 위조가 가능합니다. 비밀번호 저장이라면 더 심각합니다.',
      condition: '보안 목적으로 쓰일 때. 캐시 키 등 비보안 용도라면 영향이 작습니다.',
      recommendation: 'SHA-256 이상을 사용하고, 비밀번호는 bcrypt/argon2를 사용하세요.',
      confidence: 'low',
      patch: single(i, l, [l.replace(/hashlib\.(md5|sha1)\(/, 'hashlib.sha256(')]),
    }),
  },
  {
    id: 'python.lang.security.deserialization.avoid-pyyaml-load',
    source: 'semgrep',
    severity: 'MEDIUM',
    cwe: 'CWE-502',
    title: 'yaml.load() 사용',
    message: 'yaml.load()는 임의 객체를 생성할 수 있습니다.',
    match: (l) => /yaml\.load\(/.test(l) && !/SafeLoader/.test(l),
    review: (l, _lines, i) => ({
      cause: '기본 로더는 YAML 태그로 Python 객체를 생성할 수 있습니다.',
      impact: '조작된 YAML로 코드 실행이 가능할 수 있습니다.',
      condition: 'YAML 내용이 외부에서 올 때.',
      recommendation: '`yaml.safe_load()`를 사용하세요.',
      confidence: 'high',
      patch: single(i, l, [l.replace(/yaml\.load\(([^,)]+)(,[^)]*)?\)/, 'yaml.safe_load($1)')]),
    }),
  },
  {
    id: 'python.lang.correctness.tempfile.hardcoded-tmp-path',
    source: 'semgrep',
    severity: 'LOW',
    cwe: 'CWE-377',
    title: '고정된 임시 파일 경로',
    message: '/tmp 아래 예측 가능한 경로를 사용합니다.',
    match: (l) => /["']\/tmp\//.test(l),
    review: () => ({
      cause: '다른 프로세스가 같은 경로를 미리 만들거나 심볼릭 링크로 바꿔 둘 수 있습니다.',
      impact: '파일 덮어쓰기나 정보 노출로 이어질 수 있습니다.',
      condition: '여러 사용자나 프로세스가 같은 호스트를 공유할 때.',
      recommendation: '`tempfile.NamedTemporaryFile()` 또는 `mkstemp()`를 사용하세요. 호출부 변경이 필요해 자동 수정안은 제공하지 않습니다.',
      confidence: 'low',
      patch: null,
    }),
  },
  {
    id: 'llm.correctness.division-by-zero',
    source: 'llm',
    severity: 'MEDIUM',
    cwe: 'CWE-369',
    title: '0으로 나누기 가능성',
    message: '나누는 값이 0일 때의 처리가 없습니다.',
    match: (l, lines, i) => {
      const m = /return\s+\w+\s*(\/\/|\/|%)\s*(\w+)\s*$/.exec(l)
      if (!m || /^\d+$/.test(m[2])) return false
      const prev = lines.slice(Math.max(0, i - 3), i).join('\n')
      return !new RegExp(`if\\s+(not\\s+${m[2]}|${m[2]}\\s*(==|<=)\\s*0)`).test(prev)
    },
    review: (l, _lines, i) => {
      const d = /(\/\/|\/|%)\s*(\w+)\s*$/.exec(l)?.[2] ?? 'size'
      const ind = indentOf(l)
      return {
        cause: `\`${d}\`가 0이면 ZeroDivisionError가 발생합니다. 정적 규칙으로는 탐지되지 않은 항목입니다.`,
        impact: '요청 처리 중 500 오류로 이어질 수 있습니다.',
        condition: `호출부에서 \`${d}\`에 0이 전달되는 경우. 실제 전달 여부는 확인되지 않았습니다.`,
        recommendation: '입력을 검증하고 명확한 예외를 발생시키세요.',
        confidence: 'low',
        patch: single(i, l, [`${ind}if ${d} <= 0:`, `${ind}    raise ValueError("${d} must be positive")`, l]),
      }
    },
  },
  {
    id: 'llm.correctness.bare-except',
    source: 'llm',
    severity: 'LOW',
    cwe: 'CWE-396',
    title: '모든 예외를 무시하는 except',
    message: 'except:는 KeyboardInterrupt 등 모든 예외를 삼킵니다.',
    match: (l) => /^\s*except\s*:/.test(l),
    review: (l, _lines, i) => ({
      cause: '예외 종류를 지정하지 않아 시스템 종료 신호까지 잡습니다.',
      impact: '실제 오류가 숨겨져 원인 파악이 어려워집니다.',
      condition: '항상.',
      recommendation: '처리할 예외 타입을 명시하세요.',
      confidence: 'medium',
      patch: single(i, l, [l.replace(/except\s*:/, 'except Exception:')]),
    }),
  },
  {
    id: 'llm.maintainability.debug-print',
    source: 'llm',
    severity: 'INFO',
    cwe: null,
    title: '디버그용 print',
    message: '운영 코드에 print가 남아 있습니다.',
    match: (l, _ls, _i, path) => /^\s*print\(/.test(l) && !isTestFile(path),
    review: () => ({
      cause: '표준 출력으로 기록되어 로그 수준·포맷 관리가 되지 않습니다.',
      impact: '민감한 값이 로그에 노출될 수 있습니다.',
      condition: '운영 환경에서 실행될 때.',
      recommendation: '`logging` 모듈을 사용하세요.',
      confidence: 'medium',
      patch: null,
    }),
  },
]

function hash(s: string): string {
  let h = 2166136261
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i)
    h = Math.imul(h, 16777619)
  }
  return (h >>> 0).toString(16).padStart(8, '0')
}

export function analyze(files: AnalyzerFile[], opts: { aiReview: boolean }): RawIssue[] {
  const out: RawIssue[] = []
  for (const f of files) {
    if (!f.path.endsWith('.py')) continue
    const lines = f.content.split('\n')
    lines.forEach((line, i) => {
      if (/^\s*#/.test(line)) return
      for (const r of RULES) {
        if (r.source === 'llm' && !opts.aiReview) continue
        if (!r.match(line, lines, i, f.path)) continue
        const review = r.review(line, lines, i)
        const span = review.patch ? review.patch.lineEnd - review.patch.lineStart : 0
        out.push({
          fileId: f.id,
          path: f.path,
          ruleId: r.id,
          source: r.source,
          severity: r.severity,
          cwe: r.cwe,
          title: r.title,
          message: r.message,
          lineStart: i + 1,
          lineEnd: i + 1 + (r.source === 'semgrep' ? span : 0),
          fingerprint: hash(`${r.id}|${f.path}|${line.trim()}`),
          aiReview: opts.aiReview ? review : null,
        })
      }
    })
  }
  return out
}

export function applyPatch(content: string, patch: SuggestedPatch): string {
  const lines = content.split('\n')
  const current = lines.slice(patch.lineStart - 1, patch.lineEnd)
  if (current.join('\n') !== patch.original.join('\n')) {
    throw new Error('원본 코드가 변경되어 제안을 적용할 수 없습니다.')
  }
  lines.splice(patch.lineStart - 1, patch.lineEnd - patch.lineStart + 1, ...patch.replacement)
  return lines.join('\n')
}

export function checksum(content: string): string {
  return hash(content) + hash(content.split('').reverse().join(''))
}
