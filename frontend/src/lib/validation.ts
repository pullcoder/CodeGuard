// 클라이언트 측 입력 검증. 서버가 같은 규칙을 다시 검사하며, 이 검증은 UX 용도다.

export const UPLOAD_LIMITS = {
  maxZipBytes: 50 * 1024 * 1024,
  maxEntries: 2000,
  maxTotalUncompressedBytes: 200 * 1024 * 1024,
  maxFileBytes: 1024 * 1024,
}

export const SOURCE_EXTENSIONS = ['.py']

/** 업로드 자체를 거부하는 파일 형식 (실행 파일·바이너리) */
const BLOCKED_EXTENSIONS = ['.exe', '.dll', '.so', '.dylib', '.bin', '.msi', '.bat', '.cmd', '.com', '.scr', '.jar', '.class', '.pyc']

export type Result<T> = { ok: true; value: T } | { ok: false; error: string }

export function validateEmail(email: string): string | null {
  const v = email.trim()
  if (!v) return '이메일을 입력하세요.'
  if (v.length > 254 || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v)) return '이메일 형식이 올바르지 않습니다.'
  return null
}

/** 영문 대문자·소문자·숫자·특수문자 중 포함된 종류 수 */
export function passwordClasses(pw: string): number {
  return [/[A-Z]/, /[a-z]/, /[0-9]/, /[^A-Za-z0-9\s]/].filter((r) => r.test(pw)).length
}

/**
 * 「개인정보의 안전성 확보조치 기준」 해설서 권고:
 * 3종류 이상 8자 이상 또는 2종류 이상 10자 이상. 서버(backend/app/security.py)와 같은 규칙.
 */
export function validatePassword(pw: string, email = ''): string | null {
  if (pw.length > 128) return '비밀번호는 128자 이하여야 합니다.'
  const n = passwordClasses(pw)
  if (!((n >= 3 && pw.length >= 8) || (n >= 2 && pw.length >= 10)))
    return '8자 이상이면 3종류(예: 소문자+숫자+특수문자), 10자 이상이면 2종류를 섞어야 합니다. 대문자는 필수가 아닙니다.'
  const local = email.split('@')[0].toLowerCase()
  if (local.length >= 4 && pw.toLowerCase().includes(local)) return '비밀번호에 이메일 아이디를 포함할 수 없습니다.'
  return null
}

export function validateProjectName(name: string): string | null {
  const v = name.trim()
  if (!v) return '프로젝트 이름을 입력하세요.'
  if (v.length > 60) return '이름은 60자 이하여야 합니다.'
  if (!/^[\p{L}\p{N}][\p{L}\p{N} ._-]*$/u.test(v)) return '문자, 숫자, 공백, . _ - 만 사용할 수 있습니다.'
  return null
}

export function validateZipFile(file: { name: string; size: number }): string | null {
  if (!file.name.toLowerCase().endsWith('.zip')) return 'ZIP 파일만 업로드할 수 있습니다.'
  if (file.size === 0) return '빈 파일입니다.'
  if (file.size > UPLOAD_LIMITS.maxZipBytes) return `파일이 너무 큽니다. 최대 ${UPLOAD_LIMITS.maxZipBytes / 1024 / 1024} MB까지 가능합니다.`
  return null
}

/**
 * ZIP 엔트리 경로 정규화. Zip Slip(경로 순회)·절대 경로·드라이브 경로를 거부한다.
 * 안전하면 정규화된 상대 경로, 아니면 null.
 */
export function normalizeEntryPath(raw: string): string | null {
  if (!raw || raw.includes('\0')) return null
  // Windows 도구(PowerShell Compress-Archive 등)는 역슬래시를 구분자로 쓴다. / 로 바꾼 뒤 검사한다.
  raw = raw.replace(/\\/g, '/')
  if (raw.startsWith('/') || /^[A-Za-z]:/.test(raw)) return null
  const parts = raw.split('/').filter((p) => p !== '' && p !== '.')
  if (parts.some((p) => p === '..')) return null
  if (parts.length === 0) return null
  return parts.join('/')
}

export interface ZipEntryInfo {
  name: string
  size: number
}

export interface ZipInspection {
  sources: string[]
  skipped: string[]
}

export function inspectZipEntries(entries: ZipEntryInfo[]): Result<ZipInspection> {
  const files = entries.filter((e) => !e.name.endsWith('/'))
  if (files.length > UPLOAD_LIMITS.maxEntries) return { ok: false, error: `파일이 너무 많습니다. 최대 ${UPLOAD_LIMITS.maxEntries}개까지 가능합니다.` }
  const total = files.reduce((s, e) => s + e.size, 0)
  if (total > UPLOAD_LIMITS.maxTotalUncompressedBytes) return { ok: false, error: '압축 해제 크기가 제한(200 MB)을 넘습니다.' }

  const sources: string[] = []
  const skipped: string[] = []
  for (const e of files) {
    const path = normalizeEntryPath(e.name)
    if (path === null) return { ok: false, error: `허용되지 않는 경로가 포함되어 있습니다: ${e.name}` }
    const lower = path.toLowerCase()
    if (BLOCKED_EXTENSIONS.some((x) => lower.endsWith(x))) return { ok: false, error: `실행 파일은 업로드할 수 없습니다: ${path}` }
    const hidden = path.split('/').some((p) => p.startsWith('.') || p === '__pycache__' || p === 'node_modules')
    if (!hidden && SOURCE_EXTENSIONS.some((x) => lower.endsWith(x)) && e.size <= UPLOAD_LIMITS.maxFileBytes) sources.push(path)
    else skipped.push(path)
  }
  if (sources.length === 0) return { ok: false, error: 'Python(.py) 소스 파일이 없습니다.' }
  return { ok: true, value: { sources, skipped } }
}

/** 공개 GitHub 저장소 URL만 허용한다. */
/** 공개 GitHub 저장소 URL. 브랜치는 …/tree/브랜치 로 지정한다 (서버와 같은 규칙). */
export function parseGithubUrl(input: string): Result<{ owner: string; repo: string; branch: string | null; url: string }> {
  const v = input.trim()
  const m = /^https:\/\/github\.com\/([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))\/([A-Za-z0-9._-]{1,100}?)(?:\.git)?(?:\/tree\/([A-Za-z0-9._/-]{1,100}))?\/?$/.exec(v)
  if (!m) return { ok: false, error: 'https://github.com/소유자/저장소 또는 …/tree/브랜치 형식으로 입력하세요.' }
  const [, owner, repo] = m
  const branch = m[3] ? m[3].replace(/\/+$/, '') : null
  if (repo === '.' || repo === '..') return { ok: false, error: '저장소 이름이 올바르지 않습니다.' }
  if (branch && (branch.includes('..') || /^[-/.]/.test(branch) || /(\.lock|\.)$/.test(branch) || branch.includes('//')))
    return { ok: false, error: '브랜치 이름이 올바르지 않습니다.' }
  return { ok: true, value: { owner, repo, branch, url: `https://github.com/${owner}/${repo}${branch ? `/tree/${branch}` : ''}` } }
}
