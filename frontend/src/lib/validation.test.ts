import { describe, expect, it } from 'vitest'
import { inspectZipEntries, normalizeEntryPath, parseGithubUrl, validateEmail, validatePassword, validateProjectName, validateZipFile } from './validation'

describe('normalizeEntryPath (Zip Slip 방어)', () => {
  it.each(['../etc/passwd', 'a/../../b.py', '/abs/x.py', 'C:/win.py', '..\\evil.py', 'a\\..\\..\\b.py', '\\abs.py', 'C:\\win.py', 'x\0.py', ''])('거부: %s', (p) => {
    expect(normalizeEntryPath(p)).toBeNull()
  })
  it('Windows 역슬래시 경로는 / 로 정규화한다', () => {
    expect(normalizeEntryPath('svc\\app\\main.py')).toBe('svc/app/main.py')
  })
  it('정상 경로는 정규화한다', () => {
    expect(normalizeEntryPath('./app//main.py')).toBe('app/main.py')
  })
})

describe('inspectZipEntries', () => {
  it('.py만 소스로 분류하고 숨김·캐시 파일은 건너뛴다', () => {
    const r = inspectZipEntries([
      { name: 'app/main.py', size: 10 },
      { name: 'README.md', size: 10 },
      { name: '.git/config', size: 10 },
      { name: 'app/__pycache__/x.py', size: 10 },
      { name: 'app/', size: 0 },
    ])
    expect(r).toEqual({ ok: true, value: { sources: ['app/main.py'], skipped: ['README.md', '.git/config', 'app/__pycache__/x.py'] } })
  })
  it('경로 순회가 하나라도 있으면 전체를 거부한다', () => {
    const r = inspectZipEntries([{ name: 'ok.py', size: 1 }, { name: '../evil.py', size: 1 }])
    expect(r.ok).toBe(false)
  })
  it('실행 파일을 거부한다', () => {
    expect(inspectZipEntries([{ name: 'a.py', size: 1 }, { name: 'bin/tool.exe', size: 1 }]).ok).toBe(false)
  })
  it('압축 해제 총량 제한(zip bomb)을 넘으면 거부한다', () => {
    expect(inspectZipEntries([{ name: 'a.py', size: 300 * 1024 * 1024 }]).ok).toBe(false)
  })
  it('파이썬 파일이 없으면 거부한다', () => {
    expect(inspectZipEntries([{ name: 'a.txt', size: 1 }]).ok).toBe(false)
  })
})

describe('parseGithubUrl', () => {
  it.each([
    ['https://github.com/owner/repo', 'https://github.com/owner/repo'],
    ['https://github.com/owner/repo.git', 'https://github.com/owner/repo'],
    ['https://github.com/o-1/my.repo_x/', 'https://github.com/o-1/my.repo_x'],
    ['https://github.com/o/r/tree/feature/x', 'https://github.com/o/r/tree/feature/x'],
  ])('허용: %s', (input, url) => {
    const r = parseGithubUrl(input)
    expect(r.ok && r.value.url).toBe(url)
  })
  it.each([
    'http://github.com/a/b',
    'https://gitlab.com/a/b',
    'https://github.com/a',
    'https://github.com/a/b/tree/../x',
    'https://github.com.evil.com/a/b',
    'https://github.com/a/..',
    'git@github.com:a/b.git',
  ])('거부: %s', (input) => {
    expect(parseGithubUrl(input).ok).toBe(false)
  })
})

describe('기타 입력 검증', () => {
  it('이메일', () => {
    expect(validateEmail('a@b.co')).toBeNull()
    expect(validateEmail('nope')).not.toBeNull()
    expect(validateEmail('')).not.toBeNull()
  })
  it.each([
    ['abcd1234', false], // 2종류 8자
    ['abcdefgh12', true], // 2종류 10자
    ['Abcd123!', true], // 4종류 8자
    ['abc12!x', false], // 7자
    ['aaaaaaaaaaaa', false], // 1종류
  ])('비밀번호 규칙 (서버와 동일): %s', (pw, ok) => {
    expect(validatePassword(pw) === null).toBe(ok)
  })
  it('비밀번호에 이메일 아이디 포함 금지', () => {
    expect(validatePassword('user1234!X', 'user1234@test.dev')).not.toBeNull()
  })
  it('프로젝트 이름', () => {
    expect(validateProjectName('payment-service')).toBeNull()
    expect(validateProjectName('결제 서비스')).toBeNull()
    expect(validateProjectName('')).not.toBeNull()
    expect(validateProjectName('../x')).not.toBeNull()
    expect(validateProjectName('a'.repeat(61))).not.toBeNull()
  })
  it('ZIP 파일', () => {
    expect(validateZipFile({ name: 'a.zip', size: 10 })).toBeNull()
    expect(validateZipFile({ name: 'a.tar.gz', size: 10 })).not.toBeNull()
    expect(validateZipFile({ name: 'a.zip', size: 0 })).not.toBeNull()
    expect(validateZipFile({ name: 'a.zip', size: 51 * 1024 * 1024 })).not.toBeNull()
  })
})
